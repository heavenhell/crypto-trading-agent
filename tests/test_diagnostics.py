import check_connection
import diagnose_demo


class HealthyExchange:
    def fetch_ticker(self, _symbol):
        return {"last": 100}

    def fetch_balance(self):
        return {"USDT": {"free": 50}}


def test_check_connection_returns_zero_when_both_markets_are_healthy(monkeypatch):
    monkeypatch.setattr(check_connection, "get_spot", HealthyExchange)
    monkeypatch.setattr(check_connection, "get_futures", HealthyExchange)

    assert check_connection.main() == 0


def test_check_connection_returns_nonzero_for_partial_failure(monkeypatch):
    def unavailable():
        raise TimeoutError("offline")

    monkeypatch.setattr(check_connection, "get_spot", HealthyExchange)
    monkeypatch.setattr(check_connection, "get_futures", unavailable)

    assert check_connection.main() == 1


def test_diagnose_demo_returns_nonzero_for_partial_failure(monkeypatch):
    def unavailable():
        raise TimeoutError("offline")

    monkeypatch.setattr(diagnose_demo, "make_spot_exchange", HealthyExchange)
    monkeypatch.setattr(diagnose_demo, "make_futures_exchange", unavailable)

    assert diagnose_demo.main() == 1
