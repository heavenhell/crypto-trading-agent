import pytest

import config.settings as settings


def test_mainnet_and_testnet_credentials_are_isolated():
    environ = {
        "BINANCE_SPOT_TESTNET_API_KEY": "spot-test",
        "BINANCE_SPOT_TESTNET_SECRET": "spot-test-secret",
        "BINANCE_FUTURES_TESTNET_API_KEY": "futures-test",
        "BINANCE_FUTURES_TESTNET_SECRET": "futures-test-secret",
        "BINANCE_SPOT_MAINNET_API_KEY": "spot-live",
        "BINANCE_SPOT_MAINNET_SECRET": "spot-live-secret",
        "BINANCE_FUTURES_MAINNET_API_KEY": "futures-live",
        "BINANCE_FUTURES_MAINNET_SECRET": "futures-live-secret",
    }
    test_spot, test_futures = settings._keys_for_mode("testnet", environ)
    live_spot, live_futures = settings._keys_for_mode("mainnet", environ)
    assert test_spot["apiKey"] == "spot-test"
    assert test_futures["apiKey"] == "futures-test"
    assert live_spot["apiKey"] == "spot-live"
    assert live_futures["apiKey"] == "futures-live"


def test_mainnet_requires_exact_confirmation(monkeypatch):
    monkeypatch.setattr(settings, "TRADING_MODE", "mainnet")
    monkeypatch.setattr(settings, "_mainnet_confirmed", False)
    monkeypatch.delenv("MAINNET_CONFIRMATION", raising=False)
    with pytest.raises(RuntimeError, match="Mainnet startup blocked"):
        settings.require_trading_mode_confirmation(supplied_confirmation="almost")
    settings.require_trading_mode_confirmation(
        supplied_confirmation=settings.MAINNET_CONFIRMATION_PHRASE
    )
