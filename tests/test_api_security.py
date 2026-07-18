import threading

from fastapi.testclient import TestClient
import pytest

import api.app as api_app


def test_configured_api_token_is_required(monkeypatch):
    monkeypatch.setattr(api_app, "LOCAL_API_TOKEN", "local-secret")
    monkeypatch.setattr(api_app, "_is_loopback", lambda _host: True)
    client = TestClient(api_app.app)

    assert client.get("/api/health").status_code == 401
    response = client.get(
        "/api/health",
        headers={"Authorization": "Bearer local-secret"},
    )
    assert response.status_code == 200


def test_remote_api_is_rejected_without_token(monkeypatch):
    monkeypatch.setattr(api_app, "LOCAL_API_TOKEN", "")
    monkeypatch.setattr(api_app, "_is_loopback", lambda _host: False)
    client = TestClient(api_app.app)
    response = client.get("/api/health")
    assert response.status_code == 403


def test_non_loopback_startup_requires_token(monkeypatch):
    monkeypatch.setattr(api_app, "API_BIND_HOST", "0.0.0.0")
    monkeypatch.setattr(api_app, "LOCAL_API_TOKEN", "")
    monkeypatch.setattr(api_app, "init_db", lambda: None)
    with pytest.raises(RuntimeError, match="LOCAL_API_TOKEN"):
        api_app.startup()


def test_different_sessions_do_not_share_one_global_lock():
    first_entered = threading.Event()
    second_entered = threading.Event()
    release = threading.Event()

    def first():
        with api_app._session_guard("session-a"):
            first_entered.set()
            release.wait(timeout=2)

    def second():
        first_entered.wait(timeout=2)
        with api_app._session_guard("session-b"):
            second_entered.set()

    first_thread = threading.Thread(target=first)
    second_thread = threading.Thread(target=second)
    first_thread.start()
    second_thread.start()
    assert second_entered.wait(timeout=1)
    release.set()
    first_thread.join(timeout=2)
    second_thread.join(timeout=2)
    assert not first_thread.is_alive()
    assert not second_thread.is_alive()


def test_same_session_remains_serialized():
    first_entered = threading.Event()
    second_entered = threading.Event()
    release = threading.Event()

    def first():
        with api_app._session_guard("same-session"):
            first_entered.set()
            release.wait(timeout=2)

    def second():
        first_entered.wait(timeout=2)
        with api_app._session_guard("same-session"):
            second_entered.set()

    first_thread = threading.Thread(target=first)
    second_thread = threading.Thread(target=second)
    first_thread.start()
    second_thread.start()
    assert not second_entered.wait(timeout=0.1)
    release.set()
    assert second_entered.wait(timeout=1)
    first_thread.join(timeout=2)
    second_thread.join(timeout=2)
