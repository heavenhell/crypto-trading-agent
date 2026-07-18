"""Central configuration and hard safety boundaries."""

from __future__ import annotations

import hmac
import os
from collections.abc import Mapping

from dotenv import load_dotenv

load_dotenv(override=True)

VALID_TRADING_MODES = {"testnet", "mainnet"}
TRADING_MODE = os.getenv("TRADING_MODE", "testnet").strip().lower()
if TRADING_MODE not in VALID_TRADING_MODES:
    raise ValueError(f"TRADING_MODE must be one of {sorted(VALID_TRADING_MODES)}")

MAINNET_CONFIRMATION_PHRASE = "I UNDERSTAND THIS USES REAL MONEY"
_mainnet_confirmed = False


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
    """Block all mainnet exchange access until the exact phrase is supplied."""
    global _mainnet_confirmed
    if TRADING_MODE != "mainnet":
        return
    if _mainnet_confirmed:
        return

    print("\n" + "!" * 72)
    print("!!! MAINNET REAL-MONEY MODE — ORDERS WILL USE REAL FUNDS !!!")
    print("!" * 72)
    if interactive:
        provided = input(f'Type exactly "{MAINNET_CONFIRMATION_PHRASE}" to continue:\n> ').strip()
    else:
        provided = supplied_confirmation or os.getenv("MAINNET_CONFIRMATION", "")

    if not hmac.compare_digest(str(provided), MAINNET_CONFIRMATION_PHRASE):
        raise RuntimeError(
            "Mainnet startup blocked. Set MAINNET_CONFIRMATION to the exact "
            f'phrase "{MAINNET_CONFIRMATION_PHRASE}".'
        )
    _mainnet_confirmed = True


class Guardrails:
    MAX_ORDER_USDT = float(os.getenv("MAX_ORDER_USDT", "100"))
    MAX_LEVERAGE = int(os.getenv("MAX_LEVERAGE", "20"))
    MAX_DAILY_LOSS_USDT = float(os.getenv("MAX_DAILY_LOSS_USDT", "50"))
    DAILY_LOSS_TIMEZONE = os.getenv("DAILY_LOSS_TIMEZONE", "UTC").strip() or "UTC"
    ALLOWED_SYMBOLS = {"BTC", "ETH", "BNB"}
    MARGIN_MODE = "isolated"
    REQUIRE_CONFIRM_ALL_WRITES = True


if Guardrails.MAX_ORDER_USDT <= 0:
    raise ValueError("MAX_ORDER_USDT must be positive")
if Guardrails.MAX_LEVERAGE <= 0:
    raise ValueError("MAX_LEVERAGE must be positive")
if Guardrails.MAX_DAILY_LOSS_USDT <= 0:
    raise ValueError("MAX_DAILY_LOSS_USDT must be positive")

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
