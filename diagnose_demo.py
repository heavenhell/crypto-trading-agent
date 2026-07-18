"""Diagnose the shared Binance Demo Trading configuration.

This script is read-only. It reuses the same exchange factories as the Agent,
so a successful diagnosis exercises the exact endpoint configuration used by
production code. The process exits non-zero if either market is unavailable.
"""
import sys
from collections.abc import Callable

import ccxt

from exchange import demo_api_urls, make_futures_exchange, make_spot_exchange


def _diagnose(
    label: str,
    factory: Callable[[], object],
    symbol: str,
) -> bool:
    print(f"\n[{label}] checking {symbol}")
    try:
        exchange = factory()
        ticker = exchange.fetch_ticker(symbol)
        balance = exchange.fetch_balance()
        usdt = balance.get("USDT", {}).get("free", 0)
        print(f"  [OK] last price: {ticker.get('last')}")
        print(f"  [OK] available USDT: {usdt}")
        return True
    except Exception as exc:
        print(f"  [FAIL] {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    print(f"ccxt version: {ccxt.__version__}")
    print("Configured Demo Trading endpoints:")
    for name, url in demo_api_urls().items():
        print(f"  {name}: {url}")

    results = [
        _diagnose("spot", make_spot_exchange, "BTC/USDT"),
        _diagnose("futures", make_futures_exchange, "BTC/USDT:USDT"),
    ]
    if all(results):
        print("\n[OK] Both Demo Trading connections are healthy.")
        return 0
    print("\n[FAIL] One or more Demo Trading connections failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
