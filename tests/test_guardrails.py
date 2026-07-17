import unittest
from unittest.mock import Mock, patch

from tools.guardrails import check_order


class GuardrailTests(unittest.TestCase):
    def test_amount_usdt_is_futures_margin(self):
        passed, reason = check_order({
            "market": "futures",
            "action": "open_long",
            "symbol": "ETH",
            "amount_usdt": 100,
            "leverage": 20,
        })
        self.assertTrue(passed, reason)

    @patch("tools.guardrails.get_futures")
    def test_coin_amount_uses_notional_divided_by_leverage(self, get_futures):
        exchange = Mock()
        exchange.fetch_ticker.return_value = {"last": 3000}
        get_futures.return_value = exchange

        passed, reason = check_order({
            "market": "futures",
            "action": "open_long",
            "symbol": "ETH",
            "amount": 0.05,
            "leverage": 5,
        })
        self.assertTrue(passed, reason)

        passed, reason = check_order({
            "market": "futures",
            "action": "open_long",
            "symbol": "ETH",
            "amount": 0.2,
            "leverage": 5,
        })
        self.assertFalse(passed)
        self.assertIn("超过上限", reason)

    @patch("tools.guardrails.get_futures")
    def test_price_failure_is_fail_closed(self, get_futures):
        get_futures.return_value.fetch_ticker.side_effect = TimeoutError("offline")
        passed, reason = check_order({
            "market": "futures",
            "action": "open_short",
            "symbol": "ETH",
            "amount": 0.05,
            "leverage": 5,
        })
        self.assertFalse(passed)
        self.assertIn("无法获取 ETH 市场价格", reason)

    def test_open_requires_exactly_one_amount_field(self):
        base = {
            "market": "futures",
            "action": "open_short",
            "symbol": "BTC",
            "leverage": 10,
        }
        passed, _ = check_order(base)
        self.assertFalse(passed)
        passed, _ = check_order({**base, "amount": 0.01, "amount_usdt": 50})
        self.assertFalse(passed)

    def test_invalid_numbers_are_rejected(self):
        passed, reason = check_order({
            "market": "futures",
            "action": "open_long",
            "symbol": "BTC",
            "amount_usdt": float("nan"),
            "leverage": 10,
        })
        self.assertFalse(passed)
        self.assertIn("必须大于 0", reason)


if __name__ == "__main__":
    unittest.main()
