"""
Trading rules, kept free of database and HTTP code.

A user's cash and holdings are the result of applying their transactions in order. Placing a
trade applies one transaction to the current account; deleting one replays all the others from
an empty account. Both go through `Account.apply`, so they can't disagree.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.models.transaction import Transaction, TransactionType

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class LedgerError(Exception):
    """The transaction isn't possible given the account's cash and holdings."""


def to_cents(amount: Decimal) -> Decimal:
    """Round to the precision money is stored at, so memory and database always agree."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Position:
    quantity: Decimal
    average_cost: Decimal


@dataclass
class Account:
    cash: Decimal = ZERO
    positions: dict[str, Position] = field(default_factory=dict)

    def apply(self, tx: Transaction) -> None:
        """Apply one transaction, or raise LedgerError and leave the account unchanged."""
        fees = tx.fees or ZERO

        if tx.transaction_type == TransactionType.BUY:
            self._spend(tx.total_amount + fees, "Insufficient cash balance")
            self._add_shares(tx)
        elif tx.transaction_type == TransactionType.SELL:
            self._check_shares(tx)
            self._spend(fees - tx.total_amount, "Insufficient cash balance to cover fees")
            self._remove_shares(tx)
        elif tx.transaction_type == TransactionType.DEPOSIT:
            self.cash += tx.total_amount
        elif tx.transaction_type == TransactionType.WITHDRAWAL:
            self._spend(tx.total_amount, "Insufficient cash balance for withdrawal")

    def _spend(self, amount: Decimal, error: str) -> None:
        # A negative amount is money coming in (a sale's proceeds)
        if self.cash < amount:
            raise LedgerError(error)
        self.cash -= amount

    def _add_shares(self, tx: Transaction) -> None:
        held = self.positions.get(tx.symbol) or Position(ZERO, ZERO)
        cost_basis = held.quantity * held.average_cost + tx.total_amount
        quantity = held.quantity + tx.quantity
        self.positions[tx.symbol] = Position(quantity, to_cents(cost_basis / quantity))

    def _check_shares(self, tx: Transaction) -> None:
        held = self.positions.get(tx.symbol)
        if not held:
            raise LedgerError(f"No holdings found for {tx.symbol}")
        if held.quantity < tx.quantity:
            raise LedgerError(
                f"Insufficient shares. You have {held.quantity}, trying to sell {tx.quantity}"
            )

    def _remove_shares(self, tx: Transaction) -> None:
        # Selling doesn't change the average cost of the shares that remain
        held = self.positions[tx.symbol]
        held.quantity -= tx.quantity
        if held.quantity == 0:
            del self.positions[tx.symbol]


def replay(transactions: Iterable[Transaction]) -> Account:
    """Rebuild an account from its history. Transactions must be in the order they executed."""
    account = Account()
    for tx in transactions:
        account.apply(tx)
    return account
