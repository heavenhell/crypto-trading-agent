"""Deterministic and exchange-precision-aware take-profit calculations."""

from __future__ import annotations

import math


class TakeProfitError(ValueError):
    pass


def _positive(value: object, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TakeProfitError(f"{label} 缺失或不是有效数字") from exc
    if not math.isfinite(number) or number <= 0:
        raise TakeProfitError(f"{label} 必须大于 0")
    return number


def _position_leverage(position: dict) -> float:
    candidates = [
        position.get("leverage"),
        (position.get("info") or {}).get("leverage")
        if isinstance(position.get("info"), dict)
        else None,
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        return _positive(candidate, "仓位杠杆")
    raise TakeProfitError("仓位没有返回可靠的 leverage 字段，拒绝计算止盈价")


def calculate_take_profit_price(
    exchange,
    symbol: str,
    side: str,
    percent: object,
) -> float:
    """Calculate a take-profit price and format it to the symbol's tick size."""
    if side not in {"long", "short"}:
        raise TakeProfitError("止盈方向必须是 long 或 short")
    target_percent = _positive(percent, "止盈百分比")

    base = symbol.upper().split("/")[0].split(":")[0]
    unified_symbol = f"{base}/USDT:USDT"
    positions = exchange.fetch_positions([unified_symbol])
    for position in positions:
        contracts = abs(float(position.get("contracts") or 0))
        if contracts <= 0 or position.get("side") != side:
            continue

        entry = _positive(position.get("entryPrice"), "入场价")
        leverage = _position_leverage(position)
        roi_delta = (target_percent / 100.0) / leverage
        raw_price = entry * (1 - roi_delta if side == "short" else 1 + roi_delta)
        if raw_price <= 0:
            raise TakeProfitError("止盈参数会产生非正触发价")

        try:
            precise = exchange.price_to_precision(unified_symbol, raw_price)
        except Exception as exc:
            raise TakeProfitError("交易所无法按 tick size 格式化止盈价") from exc
        return _positive(precise, "格式化止盈价")

    raise TakeProfitError(f"找不到 {base} 的 {side} 仓位，无法计算止盈价")
