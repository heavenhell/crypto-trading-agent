import unittest
from unittest.mock import patch

from tools import trade_tools


class FakeExchange:
    def __init__(self, hedged: bool, positions=None):
        self.hedged = hedged
        self.positions = positions or []
        self.orders = []

    def set_margin_mode(self, *_args, **_kwargs):
        return {"code": -4046}

    def set_leverage(self, *_args, **_kwargs):
        return {"leverage": 10}

    def fetch_position_mode(self, _symbol):
        return {"hedged": self.hedged}

    def fetch_positions(self, _symbols):
        return self.positions

    def create_order(self, symbol, order_type, side, amount, price=None, params=None):
        self.orders.append({
            "symbol": symbol,
            "type": order_type,
            "side": side,
            "amount": amount,
            "price": price,
            "params": params or {},
        })
        return {
            "id": str(len(self.orders)),
            "symbol": symbol,
            "side": side,
            "type": order_type,
            "amount": amount,
            "price": price,
            "status": "closed",
        }


class TradeToolPositionModeTests(unittest.TestCase):
    @patch("tools.trade_tools.get_futures")
    def test_hedge_mode_open_and_stop_use_hedged_params(self, get_futures):
        exchange = FakeExchange(hedged=True)
        get_futures.return_value = exchange
        trade_tools.futures_open("ETH", "short", 1.0, 10, stop_loss=2100)
        self.assertEqual(exchange.orders[0]["params"], {"hedged": True})
        self.assertEqual(
            exchange.orders[1]["params"],
            {"hedged": True, "reduceOnly": True, "stopPrice": 2100},
        )

    @patch("tools.trade_tools.get_futures")
    def test_one_way_close_uses_reduce_only_without_hedged(self, get_futures):
        exchange = FakeExchange(hedged=False, positions=[{
            "contracts": 1.0,
            "side": "long",
        }])
        get_futures.return_value = exchange
        trade_tools.futures_close("ETH", "long")
        self.assertEqual(exchange.orders[0]["side"], "sell")
        self.assertEqual(exchange.orders[0]["params"], {"reduceOnly": True})

    @patch("tools.trade_tools.get_futures")
    def test_hedge_close_has_position_side_context(self, get_futures):
        exchange = FakeExchange(hedged=True, positions=[{
            "contracts": 1.0,
            "side": "short",
        }])
        get_futures.return_value = exchange
        trade_tools.futures_close("ETH", "short")
        self.assertEqual(exchange.orders[0]["side"], "buy")
        self.assertEqual(
            exchange.orders[0]["params"],
            {"hedged": True, "reduceOnly": True},
        )


if __name__ == "__main__":
    unittest.main()
