from datetime import datetime, timezone

import pytest

from tools.daily_risk import (
    DailyRiskError,
    INCOME_PAGE_SIZE,
    day_window_ms,
    fetch_daily_realized_pnl,
)


def test_day_window_respects_configured_timezone():
    now = datetime(2026, 7, 18, 3, 30, tzinfo=timezone.utc)
    start_ms, end_ms = day_window_ms(now=now, timezone_name="Asia/Shanghai")
    assert start_ms == int(datetime(2026, 7, 17, 16, tzinfo=timezone.utc).timestamp() * 1000)
    assert end_ms == int(now.timestamp() * 1000)


def test_realized_pnl_is_summed_and_paginated():
    now = datetime(2026, 7, 18, 12, tzinfo=timezone.utc)
    start_ms, _ = day_window_ms(now=now, timezone_name="UTC")
    first_page = [
        {"time": start_ms + index, "income": "-0.01"}
        for index in range(INCOME_PAGE_SIZE)
    ]

    class Exchange:
        def __init__(self):
            self.calls = []

        def fapiPrivateGetIncome(self, params):
            self.calls.append(params)
            return first_page if len(self.calls) == 1 else [
                {"time": start_ms + INCOME_PAGE_SIZE, "income": "2.5"}
            ]

    exchange = Exchange()
    pnl = fetch_daily_realized_pnl(
        exchange=exchange,
        now=now,
        timezone_name="UTC",
    )
    assert pnl == pytest.approx(-7.5)
    assert len(exchange.calls) == 2
    assert exchange.calls[1]["startTime"] == start_ms + INCOME_PAGE_SIZE


def test_malformed_income_response_fails_closed():
    class Exchange:
        def fapiPrivateGetIncome(self, _params):
            return [{"time": "bad", "income": "-1"}]

    with pytest.raises(DailyRiskError):
        fetch_daily_realized_pnl(
            exchange=Exchange(),
            now=datetime(2026, 7, 18, 12, tzinfo=timezone.utc),
            timezone_name="UTC",
        )
