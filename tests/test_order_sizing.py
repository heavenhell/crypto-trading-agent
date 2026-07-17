import unittest

from tools.order_sizing import (
    OrderSizingError,
    contracts_from_margin,
    margin_from_contracts,
    positive_number,
)


class OrderSizingTests(unittest.TestCase):
    def test_margin_and_contracts_are_inverse(self):
        contracts = contracts_from_margin(100, 20, 2000)
        self.assertAlmostEqual(contracts, 1.0)
        self.assertAlmostEqual(margin_from_contracts(contracts, 20, 2000), 100.0)

    def test_rejects_non_finite_and_non_positive_values(self):
        for value in (0, -1, float("nan"), float("inf"), "bad", None):
            with self.subTest(value=value):
                with self.assertRaises(OrderSizingError):
                    positive_number(value, "value")


if __name__ == "__main__":
    unittest.main()
