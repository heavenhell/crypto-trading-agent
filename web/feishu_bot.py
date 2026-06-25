"""
飞书自定义机器人 —— 在飞书群聊里和交易 agent 对话。

启动：python web/feishu_bot.py
监听地址：http://localhost:8000/feishu/webhook

配置：
  1. 在飞书群 → 设置 → 群机器人 → 添加自定义机器人
  2. 复制 webhook URL → 填入 .env 的 FEISHU_WEBHOOK_URL
  3. (可选) 设置出站 webhook → 指向 http://<你的IP>:8000/feishu/webhook

安全限制：
  - 飞书群聊仅支持只读查询（行情/余额/TK/情绪）
  - 下单操作会提示用户去 Web 界面或 CLI 确认
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import logging
import threading
from urllib.request import Request, urlopen

from flask import Flask, request, jsonify
from langchain_core.messages import HumanMessage

from config.settings import FEISHU_WEBHOOK_URL
from agent.trade_agent import build_graph

logger = logging.getLogger(__name__)

app = Flask(__name__)
graph = None  # 延迟初始化


def get_graph():
    global graph
    if graph is None:
        graph = build_graph()
    return graph


# ==================== 飞书 webhook 发送 ====================

def send_feishu_text(text: str) -> bool:
    """向飞书群发送文本消息。"""
    if not FEISHU_WEBHOOK_URL:
        logger.warning("未配置 FEISHU_WEBHOOK_URL，无法发送飞书消息")
        return False
    payload = json.dumps({
        "msg_type": "text",
        "content": {"text": text},
    }).encode("utf-8")
    try:
        req = Request(
            FEISHU_WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
            if result.get("StatusCode") == 0:
                return True
            logger.warning("飞书发送失败: %s", result)
            return False
    except Exception as e:
        logger.warning("飞书发送异常: %s", e)
        return False


# ==================== Agent 调用 ====================

def run_agent(user_text: str) -> str:
    """调用 agent 处理用户输入，返回 AI 回复文本。"""
    try:
        g = get_graph()
        result = g.invoke(
            {
                "messages": [HumanMessage(content=user_text)],
                "last_user_query": user_text,
                "pending_order": None,
            },
            {"configurable": {"thread_id": "feishu-session"}},
        )

        # 如果有人工确认中断 → 飞书群不允许下单，直接告知
        if "__interrupt__" in result:
            return (
                "检测到下单意图。出于安全考虑，飞书群聊不支持直接下单。\n"
                "请在 Web 界面 (http://localhost:7860) 或 CLI (python main.py) 进行交易操作。"
            )

        # 提取 AI 回复
        for m in reversed(result.get("messages", [])):
            if getattr(m, "type", None) == "ai" and m.content:
                return m.content

        return "(无回复)"

    except Exception as e:
        logger.exception("Agent 处理失败")
        return f"Agent 处理出错: {e}"


# ==================== Flask 路由 ====================

@app.route("/feishu/webhook", methods=["POST"])
def feishu_webhook():
    """
    接收飞书出站 webhook 消息。
    飞书 POST 过来的格式：
    {
      "timestamp": "...",
      "sign": "...",
      "msg_type": "text",
      "content": {"text": "用户发的内容"}
    }
    """
    data = request.get_json(silent=True) or {}

    # 飞书 URL 验证（首次配置时飞书会发 challenge）
    if "challenge" in data:
        return jsonify({"challenge": data["challenge"]})

    # 提取用户文本
    msg_type = data.get("msg_type", "text")
    if msg_type == "text":
        user_text = data.get("content", {}).get("text", "")
    elif msg_type == "post":
        # 富文本消息
        post = data.get("content", {}).get("post", {})
        parts = []
        for para in post.get("zh_cn", {}).get("content", [[]])[0] if post else []:
            for seg in para if isinstance(para, list) else [para]:
                if isinstance(seg, dict) and seg.get("tag") == "text":
                    parts.append(seg.get("text", ""))
        user_text = "".join(parts) if parts else ""
    else:
        return jsonify({"status": "ignored"})

    user_text = user_text.strip()
    if not user_text:
        return jsonify({"status": "empty"})

    logger.info("飞书收到: %s", user_text[:200])

    # 异步处理：先回 200，再处理+回复（避免飞书超时重试）
    def _process():
        reply = run_agent(user_text)
        # 飞书文本限制 20000 字符，超了就截断
        if len(reply) > 19000:
            reply = reply[:19000] + "\n...(内容过长已截断)"
        send_feishu_text(reply)

    threading.Thread(target=_process, daemon=True).start()
    return jsonify({"status": "processing"})


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


# ==================== 主函数 ====================

def main():
    if not FEISHU_WEBHOOK_URL:
        print("=" * 55)
        print("⚠️  未配置 FEISHU_WEBHOOK_URL")
        print("   在 .env 中设置 FEISHU_WEBHOOK_URL=你的飞书webhook地址")
        print("   飞书群 → 设置 → 群机器人 → 添加自定义机器人 → 复制webhook")
        print("=" * 55)
        print()

    print("飞书机器人服务启动: http://0.0.0.0:8000")
    print("Webhook 端点: POST /feishu/webhook")
    print("健康检查:     GET  /health")
    print()
    app.run(host="0.0.0.0", port=8000, debug=False)


if __name__ == "__main__":
    main()
