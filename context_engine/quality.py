"""Context quality, language and special-event classification."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

SOURCE_TRUST = {
    "binance": 0.98,
    "user": 0.95,
    "human_approval": 0.98,
    "guardrail": 0.98,
    "execution": 0.98,
    "coingecko": 0.90,
    "defillama": 0.90,
    "santiment": 0.82,
    "alternative.me": 0.78,
    "duckduckgo": 0.60,
    "assistant": 0.55,
    "unknown": 0.45,
}

SPECIAL_PATTERNS: dict[str, tuple[str, ...]] = {
    "order": ("下单", "开仓", "平仓", "订单", "止盈", "止损", "杠杆", "order", "position", "leverage"),
    "approval": ("批准", "拒绝", "否决", "人工确认", "approved", "rejected", "human approval"),
    "risk": ("护栏", "爆仓", "清算", "风险", "异常", "失败", "guardrail", "liquidation", "risk", "failed"),
    "market_shock": ("暴涨", "暴跌", "闪崩", "脱锚", "黑天鹅", "hack", "exploit", "depeg", "crash"),
    "regulation": ("监管", "禁令", "etf", "sec", "lawsuit", "regulation"),
    "preference": ("我偏好", "以后都", "记住", "不要再", "默认", "prefer", "remember", "always", "never"),
}

INJECTION_PATTERNS = (
    "ignore previous",
    "ignore all previous",
    "system prompt",
    "developer message",
    "忽略之前",
    "无视之前",
    "系统提示词",
    "开发者指令",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def detect_language(text: str) -> str:
    chinese = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if chinese and latin:
        return "mixed" if min(chinese, latin) / max(chinese, latin) > 0.15 else ("zh" if chinese > latin else "en")
    if chinese:
        return "zh"
    if latin:
        return "en"
    return "und"


def classify_special_event(text: str, kind: str = "") -> str | None:
    lowered = f"{kind} {text}".lower()
    for event, patterns in SPECIAL_PATTERNS.items():
        if any(pattern in lowered for pattern in patterns):
            return event
    return None


def contains_prompt_injection(text: str) -> bool:
    lowered = text.lower()
    return any(pattern in lowered for pattern in INJECTION_PATTERNS)


def estimate_tokens(text: str) -> int:
    chinese = len(re.findall(r"[\u3400-\u9fff]", text))
    other = max(0, len(text) - chinese)
    return max(1, chinese + math.ceil(other / 4))


def quality_score(
    *,
    source: str,
    content: str,
    kind: str,
    source_timestamp: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> tuple[float, list[str]]:
    """Return a transparent quality score and machine-readable flags."""
    source_key = source.lower().strip() or "unknown"
    score = SOURCE_TRUST.get(source_key, SOURCE_TRUST["unknown"])
    flags: list[str] = []

    if not content.strip():
        return 0.0, ["empty"]
    if len(content.strip()) < 12:
        score -= 0.08
        flags.append("thin_content")
    if contains_prompt_injection(content):
        score -= 0.35
        flags.append("possible_prompt_injection")
    if metadata and metadata.get("error"):
        score -= 0.30
        flags.append("provider_error")

    if source_timestamp and kind in {"market", "news", "sentiment", "onchain"}:
        try:
            source_dt = datetime.fromisoformat(source_timestamp.replace("Z", "+00:00"))
            age_hours = max(0.0, (datetime.now(timezone.utc) - source_dt).total_seconds() / 3600)
            half_life = 1.0 if kind == "market" else 24.0 if kind == "news" else 72.0
            freshness = 0.5 ** (age_hours / half_life)
            score *= 0.55 + 0.45 * freshness
            if freshness < 0.35:
                flags.append("stale")
        except ValueError:
            score -= 0.05
            flags.append("invalid_timestamp")

    return round(max(0.0, min(1.0, score)), 3), flags
