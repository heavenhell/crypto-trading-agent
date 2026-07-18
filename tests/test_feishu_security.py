import base64
import hashlib
import hmac

import web.feishu_bot as feishu


def test_callback_requires_verification_token(monkeypatch):
    monkeypatch.setattr(feishu, "FEISHU_VERIFICATION_TOKEN", "expected-token")
    client = feishu.app.test_client()
    response = client.post(
        "/feishu/webhook",
        json={"token": "wrong", "challenge": "secret-challenge"},
    )
    assert response.status_code == 401
    assert "challenge" not in response.get_json()


def test_verified_challenge_is_returned(monkeypatch):
    monkeypatch.setattr(feishu, "FEISHU_VERIFICATION_TOKEN", "expected-token")
    client = feishu.app.test_client()
    response = client.post(
        "/feishu/webhook",
        json={"token": "expected-token", "challenge": "challenge-value"},
    )
    assert response.status_code == 200
    assert response.get_json() == {"challenge": "challenge-value"}


def test_outbound_signature_matches_feishu_algorithm(monkeypatch):
    monkeypatch.setattr(feishu, "FEISHU_WEBHOOK_SECRET", "secret")
    timestamp = 1720000000
    key = f"{timestamp}\nsecret".encode()
    expected = base64.b64encode(
        hmac.new(key, digestmod=hashlib.sha256).digest()
    ).decode()
    assert feishu._outbound_signature(timestamp) == expected


def test_sessions_are_isolated_by_chat_identity():
    first = {
        "event": {
            "message": {
                "message_type": "text",
                "content": '{"text":"hello"}',
                "chat_id": "chat-a",
            }
        }
    }
    second = {
        "event": {
            "message": {
                "message_type": "text",
                "content": '{"text":"hello"}',
                "chat_id": "chat-b",
            }
        }
    }
    assert feishu._message_payload(first)[1] != feishu._message_payload(second)[1]
