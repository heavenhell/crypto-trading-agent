"""Account-level daily realized-PnL risk checks for Binance USD-M futures."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from config.settings import Guardrails
from exchange import get_futures

MAX_INCOME_PAGES = 20
INCOME_PAGE_SIZE = 1000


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
