from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, validator
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.database import get_db
from app.models.stock_holding import StockHolding
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.services.ledger import Account, LedgerError, Position, replay, to_cents
from app.services.stock_service import stock_service

router = APIRouter()

STOCK_TRANSACTION_TYPES = [TransactionType.BUY, TransactionType.SELL]
CASH_TRANSACTION_TYPES = [TransactionType.DEPOSIT, TransactionType.WITHDRAWAL]

# Digits match the NUMERIC columns, so the database never rounds what the user sent
Money = Annotated[Decimal, Field(max_digits=15, decimal_places=2)]
Shares = Annotated[Decimal, Field(max_digits=15, decimal_places=4)]


# Pydantic schemas
class TransactionCreate(BaseModel):
    transaction_type: TransactionType
    symbol: str | None = None
    quantity: Shares | None = None
    total_amount: Money | None = None
    fees: Money = Field(Decimal("0.00"), ge=0)
    notes: str | None = None
    transaction_date: datetime | None = None

    @validator("symbol", always=True)
    def validate_symbol(cls, v, values):
        """Validate that symbol is provided for stock transactions"""
        is_trade = values.get("transaction_type") in STOCK_TRANSACTION_TYPES
        if is_trade and not v:
            raise ValueError("Symbol is required for BUY/SELL transactions")
        return v

    @validator("quantity", always=True)
    def validate_quantity(cls, v, values):
        """Validate that quantity is provided for stock transactions"""
        is_trade = values.get("transaction_type") in STOCK_TRANSACTION_TYPES
        if is_trade and (not v or v <= 0):
            raise ValueError("Quantity must be greater than 0 for BUY/SELL transactions")
        return v

    @validator("total_amount", always=True)
    def validate_total_amount(cls, v, values):
        """Validate that total amount is provided for cash transactions"""
        is_cash = values.get("transaction_type") in CASH_TRANSACTION_TYPES
        if is_cash and (not v or v <= 0):
            raise ValueError(
                "Total amount must be greater than 0 for DEPOSIT/WITHDRAWAL transactions"
            )
        return v


class TransactionResponse(BaseModel):
    id: int
    user_id: int
    transaction_type: TransactionType
    symbol: str | None
    quantity: Decimal | None
    price: Decimal | None
    total_amount: Decimal
    fees: Decimal
    notes: str | None
    transaction_date: datetime
    created_at: datetime

    class Config:
        from_attributes = True


def _lock_user(db: Session, user_id: int) -> User:
    """
    Lock the user's row until commit, so their trades run one at a time.

    populate_existing() matters: the user was already loaded during authentication, and without
    it SQLAlchemy would keep that older cash balance instead of the one read under the lock.
    """
    return db.query(User).filter(User.id == user_id).populate_existing().with_for_update().one()


def _load_account(db: Session, user: User) -> Account:
    holdings = db.query(StockHolding).filter(StockHolding.user_id == user.id).all()
    return Account(
        cash=user.cash_balance or Decimal("0.00"),
        positions={h.symbol: Position(h.quantity, h.average_cost) for h in holdings},
    )


def _save_account(db: Session, user: User, account: Account) -> None:
    """Make the stored balance and holdings match the account."""
    user.cash_balance = account.cash
    remaining = dict(account.positions)

    for holding in db.query(StockHolding).filter(StockHolding.user_id == user.id).all():
        position = remaining.pop(holding.symbol, None)
        if position is None:
            db.delete(holding)
        else:
            holding.quantity = position.quantity
            holding.average_cost = position.average_cost

    for symbol, position in remaining.items():
        db.add(
            StockHolding(
                user_id=user.id,
                symbol=symbol,
                quantity=position.quantity,
                average_cost=position.average_cost,
            )
        )


@router.post("/", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    transaction_data: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new transaction (BUY/SELL/DEPOSIT/WITHDRAWAL)"""
    # Stock transactions always execute at the current market price
    price = None
    total_amount = transaction_data.total_amount
    if transaction_data.transaction_type in STOCK_TRANSACTION_TYPES:
        quote = stock_service.get_stock_quote(transaction_data.symbol)
        if not quote or not quote.get("price"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Could not fetch current price for {transaction_data.symbol}",
            )
        price = Decimal(str(quote["price"]))
        # Round once here: cash and the transaction record must use the same number
        total_amount = to_cents(price * transaction_data.quantity)
        if transaction_data.transaction_type == TransactionType.BUY and total_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Order is worth less than $0.01"
            )

    # Create transaction
    new_transaction = Transaction(
        user_id=current_user.id,
        transaction_type=transaction_data.transaction_type,
        symbol=transaction_data.symbol.upper() if transaction_data.symbol else None,
        quantity=transaction_data.quantity,
        price=price,
        total_amount=total_amount,
        fees=transaction_data.fees,
        notes=transaction_data.notes,
        transaction_date=transaction_data.transaction_date or datetime.utcnow(),
    )

    # Lock only after the price lookup, so a slow quote never holds the lock
    user = _lock_user(db, current_user.id)
    account = _load_account(db, user)
    try:
        account.apply(new_transaction)
    except LedgerError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from None

    _save_account(db, user, account)
    db.add(new_transaction)
    db.commit()
    db.refresh(new_transaction)

    return new_transaction


@router.get("/", response_model=list[TransactionResponse])
def get_transactions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Get all transactions for user"""
    transactions = (
        db.query(Transaction)
        .filter(Transaction.user_id == current_user.id)
        .order_by(Transaction.transaction_date.desc())
        .all()
    )

    return transactions


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(
    transaction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get specific transaction details"""
    transaction = (
        db.query(Transaction)
        .filter(Transaction.id == transaction_id, Transaction.user_id == current_user.id)
        .first()
    )

    if not transaction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    return transaction


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Delete a transaction and rebuild cash and holdings from the ones that remain.

    Rejected if a later transaction depended on it (e.g. deleting a buy whose shares were sold).
    """
    user = _lock_user(db, current_user.id)
    transaction = (
        db.query(Transaction)
        .filter(Transaction.id == transaction_id, Transaction.user_id == current_user.id)
        .first()
    )

    if not transaction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    # Ordered by id, the order they executed in; transaction_date can be set by the client
    others = (
        db.query(Transaction)
        .filter(Transaction.user_id == user.id, Transaction.id != transaction.id)
        .order_by(Transaction.id)
        .all()
    )
    try:
        account = replay(others)
    except LedgerError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can't delete this transaction because later transactions depend on it",
        ) from None

    _save_account(db, user, account)
    db.delete(transaction)
    db.commit()

    return None
