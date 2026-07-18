"""Deterministic compression that never destroys raw or special-event text."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .quality import detect_language, estimate_tokens, utc_now


def _clip(text: str, limit: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def compress_items(session_id: str, items: list[dict[str, Any]], max_chars: int = 5000) -> dict[str, Any] | None:
    """Create an extractive multilingual summary while preserving event text verbatim.

    Raw records remain in SQLite and can always be retrieved. Pinned/special items are
    copied exactly into the summary, so order decisions, shocks and user language are
    never rewritten by an LLM.
    """
    items = [
        item
        for item in items
        if item.get("trust_state", "trusted") in {"trusted", "promoted"}
        and not item.get("quarantined", False)
    ]
    if not items:
        return None

    languages = Counter(item["language"] for item in items)
    language = languages.most_common(1)[0][0]
    special = [item for item in items if item.get("pinned") or item.get("special_event")]
    normal = [item for item in items if item not in special]
    lines: list[str] = []

    if special:
        lines.append("[特殊事件 / SPECIAL EVENTS — 原文保留]")
        for item in special:
            lines.append(
                f"- {item['created_at']} [{item.get('special_event') or item['kind']}] "
                f"{item['raw_content']}"
            )

    if normal:
        lines.append("[历史摘要 / HISTORY SUMMARY]")
        for item in normal:
            prefix = f"{item['created_at']} {item['role']}/{item['kind']}"
            lines.append(f"- {prefix}: {_clip(item['content'], 280)}")

    content = "\n".join(lines)
    if len(content) > max_chars:
        # Never truncate the special-event section. Trim only normal history.
        special_text = "\n".join(lines[: 1 + len(special)]) if special else ""
        remaining = max(0, max_chars - len(special_text) - 40)
        normal_lines = lines[1 + len(special) :] if special else lines
        normal_text = "\n".join(normal_lines)
        content = special_text + ("\n[压缩历史]\n" + _clip(normal_text, remaining) if remaining else "")

    return {
        "session_id": session_id,
        "created_at": utc_now(),
        "from_item_id": items[0]["id"],
        "to_item_id": items[-1]["id"],
        "language": language if language != "und" else detect_language(content),
        "content": content,
        "preserved_event_ids": [item["id"] for item in special],
        "token_estimate": estimate_tokens(content),
    }
