"""Structured per-user-turn order retry policy."""

from __future__ import annotations

import hashlib

from langchain_core.messages import HumanMessage


def current_turn_id(messages: list) -> str:
    """Return a stable identifier for the latest human turn."""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, HumanMessage):
            if getattr(message, "id", None):
                return str(message.id)
            content_hash = hashlib.sha256(
                str(message.content).encode("utf-8")
            ).hexdigest()
            return f"{index}:{content_hash}"
    return "no-human-turn"


def is_automatic_retry(last_resolved_turn: str | None, turn_id: str) -> bool:
    """A second proposal in an already-resolved human turn is an automatic retry."""
    return bool(last_resolved_turn) and last_resolved_turn == turn_id
