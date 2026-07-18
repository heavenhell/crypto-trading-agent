"""Account-level daily realized-PnL risk checks for Binance USD-M futures."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import threading
import time
from collections.abc import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from config.settings import Guardrails
from exchange import get_futures

MAX_INCOME_PAGES = 20
INCOME_PAGE_SIZE = 1000
_cache_lock = threading.Lock()
_cache_day_start_ms: int | None = None
_cache_expires_at = 0.0
_cache_value: float | None = None


class DailyRiskError(ValueError):
    pass


def day_window_ms(
    *,
    now: datetime | None = None,
    timezone_name: str | None = None,
) -> tuple[int, int]:
    """Return the current local risk day's inclusive UTC millisecond window."""
    zone_name = timezone_name or Guardrails.DAILY_LOSS_TIMEZONE
    try:
        zone = ZoneInfo(zone_name)
    except ZoneInfoNotFoundError as exc:
        raise DailyRiskError(f"未知日亏损时区: {zone_name}") from exc

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local = current.astimezone(zone)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start_ms = int(start_local.astimezone(timezone.utc).timestamp() * 1000)
    end_ms = int(current.astimezone(timezone.utc).timestamp() * 1000)
    return start_ms, end_ms


def fetch_daily_realized_pnl(
    *,
    exchange=None,
    now: datetime | None = None,
    timezone_name: str | None = None,
) -> float:
    """Fetch and sum today's REALIZED_PNL rows.

    Pagination is bounded. Any malformed response or incomplete pagination raises
    instead of silently undercounting losses.
    """
    ex = exchange or get_futures()
    method = getattr(ex, "fapiPrivateGetIncome", None)
    if not callable(method):
        raise DailyRiskError("当前交易所客户端不支持 Binance income history")

    start_ms, end_ms = day_window_ms(now=now, timezone_name=timezone_name)
    cursor = start_ms
    total = Decimal("0")

    for _page in range(MAX_INCOME_PAGES):
        rows = method({
            "incomeType": "REALIZED_PNL",
            "startTime": cursor,
            "endTime": end_ms,
            "limit": INCOME_PAGE_SIZE,
        })
        if not isinstance(rows, list):
            raise DailyRiskError("Binance income history 返回格式异常")

        newest_time = cursor - 1
        for row in rows:
            if not isinstance(row, dict):
                raise DailyRiskError("Binance income history 包含无效记录")
            try:
                event_time = int(row["time"])
                income = Decimal(str(row["income"]))
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                raise DailyRiskError("Binance realized PnL 记录无法解析") from exc
            if start_ms <= event_time <= end_ms:
                total += income
            newest_time = max(newest_time, event_time)

        if len(rows) < INCOME_PAGE_SIZE:
            return float(total)
        next_cursor = newest_time + 1
        if next_cursor <= cursor:
            raise DailyRiskError("Binance income history 分页未前进")
        cursor = next_cursor
        if cursor > end_ms:
            return float(total)

    raise DailyRiskError("Binance income history 超过安全分页上限，拒绝低估日亏损")


def cached_daily_realized_pnl(
    *,
    fetcher: Callable[[], float] | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> float:
    """Return a short-lived successful USD-M PnL read.

    Errors are never cached and an expired value is never used as fallback, so
    provider failures remain fail-closed. The risk-day key prevents a value from
    leaking across the configured daily boundary.
    """
    ttl = Guardrails.DAILY_PNL_CACHE_SECONDS
    if ttl == 0:
        return float((fetcher or fetch_daily_realized_pnl)())

    day_start_ms, _ = day_window_ms()
    now = monotonic()
    global _cache_day_start_ms, _cache_expires_at, _cache_value
    with _cache_lock:
        if (
            _cache_value is not None
            and _cache_day_start_ms == day_start_ms
            and now < _cache_expires_at
        ):
            return _cache_value

        # Keep the lock while refreshing so simultaneous order proposals cannot
        # stampede Binance. A failed refresh leaves no usable stale fallback.
        value = float((fetcher or fetch_daily_realized_pnl)())
        _cache_day_start_ms = day_start_ms
        _cache_expires_at = monotonic() + ttl
        _cache_value = value
        return value


def reset_daily_pnl_cache() -> None:
    """Clear process-local cache state (used by tests and operational reloads)."""
    global _cache_day_start_ms, _cache_expires_at, _cache_value
    with _cache_lock:
        _cache_day_start_ms = None
        _cache_expires_at = 0.0
        _cache_value = None
