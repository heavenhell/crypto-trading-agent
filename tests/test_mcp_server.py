import unittest

from mcp_server.providers import _clean_identifier
from mcp_server.server import guardrail_policy, validate_trade_intent


class MCPServerTests(unittest.TestCase):
    def test_mcp_never_executes_trade(self):
        result = validate_trade_intent(
            market="futures",
            action="open_long",
            symbol="BTC",
            amount_usdt=50,
            leverage=5,
        )
        self.assertTrue(result["guardrail_pass"])
        self.assertFalse(result["executed"])
        self.assertIn("human approval", result["next_step"])

    def test_mcp_guardrail_rejects_disallowed_symbol(self):
        result = validate_trade_intent(
            market="spot",
            action="buy",
            symbol="DOGE",
            amount_usdt=10,
        )
        self.assertFalse(result["guardrail_pass"])
        self.assertFalse(result["executed"])

    def test_policy_disables_mcp_execution(self):
        policy = guardrail_policy()
        self.assertFalse(policy["mcp_order_execution_enabled"])
        self.assertTrue(policy["human_confirmation_required"])

    def test_provider_identifier_validation(self):
        self.assertEqual(_clean_identifier("Aave-V3"), "aave-v3")
        with self.assertRaises(ValueError):
            _clean_identifier("../../secrets")


if __name__ == "__main__":
    unittest.main()
