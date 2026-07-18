"""
Gradio Web 聊天界面 —— 浏览器里和交易 agent 对话。

启动：python web/gradio_app.py
浏览器打开 http://localhost:7860

支持：
  - 查询（行情/余额/持仓/技术指标/市场情绪）
  - 下单（护栏 + 人工确认，界面上显示批准/拒绝按钮）
  - interrupt 暂停确认 → 按钮 resume
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gradio as gr
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from config.settings import TRADING_MODE, require_trading_mode_confirmation

# 延迟初始化：等用户第一次发消息时才编译 graph（避免启动时卡住）
_graph = None
CONFIG = {"configurable": {"thread_id": "gradio-session"}}


def get_graph():
    global _graph
    if _graph is None:
        from agent.trade_agent import build_graph
        _graph = build_graph()
    return _graph


def _extract_ai_text(messages: list) -> str:
    """从消息列表里提取最后一条 AI 回复文本。"""
    for m in reversed(messages):
        if getattr(m, "type", None) == "ai" and m.content:
            return m.content
    return ""


def chat(user_input: str, history: list):
    """
    主聊天处理函数（generator）。
    第一步 yield：立即显示用户消息 + 思考中提示
    第二步 yield：替换为 AI 回复（或中断确认）

    普通查询 → 返回 AI 回复，confirm 隐藏
    下单触发 interrupt → 返回订单预览，confirm 显示
    """
    history = history or []

    # ── 第一帧：立即显示用户消息 ──
    history.append({"role": "user", "content": user_input})
    history.append({"role": "assistant", "content": "⏳ 正在思考..."})
    yield "", history, gr.update(visible=False), "", None

    # ── 检测是否有未完成的 interrupt（上次订单还没确认/拒绝）──
    try:
        g = get_graph()
        snap = g.get_state(CONFIG)
        if snap and snap.next:
            # 图卡在某个节点（通常是 human_confirm），先自动拒绝旧订单再处理新消息
            try:
                g.invoke(Command(resume="reject"), CONFIG)
            except Exception:
                pass  # 清理失败也继续
    except Exception:
        pass  # get_state 不可用时跳过

    try:
        result = get_graph().invoke(
            {
                "messages": [HumanMessage(content=user_input)],
                "last_user_query": user_input,
                "pending_order": None,
            },
            CONFIG,
        )

        # ── 检测是否有 interrupt（下单确认）──
        if "__interrupt__" in result:
            intr = result["__interrupt__"][0].value
            order = intr["order"]
            order_lines = ["**待确认订单（护栏已通过）**\n"]
            for k, v in order.items():
                order_lines.append(f"- **{k}**: {v}")
            order_summary = "\n".join(order_lines)

            # 替换掉 "思考中"
            history[-1] = {"role": "assistant", "content": order_summary + "\n\n请点击下方按钮批准或拒绝"}

            yield (
                "",
                history,
                gr.update(visible=True),            # 显示确认按钮
                order_summary,
                {"result": result, "order": order}, # 暂存状态
            )
            return

        # ── 普通查询：替换思考中为 AI 回复 ──
        reply = _extract_ai_text(result.get("messages", [])) or "(无回复)"
        history[-1] = {"role": "assistant", "content": reply}
        yield "", history, gr.update(visible=False), "", None

    except Exception as e:
        import traceback
        traceback.print_exc()
        history[-1] = {"role": "assistant", "content": f"❌ 出错: {e}"}
        yield "", history, gr.update(visible=False), "", None


def confirm_approve(pending_state, chatbot_history) -> tuple:
    """用户点击「批准」按钮。返回 (msg, chatbot, pending, confirm_row)。"""
    chatbot_history = chatbot_history or []
    if pending_state is None:
        chatbot_history.append({"role": "user", "content": "(已批准)"})
        chatbot_history.append({"role": "assistant", "content": "⚠️ 没有待确认订单"})
        return "", chatbot_history, None, gr.update(visible=False)
    try:
        result = get_graph().invoke(
            Command(resume="approve"),
            CONFIG,
        )

        # 检测是否又触发了 interrupt（LLM 执行后自己又提交了新订单）
        if "__interrupt__" in result:
            intr = result["__interrupt__"][0].value
            order = intr["order"]
            order_lines = ["**待确认订单（护栏已通过）**\n"]
            for k, v in order.items():
                order_lines.append(f"- **{k}**: {v}")
            order_summary = "\n".join(order_lines)
            chatbot_history.append({"role": "user", "content": "(已批准上一笔)"})
            chatbot_history.append({"role": "assistant", "content": order_summary + "\n\n请点击下方按钮批准或拒绝"})
            return "", chatbot_history, {"result": result, "order": order}, gr.update(visible=True)

        reply = _extract_ai_text(result.get("messages", [])) or "订单已执行"
        chatbot_history.append({"role": "user", "content": "(已批准)"})
        chatbot_history.append({"role": "assistant", "content": f"✅ {reply}"})
        return "", chatbot_history, None, gr.update(visible=False)
    except Exception as e:
        chatbot_history.append({"role": "user", "content": "(已批准)"})
        chatbot_history.append({"role": "assistant", "content": f"❌ 执行失败: {e}"})
        return "", chatbot_history, None, gr.update(visible=False)


def confirm_reject(pending_state, chatbot_history) -> tuple:
    """用户点击「拒绝」按钮。返回 (msg, chatbot, pending, confirm_row)。"""
    chatbot_history = chatbot_history or []
    if pending_state is None:
        chatbot_history.append({"role": "user", "content": "(已拒绝)"})
        chatbot_history.append({"role": "assistant", "content": "⚠️ 没有待确认订单"})
        return "", chatbot_history, None, gr.update(visible=False)
    try:
        result = get_graph().invoke(
            Command(resume="reject"),
            CONFIG,
        )

        # 检测是否又触发了 interrupt
        if "__interrupt__" in result:
            intr = result["__interrupt__"][0].value
            order = intr["order"]
            order_lines = ["**待确认订单（护栏已通过）**\n"]
            for k, v in order.items():
                order_lines.append(f"- **{k}**: {v}")
            order_summary = "\n".join(order_lines)
            chatbot_history.append({"role": "user", "content": "(已拒绝上一笔)"})
            chatbot_history.append({"role": "assistant", "content": order_summary + "\n\n请点击下方按钮批准或拒绝"})
            return "", chatbot_history, {"result": result, "order": order}, gr.update(visible=True)

        reply = _extract_ai_text(result.get("messages", [])) or "已取消"
        chatbot_history.append({"role": "user", "content": "(已拒绝)"})
        chatbot_history.append({"role": "assistant", "content": f"❌ {reply}"})
        return "", chatbot_history, None, gr.update(visible=False)
    except Exception as e:
        chatbot_history.append({"role": "user", "content": "(已拒绝)"})
        chatbot_history.append({"role": "assistant", "content": f"❌ 取消失败: {e}"})
        return "", chatbot_history, None, gr.update(visible=False)


def build_ui():
    mode_label = "MAINNET 真钱" if TRADING_MODE == "mainnet" else "TESTNET 假钱"
    with gr.Blocks(title="数字货币交易助手") as demo:
        gr.Markdown(f"""
        # 数字货币交易助手
        Binance {mode_label} · 现货 + 合约 · 技术分析 · 市场情绪
        """)

        chatbot = gr.Chatbot(height=500, label="对话")
        msg = gr.Textbox(
            placeholder="输入你的问题，如：BTC 现货多少钱？/ 市场情绪怎么样？/ BTC RSI 多少？/ 买 10 USDT BTC 现货",
            label="输入",
        )

        # 确认按钮（默认隐藏，触发 interrupt 时显示）
        with gr.Row(visible=False) as confirm_row:
            approve_btn = gr.Button("批准", variant="primary")
            reject_btn = gr.Button("拒绝", variant="stop")

        # 状态变量（Gradio 内部传递）
        pending = gr.State(None)  # 暂存 interrupt 结果

        # 提交消息
        msg.submit(
            fn=chat,
            inputs=[msg, chatbot],
            outputs=[msg, chatbot, confirm_row, gr.State(), pending],
        )

        # 批准
        approve_btn.click(
            fn=confirm_approve,
            inputs=[pending, chatbot],
            outputs=[msg, chatbot, pending, confirm_row],
        )

        # 拒绝
        reject_btn.click(
            fn=confirm_reject,
            inputs=[pending, chatbot],
            outputs=[msg, chatbot, pending, confirm_row],
        )

        gr.Markdown("""
        ---
        **示例查询**：BTC 现货多少钱 · 我的余额 · 持仓 · 市场情绪 · BTC RSI 1h · ETH MACD 4h · 买 10 USDT BTC 现货
        """)

    return demo


if __name__ == "__main__":
    require_trading_mode_confirmation(interactive=True)
    print("正在初始化 Agent（加载交易所+LLM）...")
    g = get_graph()
    print("Agent 初始化完成，启动 Web 界面...")
    demo = build_ui()
    demo.launch(server_name="127.0.0.1", share=False)
