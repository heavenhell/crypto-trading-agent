"""
阶段 0 自检 —— 只读、零风险。验证 testnet 连接是否通。
跑这个之前先：
  1. cp .env.example .env 并填好 key
  2. pip install -r requirements.txt
运行：python check_connection.py
"""
import sys

from exchange import get_spot, get_futures


def main() -> int:
    print("=" * 50)
    print("阶段 0：testnet 连通性自检（不涉及任何交易）")
    print("=" * 50)

    healthy = True

    # --- 现货 ---
    try:
        spot = get_spot()
        ticker = spot.fetch_ticker("BTC/USDT")
        print(f"\n[现货] [OK] 连接成功")
        print(f"  BTC/USDT 最新价: {ticker['last']}")
        bal = spot.fetch_balance()
        usdt = bal.get("USDT", {}).get("free", 0)
        print(f"  现货 USDT 余额: {usdt}")
    except Exception as e:
        healthy = False
        print(f"\n[现货] [FAIL] 失败: {e}")
        print("  排查：现货 key 是否来自 testnet.binance.vision？")

    # --- 合约 ---
    try:
        fut = get_futures()
        ticker = fut.fetch_ticker("BTC/USDT:USDT")
        print(f"\n[合约] [OK] 连接成功")
        print(f"  BTC 永续 最新价: {ticker['last']}")
        bal = fut.fetch_balance()
        usdt = bal.get("USDT", {}).get("free", 0)
        print(f"  合约 USDT 余额: {usdt}")
    except Exception as e:
        healthy = False
        print(f"\n[合约] [FAIL] 失败: {e}")
        print("  排查：合约 key 是否来自 testnet.binancefuture.com？（与现货不同）")

    if healthy:
        print("\n[OK] 两个连接都正常，可以进入下一阶段。")
        return 0
    print("\n[FAIL] 至少一个连接失败，请先修复连接问题。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
