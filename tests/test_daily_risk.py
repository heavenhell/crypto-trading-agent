from datetime import datetime, timezone

import pytest

from tools.daily_risk import (
    DailyRiskError,
    INCOME_PAGE_SIZE,
    cached_daily_realized_pnl,
    day_window_ms,
    fetch_daily_realized_pnl,
    reset_daily_pnl_cache,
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


def test_successful_daily_pnl_reads_are_cached(monkeypatch):
    reset_daily_pnl_cache()
    monkeypatch.setattr("tools.daily_risk.Guardrails.DAILY_PNL_CACHE_SECONDS", 45)
    clock = [100.0]
    calls = []

    def fetch():
        calls.append(True)
        return -12.5

    assert cached_daily_realized_pnl(
        fetcher=fetch,
        monotonic=lambda: clock[0],
    ) == -12.5
    assert cached_daily_realized_pnl(
        fetcher=fetch,
        monotonic=lambda: clock[0],
    ) == -12.5
    assert len(calls) == 1

    clock[0] += 46
    assert cached_daily_realized_pnl(
        fetcher=fetch,
        monotonic=lambda: clock[0],
    ) == -12.5
    assert len(calls) == 2


def test_expired_cache_never_masks_provider_failure(monkeypatch):
    reset_daily_pnl_cache()
    monkeypatch.setattr("tools.daily_risk.Guardrails.DAILY_PNL_CACHE_SECONDS", 30)
    clock = [200.0]
    assert cached_daily_realized_pnl(
        fetcher=lambda: -1,
        monotonic=lambda: clock[0],
    ) == -1
    clock[0] += 31

    def failed():
        raise TimeoutError("income unavailable")

    with pytest.raises(TimeoutError):
        cached_daily_realized_pnl(
            fetcher=failed,
            monotonic=lambda: clock[0],
        )
