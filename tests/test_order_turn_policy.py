from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.order_turn_policy import current_turn_id, is_automatic_retry


def test_retry_policy_uses_structured_turn_identity_not_tool_text():
    messages = [
        HumanMessage(content="open BTC", id="human-1"),
        AIMessage(content="", tool_calls=[{
            "name": "propose_order",
            "args": {},
            "id": "call-1",
            "type": "tool_call",
        }]),
        ToolMessage(
            content="completely localized or changed result text",
            tool_call_id="call-1",
        ),
    ]
    turn_id = current_turn_id(messages)
    assert turn_id == "human-1"
    assert is_automatic_retry(turn_id, current_turn_id(messages))


def test_new_human_turn_allows_a_new_order():
    old_turn = current_turn_id([HumanMessage(content="old", id="human-1")])
    new_turn = current_turn_id([
        HumanMessage(content="old", id="human-1"),
        HumanMessage(content="new", id="human-2"),
    ])
    assert not is_automatic_retry(old_turn, new_turn)
