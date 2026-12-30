"""
Rules that must hold whatever a client sends, in whatever order or at the same time:
money is never created, balances never go negative, and cash always matches the history.
"""

import random
import threading
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import engine
from app.services.stock_service import stock_service
from main import app
from tests.helpers import deposit, holding, money, portfolio, trade

SEED_PATH = Path(__file__).resolve().parents[2] / "database" / "seed.sql"


def cash(client, headers):
    return money(portfolio(client, headers)["cash_balance"])


def delete(client, headers, tx):
    return client.delete(f"/api/transactions/{tx['id']}", headers=headers)


def assert_matches_history(client, headers):
    """Recompute cash and shares from the transaction list, independently of the app's code."""
    expected_cash = Decimal(0)
    expected_shares = defaultdict(Decimal)
    for tx in client.get("/api/transactions/", headers=headers).json():
        total, fees = money(tx["total_amount"]), money(tx["fees"])
        if tx["transaction_type"] == "DEPOSIT":
            expected_cash += total
        elif tx["transaction_type"] == "WITHDRAWAL":
            expected_cash -= total
        elif tx["transaction_type"] == "BUY":
            expected_cash -= total + fees
            expected_shares[tx["symbol"]] += money(tx["quantity"])
        else:
            expected_cash += total - fees
            expected_shares[tx["symbol"]] -= money(tx["quantity"])

    body = portfolio(client, headers)
    assert money(body["cash_balance"]) == expected_cash
    assert expected_cash >= 0
    actual_shares = {h["symbol"]: money(h["quantity"]) for h in body["holdings"]}
    assert actual_shares == {s: q for s, q in expected_shares.items() if q != 0}


# --- Input that could create money ------------------------------------------


@pytest.mark.parametrize("side", ["BUY", "SELL"])
@pytest.mark.parametrize("fees", [-1000000, -0.01, None, 0.001])
def test_rejects_invalid_fees(client, auth_headers, prices, side, fees):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 1000)
    trade(client, auth_headers, "BUY", "AAPL", 1)
    response = trade(client, auth_headers, side, "AAPL", 1, fees=fees)

    assert response.status_code == 422
    assert cash(client, auth_headers) == money("900.00")


def test_sell_rejects_fees_the_user_cannot_pay(client, auth_headers, prices):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 100)
    trade(client, auth_headers, "BUY", "AAPL", 1)
    response = trade(client, auth_headers, "SELL", "AAPL", 1, fees=101)

    assert response.status_code == 400
    assert cash(client, auth_headers) == money("0")
    assert money(holding(client, auth_headers, "AAPL")["quantity"]) == money("1")


def test_buy_rejects_order_that_rounds_to_free(client, auth_headers, prices):
    prices["PENNY"] = 40  # 0.0001 shares cost $0.004
    deposit(client, auth_headers, 100)
    response = trade(client, auth_headers, "BUY", "PENNY", 0.0001)

    assert response.status_code == 400
    assert holding(client, auth_headers, "PENNY") is None


def test_rejects_quantity_more_precise_than_storage(client, auth_headers, prices):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 100)

    assert trade(client, auth_headers, "BUY", "AAPL", 0.00005).status_code == 422


def test_cash_and_transaction_round_the_same_way(client, auth_headers, prices):
    prices["AAPL"] = 33.335
    deposit(client, auth_headers, 1000)
    tx = trade(client, auth_headers, "BUY", "AAPL", 1).json()

    assert money(tx["total_amount"]) == money("33.34")
    assert cash(client, auth_headers) == money("966.66")


# --- Deleting ----------------------------------------------------------------


def test_cannot_delete_buy_after_selling_the_shares(client, auth_headers, prices):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 1000)
    buy = trade(client, auth_headers, "BUY", "AAPL", 10).json()
    trade(client, auth_headers, "SELL", "AAPL", 10)

    assert delete(client, auth_headers, buy).status_code == 409
    assert cash(client, auth_headers) == money("1000.00")
    assert_matches_history(client, auth_headers)


def test_cannot_delete_deposit_after_spending_it(client, auth_headers, prices):
    prices["AAPL"] = 100
    first = deposit(client, auth_headers, 1000)
    trade(client, auth_headers, "BUY", "AAPL", 10)

    assert delete(client, auth_headers, first).status_code == 409
    assert cash(client, auth_headers) == money("0")
    assert_matches_history(client, auth_headers)


@pytest.mark.parametrize("sold", [2, 5])
def test_delete_sell_restores_average_cost(client, auth_headers, prices, sold):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 1000)
    trade(client, auth_headers, "BUY", "AAPL", 5)
    prices["AAPL"] = 150
    sell = trade(client, auth_headers, "SELL", "AAPL", sold).json()

    assert delete(client, auth_headers, sell).status_code == 204
    h = holding(client, auth_headers, "AAPL")
    assert money(h["quantity"]) == money("5")
    assert money(h["average_cost"]) == money("100.00")


# --- Concurrent requests -----------------------------------------------------


def run_together(monkeypatch, headers, orders):
    """Send orders at once, held at the price lookup until every request has loaded the user."""
    barrier = threading.Barrier(len(orders), timeout=10)

    def quote_when_all_ready(symbol):
        barrier.wait()
        return {"symbol": symbol, "price": 100}

    statuses = []

    def send(order):
        with TestClient(app, raise_server_exceptions=False) as thread_client:
            statuses.append(trade(thread_client, headers, *order).status_code)

    with monkeypatch.context() as m:
        m.setattr(stock_service, "get_stock_quote", quote_when_all_ready)
        threads = [threading.Thread(target=send, args=(order,)) for order in orders]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    return sorted(statuses)


def test_concurrent_buys_cannot_spend_the_same_cash(client, auth_headers, prices, monkeypatch):
    deposit(client, auth_headers, 100)
    orders = [("BUY", f"S{i}", 1) for i in range(5)]

    assert run_together(monkeypatch, auth_headers, orders) == [201, 400, 400, 400, 400]
    assert cash(client, auth_headers) == money("0")
    assert_matches_history(client, auth_headers)


def test_concurrent_sells_cannot_sell_the_same_shares(client, auth_headers, prices, monkeypatch):
    prices["AAPL"] = 100
    deposit(client, auth_headers, 100)
    trade(client, auth_headers, "BUY", "AAPL", 1)

    statuses = run_together(monkeypatch, auth_headers, [("SELL", "AAPL", 1)] * 5)

    assert statuses == [201, 400, 400, 400, 400]
    assert cash(client, auth_headers) == money("100.00")


def test_concurrent_affordable_buys_all_count(client, auth_headers, prices, monkeypatch):
    deposit(client, auth_headers, 1000)

    assert run_together(monkeypatch, auth_headers, [("BUY", "AAPL", 1)] * 5) == [201] * 5
    assert money(holding(client, auth_headers, "AAPL")["quantity"]) == money("5")
    assert cash(client, auth_headers) == money("500.00")


# --- Everything together -----------------------------------------------------


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_activity_always_matches_history(client, auth_headers, prices, seed):
    rng = random.Random(seed)
    outcomes = defaultdict(int)
    deposit(client, auth_headers, 300)  # small, so many actions are refused

    for _ in range(80):
        prices["AAPL"] = round(rng.uniform(1, 300), 3)
        prices["MSFT"] = round(rng.uniform(1, 300), 3)
        action = rng.choice(["BUY", "BUY", "SELL", "WITHDRAWAL", "DEPOSIT", "DELETE"])

        if action == "DELETE":
            history = client.get("/api/transactions/", headers=auth_headers).json()
            if not history:
                continue
            # Favour the oldest (last in the list), which later transactions tend to depend on
            target = rng.choice([history[-1], rng.choice(history)])
            response = delete(client, auth_headers, target)
        elif action in ("BUY", "SELL"):
            quantity = round(rng.uniform(0.01, 4), 4)
            fees = round(rng.uniform(0, 3), 2)
            symbol = rng.choice(["AAPL", "MSFT"])
            response = trade(client, auth_headers, action, symbol, quantity, fees=fees)
        else:
            response = client.post(
                "/api/transactions/",
                json={"transaction_type": action, "total_amount": round(rng.uniform(1, 200), 2)},
                headers=auth_headers,
            )

        assert response.status_code in (201, 204, 400, 409), response.text
        outcomes[response.status_code] += 1
        assert_matches_history(client, auth_headers)

    # Guard against a run that never exercised one of the paths
    assert all(outcomes[code] for code in (201, 204, 400, 409)), dict(outcomes)


def test_seed_data_loads_and_is_consistent(client, prices):
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute(SEED_PATH.read_text())
        raw.commit()
    finally:
        raw.close()

    response = client.post(
        "/api/auth/login", json={"email": "demo@example.com", "password": "password123"}
    )
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    assert portfolio(client, headers)["number_of_holdings"] == 3
    assert_matches_history(client, headers)
