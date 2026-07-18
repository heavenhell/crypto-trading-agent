import pytest

from config.settings import Guardrails
from tools.guardrails import check_order


@pytest.fixture(autouse=True)
def no_real_daily_pnl_call(monkeypatch):
    monkeypatch.setattr("tools.guardrails.cached_daily_realized_pnl", lambda: 0.0)


def test_amount_usdt_is_futures_margin_without_fetching_price():
    def unexpected_fetch(_market: str, _base: str):
        raise AssertionError("amount_usdt path must not fetch a market price")

    passed, reason = check_order({
        "market": "futures",
        "action": "open_long",
        "symbol": "ETH",
        "amount_usdt": Guardrails.MAX_ORDER_USDT,
        "leverage": Guardrails.MAX_LEVERAGE,
    }, price_fetcher=unexpected_fetch)

    assert passed, reason


def test_coin_amount_uses_notional_divided_by_leverage():
    price_fetcher = lambda market, base: 3000

    passed, reason = check_order({
        "market": "futures",
        "action": "open_long",
        "symbol": "ETH",
        "amount": 0.05,
        "leverage": 5,
    }, price_fetcher=price_fetcher)
    assert passed, reason

    passed, reason = check_order({
        "market": "futures",
        "action": "open_long",
        "symbol": "ETH",
        "amount": 0.2,
        "leverage": 5,
    }, price_fetcher=price_fetcher)
    assert not passed
    assert "超过上限" in reason


def test_spot_coin_amount_uses_full_notional():
    price_fetcher = lambda market, base: 50_000
    base_order = {
        "market": "spot",
        "action": "limit_buy",
        "symbol": "BTC",
        "price": 49_000,
    }

    passed, reason = check_order(
        {**base_order, "amount": 0.002},
        price_fetcher=price_fetcher,
    )
    assert passed, reason

    passed, reason = check_order(
        {**base_order, "amount": 0.0021},
        price_fetcher=price_fetcher,
    )
    assert not passed
    assert "超过上限" in reason


def test_price_failure_is_fail_closed():
    def unavailable_price(_market: str, _base: str):
        raise TimeoutError("offline")

    passed, reason = check_order({
        "market": "futures",
        "action": "open_short",
        "symbol": "ETH",
        "amount": 0.05,
        "leverage": 5,
    }, price_fetcher=unavailable_price)

    assert not passed
    assert "无法获取 ETH 市场价格" in reason


def test_open_requires_exactly_one_amount_field():
    base = {
        "market": "futures",
        "action": "open_short",
        "symbol": "BTC",
        "leverage": 10,
    }
    passed, _ = check_order(base)
    assert not passed
    passed, _ = check_order({**base, "amount": 0.01, "amount_usdt": 50})
    assert not passed


@pytest.mark.parametrize(
    ("value", "expected_fragment"),
    [
        (float("nan"), "必须大于 0"),
        (float("inf"), "必须大于 0"),
        (0, "必须大于 0"),
        (-1, "必须大于 0"),
        ("bad", "必须是有效数字"),
    ],
)
def test_invalid_amounts_are_rejected(value, expected_fragment):
    passed, reason = check_order({
        "market": "futures",
        "action": "open_long",
        "symbol": "BTC",
        "amount_usdt": value,
        "leverage": 10,
    })
    assert not passed
    assert expected_fragment in reason


@pytest.mark.parametrize(
    ("order", "expected_fragment"),
    [
        (
            {
                "market": "spot",
                "action": "buy",
                "symbol": "DOGE",
                "amount_usdt": 50,
            },
            "不在允许列表",
        ),
        (
            {
                "market": "futures",
                "action": "open_long",
                "symbol": "ETH",
                "amount_usdt": 50,
                "leverage": Guardrails.MAX_LEVERAGE + 1,
            },
            "杠杆",
        ),
        (
            {
                "market": "spot",
                "action": "buy",
                "symbol": "BTC",
                "amount_usdt": Guardrails.MAX_ORDER_USDT + 1,
            },
            "超过上限",
        ),
    ],
)
def test_core_limits_reject_invalid_orders(order, expected_fragment):
    passed, reason = check_order(order)
    assert not passed
    assert expected_fragment in reason


def test_daily_loss_limit_blocks_new_risk():
    passed, reason = check_order(
        {
            "market": "futures",
            "action": "open_long",
            "symbol": "BTC",
            "amount_usdt": 10,
            "leverage": 2,
        },
        daily_pnl_fetcher=lambda: -Guardrails.MAX_DAILY_LOSS_USDT,
    )
    assert not passed
    assert "熔断" in reason


def test_daily_pnl_failure_is_fail_closed():
    def failed():
        raise TimeoutError("income endpoint unavailable")

    passed, reason = check_order(
        {
            "market": "spot",
            "action": "buy",
            "symbol": "BTC",
            "amount_usdt": 10,
        },
        daily_pnl_fetcher=failed,
    )
    assert not passed
    assert "停止新增风险" in reason


@pytest.mark.parametrize(
    ("market", "action"),
    [("futures", "close"), ("futures", "cancel"), ("spot", "cancel")],
)
def test_daily_loss_does_not_block_risk_reducing_actions(market, action):
    order = {"market": market, "action": action, "symbol": "BTC"}
    if action == "cancel" and market == "spot":
        order["order_id"] = "123"
    passed, reason = check_order(
        order,
        daily_pnl_fetcher=lambda: -10_000,
    )
    assert passed, reason


def test_percentage_take_profit_requires_explicit_side():
    passed, reason = check_order({
        "market": "futures",
        "action": "close",
        "symbol": "ETH",
        "take_profit_percent": 50,
    })
    assert not passed
    assert "side" in reason

    passed, reason = check_order({
        "market": "futures",
        "action": "close",
        "symbol": "ETH",
        "side": "short",
        "take_profit_percent": 50,
    })
    assert passed, reason
