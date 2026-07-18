"""Pure classification for mixed LLM tool-call batches."""

from __future__ import annotations

from typing import Any


def partition_tool_calls(
    tool_calls: list[dict[str, Any]],
    proposal_name: str = "propose_order",
) -> tuple[dict[str, Any] | None, list[tuple[str, dict[str, Any]]]]:
    """Choose one primary proposal and classify every remaining tool call.

    The caller must produce one ToolMessage for every returned secondary item.
    """
    primary = next((call for call in tool_calls if call.get("name") == proposal_name), None)
    secondary: list[tuple[str, dict[str, Any]]] = []
    for call in tool_calls:
        if primary is not None and call.get("id") == primary.get("id"):
            continue
        kind = "reject_extra_order" if call.get("name") == proposal_name else "execute_read"
        secondary.append((kind, call))
    return primary, secondary
