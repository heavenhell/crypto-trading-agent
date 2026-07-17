import unittest

from agent.tool_call_policy import partition_tool_calls


class ToolCallPolicyTests(unittest.TestCase):
    def test_mixed_calls_all_become_primary_or_secondary(self):
        calls = [
            {"id": "read-1", "name": "get_positions", "args": {}},
            {"id": "order-1", "name": "propose_order", "args": {}},
            {"id": "order-2", "name": "propose_order", "args": {}},
            {"id": "read-2", "name": "fetch_fear_greed_index", "args": {}},
        ]
        primary, secondary = partition_tool_calls(calls)
        self.assertEqual(primary["id"], "order-1")
        self.assertEqual(len(secondary), len(calls) - 1)
        self.assertEqual(
            [kind for kind, _ in secondary],
            ["execute_read", "reject_extra_order", "execute_read"],
        )
        self.assertEqual(
            {primary["id"], *(call["id"] for _, call in secondary)},
            {call["id"] for call in calls},
        )


if __name__ == "__main__":
    unittest.main()
