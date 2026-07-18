"""Read-only Feishu bridge with authenticated inbound callbacks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import sys
import threading
import time
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, jsonify, request
from langchain_core.messages import HumanMessage

from config.settings import (
    FEISHU_BIND_HOST,
    FEISHU_BIND_PORT,
    FEISHU_VERIFICATION_TOKEN,
    FEISHU_WEBHOOK_SECRET,
    FEISHU_WEBHOOK_URL,
    require_trading_mode_confirmation,
)

logger = logging.getLogger(__name__)
app = Flask(__name__)
graph = None


def get_graph():
    global graph
    if graph is None:
        # Keep module import and authenticated health/callback validation free
        # from LLM credentials. Build the trading graph only for a real message.
        from agent.trade_agent import build_graph

        graph = build_graph()
    return graph


def _outbound_signature(timestamp: int) -> str:
    """Create the signature required by a secured custom-bot webhook."""
    string_to_sign = f"{timestamp}\n{FEISHU_WEBHOOK_SECRET}".encode("utf-8")
    digest = hmac.new(string_to_sign, digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def send_feishu_text(text: str) -> bool:
    if not FEISHU_WEBHOOK_URL:
        logger.warning("未配置 FEISHU_WEBHOOK_URL，无法发送飞书消息")
        return False
    payload: dict = {
        "msg_type": "text",
        "content": {"text": text},
    }
    if FEISHU_WEBHOOK_SECRET:
        timestamp = int(time.time())
        payload.update({
            "timestamp": str(timestamp),
            "sign": _outbound_signature(timestamp),
        })
    try:
        req = Request(
            FEISHU_WEBHOOK_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=10) as response:
            result = json.loads(response.read().decode())
            if result.get("StatusCode") == 0 or result.get("code") == 0:
                return True
            logger.warning("飞书发送失败: %s", result)
    except Exception:
        logger.exception("飞书发送异常")
    return False


def _callback_token(data: dict) -> str:
    header = data.get("header")
    if isinstance(header, dict) and header.get("token"):
        return str(header["token"])
    return str(data.get("token") or "")


def _verify_callback(data: dict) -> bool:
    if not FEISHU_VERIFICATION_TOKEN:
        return False
    return hmac.compare_digest(_callback_token(data), FEISHU_VERIFICATION_TOKEN)


def _message_payload(data: dict) -> tuple[str, str]:
    """Return (text, stable privacy-preserving session id) for v1/v2 callbacks."""
    event = data.get("event")
    if isinstance(event, dict) and isinstance(event.get("message"), dict):
        message = event["message"]
        msg_type = str(message.get("message_type") or "text")
        raw_content = message.get("content") or "{}"
        try:
            content = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
        except json.JSONDecodeError:
            content = {}
        user_text = str(content.get("text") or "") if msg_type == "text" else ""
        sender = event.get("sender") if isinstance(event.get("sender"), dict) else {}
        sender_id = sender.get("sender_id") if isinstance(sender.get("sender_id"), dict) else {}
        identity = (
            message.get("chat_id")
            or sender_id.get("open_id")
            or sender_id.get("user_id")
            or data.get("event_id")
            or "unknown"
        )
    else:
        msg_type = str(data.get("msg_type") or "text")
        content = data.get("content") if isinstance(data.get("content"), dict) else {}
        user_text = str(content.get("text") or "") if msg_type == "text" else ""
        identity = data.get("open_id") or data.get("chat_id") or "legacy"

    digest = hashlib.sha256(str(identity).encode("utf-8")).hexdigest()[:24]
    return user_text.strip(), f"feishu-{digest}"


def run_agent(user_text: str, session_id: str) -> str:
    try:
        result = get_graph().invoke(
            {
                "messages": [HumanMessage(content=user_text)],
                "last_user_query": user_text,
                "pending_order": None,
            },
            {"configurable": {"thread_id": session_id}},
        )
        if "__interrupt__" in result:
            return (
                "检测到下单意图。飞书仅支持只读查询；"
                "请在本机 Web 界面或 CLI 完成人工确认。"
            )
        for message in reversed(result.get("messages", [])):
            if getattr(message, "type", None) == "ai" and message.content:
                return str(message.content)
        return "(无回复)"
    except Exception as exc:
        logger.exception("Agent 处理失败")
        return f"Agent 处理出错: {exc}"


@app.route("/feishu/webhook", methods=["POST"])
def feishu_webhook():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not _verify_callback(data):
        return jsonify({"status": "unauthorized"}), 401

    if "challenge" in data:
        return jsonify({"challenge": data["challenge"]})

    user_text, session_id = _message_payload(data)
    if not user_text:
        return jsonify({"status": "ignored"})

    def _process():
        reply = run_agent(user_text, session_id)
        if len(reply) > 19000:
            reply = reply[:19000] + "\n...(内容过长已截断)"
        send_feishu_text(reply)

    threading.Thread(target=_process, daemon=True).start()
    return jsonify({"status": "processing"})


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "inbound_auth": bool(FEISHU_VERIFICATION_TOKEN),
        "bind_host": FEISHU_BIND_HOST,
    })


def main():
    require_trading_mode_confirmation()
    if not FEISHU_VERIFICATION_TOKEN:
        raise RuntimeError(
            "拒绝启动：必须配置 FEISHU_VERIFICATION_TOKEN 验证入站事件来源"
        )
    if FEISHU_BIND_HOST not in {"127.0.0.1", "localhost", "::1"}:
        print("⚠️ 飞书服务正在非本机地址监听；请确保前方是 HTTPS 反向代理和防火墙。")
    print(f"飞书机器人服务启动: http://{FEISHU_BIND_HOST}:{FEISHU_BIND_PORT}")
    app.run(host=FEISHU_BIND_HOST, port=FEISHU_BIND_PORT, debug=False)


if __name__ == "__main__":
    main()
