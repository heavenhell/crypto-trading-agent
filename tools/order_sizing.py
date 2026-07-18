"""Pure order-sizing helpers shared by guardrails and execution."""

from __future__ import annotations

import math


class OrderSizingError(ValueError):
    """Raised when an order cannot be sized safely."""


def positive_number(value: object, field_name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise OrderSizingError(f"{field_name} 必须是有效数字") from exc
    if not math.isfinite(number) or number <= 0:
        raise OrderSizingError(f"{field_name} 必须大于 0")
    return number


def contracts_from_margin(margin_usdt: object, leverage: object, price: object) -> float:
    """Convert futures margin to base-asset quantity.

    notional = margin * leverage
    contracts = notional / price
    """
    margin = positive_number(margin_usdt, "本金")
    leverage_value = positive_number(leverage, "杠杆")
    price_value = positive_number(price, "市场价格")
    return margin * leverage_value / price_value


def margin_from_contracts(amount: object, leverage: object, price: object) -> float:
    """Convert base-asset quantity to required futures margin."""
    amount_value = positive_number(amount, "数量")
    leverage_value = positive_number(leverage, "杠杆")
    price_value = positive_number(price, "市场价格")
    return amount_value * price_value / leverage_value


def notional_from_amount(amount: object, price: object) -> float:
    """Convert base-asset quantity to spot notional."""
    return positive_number(amount, "数量") * positive_number(price, "市场价格")
