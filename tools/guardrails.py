"""
护栏校验（阶段 3）—— 纯代码硬限制，LLM 无法绕过
================================================
所有下单意图在执行前必须先过这一关。越界直接拒，根本到不了人工确认。
这是"即使 LLM 解析错了也不会造成损失"的第一道防线。
"""
from collections.abc import Callable
import math

from config.settings import Guardrails
from exchange import get_spot, get_futures
from tools.daily_risk import cached_daily_realized_pnl
from tools.order_sizing import (
    OrderSizingError,
    margin_from_contracts,
    notional_from_amount,
    positive_number,
)


SPOT_ACTIONS = {"buy", "sell", "limit_buy", "limit_sell", "cancel"}
FUTURES_ACTIONS = {"open_long", "open_short", "close", "set_leverage", "cancel"}
RISK_INCREASING_ACTIONS = {"buy", "sell", "limit_buy", "limit_sell", "open_long", "open_short"}
PriceFetcher = Callable[[str, str], object]
DailyPnlFetcher = Callable[[], object]


def _base_of(symbol: str) -> str:
    """从 'BTC/USDT' 或 'BTC/USDT:USDT' 取出 base 币种 'BTC'。"""
    return symbol.upper().split("/")[0].split(":")[0]


def check_order(
    order: dict,
    *,
    price_fetcher: PriceFetcher | None = None,
    daily_pnl_fetcher: DailyPnlFetcher | None = None,
) -> tuple[bool, str]:
    """
    校验一个下单意图。order 是 LLM 解析出来的结构化字典，形如：
      {market: 'spot'/'futures', action: 'buy'/'sell'/'open_long'/...,
       symbol: 'BTC', amount_usdt: 50, leverage: 5, ...}
    返回 (是否通过, 原因)。
    """
    market = str(order.get("market") or "").lower()
    action = str(order.get("action") or "").lower()
    if market not in {"spot", "futures"}:
        return False, "market 必须是 spot 或 futures"
    allowed_actions = SPOT_ACTIONS if market == "spot" else FUTURES_ACTIONS
    if action not in allowed_actions:
        return False, f"{market} 不支持操作 {action or '空值'}"

    base = _base_of(order.get("symbol", ""))

    # 1. 白名单
    if base not in Guardrails.ALLOWED_SYMBOLS:
        return False, f"币种 {base} 不在允许列表 {Guardrails.ALLOWED_SYMBOLS} 内"

    # 2. 杠杆上限（合约才有）
    lev = order.get("leverage")
    if market == "futures" and action in {"open_long", "open_short", "set_leverage"} and lev is None:
        return False, "合约开仓或设置杠杆必须指定 leverage"
    if lev is not None:
        try:
            leverage = positive_number(lev, "杠杆")
        except OrderSizingError as exc:
            return False, str(exc)
        if leverage > Guardrails.MAX_LEVERAGE:
            return False, f"杠杆 {leverage:g}x 超出允许范围 1~{Guardrails.MAX_LEVERAGE}x"

    field_error = _validate_action_fields(order, market, action)
    if field_error:
        return False, field_error

    # 3. 单笔本金上限（只检查会增加风险的操作）
    if action not in RISK_INCREASING_ACTIONS:
        return True, "护栏校验通过"

    # 3a. 账户级日亏损熔断。读取失败时必须 fail-closed。
    try:
        fetch_daily_pnl = daily_pnl_fetcher or cached_daily_realized_pnl
        daily_pnl = float(fetch_daily_pnl())
        if not math.isfinite(daily_pnl):
            raise ValueError("已实现盈亏不是有限数字")
    except Exception as exc:
        return False, f"无法安全读取当日已实现盈亏，已停止新增风险：{exc}"
    if daily_pnl <= -Guardrails.MAX_DAILY_LOSS_USDT:
        return False, (
            f"当日已实现盈亏 {daily_pnl:.2f} USDT，已触发 "
            f"{Guardrails.MAX_DAILY_LOSS_USDT:.2f} USDT 日亏损熔断；仅允许撤单或平仓"
        )

    # 3b. 单笔本金/保证金上限。
    try:
        margin = _estimate_margin(order, price_fetcher=price_fetcher)
    except OrderSizingError as exc:
        return False, f"无法安全估算订单本金：{exc}"
    if margin > Guardrails.MAX_ORDER_USDT:
        return False, f"订单本金约 {margin:.2f} USDT，超过上限 {Guardrails.MAX_ORDER_USDT}"

    return True, "护栏校验通过"


def _validate_action_fields(order: dict, market: str, action: str) -> str | None:
    try:
        if market == "spot":
            if action == "buy":
                positive_number(order.get("amount_usdt"), "amount_usdt")
            elif action in {"sell", "limit_buy", "limit_sell"}:
                positive_number(order.get("amount"), "amount")
            if action in {"limit_buy", "limit_sell"}:
                positive_number(order.get("price"), "price")
            if action == "cancel" and not str(order.get("order_id") or "").strip():
                return "现货撤单必须指定 order_id"
        elif action in {"open_long", "open_short"}:
            has_margin = order.get("amount_usdt") is not None
            has_amount = order.get("amount") is not None
            if has_margin == has_amount:
                return "合约开仓必须且只能指定 amount_usdt（本金）或 amount（币数量）其中一个"
            if has_margin:
                positive_number(order.get("amount_usdt"), "amount_usdt")
            else:
                positive_number(order.get("amount"), "amount")
        elif action == "close":
            if order.get("amount") is not None:
                positive_number(order.get("amount"), "amount")
            if order.get("price") is not None:
                positive_number(order.get("price"), "price")
            if order.get("side") not in {None, "long", "short"}:
                return "合约平仓 side 只能是 long 或 short"
            if order.get("take_profit_percent") is not None:
                positive_number(order.get("take_profit_percent"), "take_profit_percent")
                if order.get("side") not in {"long", "short"}:
                    return "按百分比止盈必须明确指定 side 为 long 或 short"
    except OrderSizingError as exc:
        return str(exc)
    return None


def _default_price_fetcher(market: str, base: str) -> object:
    """Fetch a current market price for production guardrail checks."""
    if market == "futures":
        return get_futures().fetch_ticker(f"{base}/USDT:USDT")["last"]
    return get_spot().fetch_ticker(f"{base}/USDT")["last"]


def _estimate_margin(
    order: dict,
    *,
    price_fetcher: PriceFetcher | None = None,
) -> float:
    """估算订单所需本金/保证金（USDT）。

    - amount_usdt 就是本金（系统提示已明确），直接返回
    - amount（币数量）× 当前市价 → 名义价值；合约有杠杆则 ÷杠杆 = 本金
    - 现货无杠杆，本金 = 名义价值
    """
    amount_usdt = order.get("amount_usdt")
    if amount_usdt is not None:
        return positive_number(amount_usdt, "amount_usdt")

    amount = order.get("amount")
    if amount is None:
        raise OrderSizingError("订单缺少 amount 或 amount_usdt")
    base = _base_of(order["symbol"])
    market = str(order.get("market") or "").lower()
    fetch_price = price_fetcher or _default_price_fetcher
    try:
        price = fetch_price(market, base)
        if market == "futures":
            return margin_from_contracts(amount, order.get("leverage"), price)
        return notional_from_amount(amount, price)
    except OrderSizingError:
        raise
    except Exception as exc:
        raise OrderSizingError(f"无法获取 {base} 市场价格，请稍后重试") from exc


def needs_confirmation(order: dict) -> bool:
    """是否需要人工确认。当前配置：所有写操作都要确认。"""
    return Guardrails.REQUIRE_CONFIRM_ALL_WRITES
