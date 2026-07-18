"""Central configuration and hard safety boundaries."""

from __future__ import annotations

import hmac
import os
from collections.abc import Mapping
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv(override=True)

VALID_TRADING_MODES = {"testnet", "mainnet"}
TRADING_MODE = os.getenv("TRADING_MODE", "testnet").strip().lower()
if TRADING_MODE not in VALID_TRADING_MODES:
    raise ValueError(f"TRADING_MODE must be one of {sorted(VALID_TRADING_MODES)}")

MAINNET_CONFIRMATION_PREFIX = "I UNDERSTAND THIS USES REAL MONEY"
_mainnet_confirmed_on: str | None = None


def mainnet_confirmation_phrase(now: datetime | None = None) -> str:
    """Return the UTC-dated phrase required for real-money access today."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return f"{MAINNET_CONFIRMATION_PREFIX} {current.astimezone(timezone.utc).date().isoformat()}"


def _keys_for_mode(mode: str, environ: Mapping[str, str | None]) -> tuple[dict, dict]:
    """Select credentials without ever reusing TESTNET-named variables on mainnet."""
    suffix = "MAINNET" if mode == "mainnet" else "TESTNET"
    return (
        {
            "apiKey": environ.get(f"BINANCE_SPOT_{suffix}_API_KEY"),
            "secret": environ.get(f"BINANCE_SPOT_{suffix}_SECRET"),
        },
        {
            "apiKey": environ.get(f"BINANCE_FUTURES_{suffix}_API_KEY"),
            "secret": environ.get(f"BINANCE_FUTURES_{suffix}_SECRET"),
        },
    )


def require_trading_mode_confirmation(
    *,
    interactive: bool = False,
    supplied_confirmation: str | None = None,
) -> None:
    """Block mainnet access unless today's UTC-dated phrase is supplied."""
    global _mainnet_confirmed_on
    if TRADING_MODE != "mainnet":
        return
    expected = mainnet_confirmation_phrase()
    confirmation_date = expected.rsplit(" ", 1)[-1]
    if _mainnet_confirmed_on == confirmation_date:
        return

    print("\n" + "!" * 72)
    print("!!! MAINNET REAL-MONEY MODE — ORDERS WILL USE REAL FUNDS !!!")
    print("!" * 72)
    if interactive:
        provided = input(f'Type exactly "{expected}" to continue:\n> ').strip()
    else:
        provided = supplied_confirmation or os.getenv("MAINNET_CONFIRMATION", "")

    if not hmac.compare_digest(str(provided), expected):
        raise RuntimeError(
            "Mainnet startup blocked: MAINNET_CONFIRMATION is missing, invalid, "
            "or expired. See README for the UTC-dated confirmation format."
        )
    _mainnet_confirmed_on = confirmation_date


class Guardrails:
    MAX_ORDER_USDT = float(os.getenv("MAX_ORDER_USDT", "100"))
    MAX_LEVERAGE = int(os.getenv("MAX_LEVERAGE", "20"))
    MAX_DAILY_LOSS_USDT = float(os.getenv("MAX_DAILY_LOSS_USDT", "50"))
    DAILY_LOSS_TIMEZONE = os.getenv("DAILY_LOSS_TIMEZONE", "UTC").strip() or "UTC"
    DAILY_PNL_CACHE_SECONDS = int(os.getenv("DAILY_PNL_CACHE_SECONDS", "45"))
    ALLOWED_SYMBOLS = {"BTC", "ETH", "BNB"}
    MARGIN_MODE = "isolated"
    REQUIRE_CONFIRM_ALL_WRITES = True


if Guardrails.MAX_ORDER_USDT <= 0:
    raise ValueError("MAX_ORDER_USDT must be positive")
if Guardrails.MAX_LEVERAGE <= 0:
    raise ValueError("MAX_LEVERAGE must be positive")
if Guardrails.MAX_DAILY_LOSS_USDT <= 0:
    raise ValueError("MAX_DAILY_LOSS_USDT must be positive")
if not 0 <= Guardrails.DAILY_PNL_CACHE_SECONDS <= 60:
    raise ValueError("DAILY_PNL_CACHE_SECONDS must be between 0 and 60")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")
LLM_CONFIG = {
    "openai": {
        "model": "gpt-4o",
        "api_key": os.getenv("OPENAI_API_KEY"),
        "base_url": None,
    },
    "deepseek": {
        "model": "deepseek-chat",
        "api_key": os.getenv("DEEPSEEK_API_KEY"),
        "base_url": "https://api.deepseek.com/v1",
    },
}

SPOT_KEYS, FUTURES_KEYS = _keys_for_mode(TRADING_MODE, os.environ)

FEISHU_WEBHOOK_URL = os.getenv("FEISHU_WEBHOOK_URL", "")
FEISHU_WEBHOOK_SECRET = os.getenv("FEISHU_WEBHOOK_SECRET", "")
FEISHU_VERIFICATION_TOKEN = os.getenv("FEISHU_VERIFICATION_TOKEN", "")
FEISHU_BIND_HOST = os.getenv("FEISHU_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"
FEISHU_BIND_PORT = int(os.getenv("FEISHU_BIND_PORT", "8000"))

API_BIND_HOST = os.getenv("API_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"
API_BIND_PORT = int(os.getenv("API_BIND_PORT", "8000"))
LOCAL_API_TOKEN = os.getenv("LOCAL_API_TOKEN", "").strip()
