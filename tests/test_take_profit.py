import pytest

from tools.take_profit import TakeProfitError, calculate_take_profit_price


class FakeExchange:
    def __init__(self, position, precise="101.23"):
        self.position = position
        self.precise = precise
        self.precision_calls = []

    def fetch_positions(self, _symbols):
        return [self.position]

    def price_to_precision(self, symbol, price):
        self.precision_calls.append((symbol, price))
        return self.precise


def test_take_profit_uses_explicit_leverage_and_exchange_precision():
    exchange = FakeExchange({
        "side": "long",
        "contracts": 1,
        "entryPrice": 100,
        "leverage": 10,
    })
    price = calculate_take_profit_price(exchange, "BTC", "long", 12.5)
    assert price == 101.23
    assert exchange.precision_calls[0][1] == pytest.approx(101.25)


def test_take_profit_refuses_missing_leverage():
    exchange = FakeExchange({
        "side": "short",
        "contracts": 1,
        "entryPrice": 100,
        "info": {"initialMarginPercentage": "0.05"},
    })
    with pytest.raises(TakeProfitError, match="leverage"):
        calculate_take_profit_price(exchange, "BTC", "short", 10)


def test_take_profit_refuses_precision_failure():
    class BrokenPrecisionExchange(FakeExchange):
        def price_to_precision(self, symbol, price):
            raise RuntimeError("markets not loaded")

    exchange = BrokenPrecisionExchange({
        "side": "long",
        "contracts": 1,
        "entryPrice": 100,
        "info": {"leverage": "5"},
    })
    with pytest.raises(TakeProfitError, match="tick size"):
        calculate_take_profit_price(exchange, "BTC", "long", 10)


def test_take_profit_refuses_ambiguous_side():
    exchange = FakeExchange({
        "side": "long",
        "contracts": 1,
        "entryPrice": 100,
        "leverage": 5,
    })
    with pytest.raises(TakeProfitError):
        calculate_take_profit_price(exchange, "BTC", None, 10)
