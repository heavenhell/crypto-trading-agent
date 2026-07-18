"""Normalized adapters for mainstream crypto analytics APIs."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def _json_request(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: int = 12):
    if params:
        url = f"{url}?{urlencode(params)}"
    request_headers = {"User-Agent": "AtlasCryptoMCP/1.0", "Accept": "application/json"}
    request_headers.update(headers or {})
    request = Request(url, headers=request_headers)
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _clean_identifier(value: str) -> str:
    cleaned = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", cleaned):
        raise ValueError(f"Invalid provider identifier: {value!r}")
    return cleaned


def coingecko_markets(coin_ids: list[str], vs_currency: str = "usd") -> dict:
    ids = [_clean_identifier(value) for value in coin_ids[:20]]
    if not ids:
        raise ValueError("coin_ids cannot be empty")
    currency = _clean_identifier(vs_currency)
    key = os.getenv("COINGECKO_API_KEY", "").strip()
    headers = {"x-cg-demo-api-key": key} if key else {}
    rows = _json_request(
        "https://api.coingecko.com/api/v3/coins/markets",
        params={
            "vs_currency": currency,
            "ids": ",".join(ids),
            "price_change_percentage": "1h,24h,7d",
            "sparkline": "false",
        },
        headers=headers,
    )
    normalized = [
        {
            "id": row.get("id"),
            "symbol": str(row.get("symbol", "")).upper(),
            "name": row.get("name"),
            "price": row.get("current_price"),
            "market_cap": row.get("market_cap"),
            "market_cap_rank": row.get("market_cap_rank"),
            "volume_24h": row.get("total_volume"),
            "change_1h_pct": row.get("price_change_percentage_1h_in_currency"),
            "change_24h_pct": row.get("price_change_percentage_24h_in_currency"),
            "change_7d_pct": row.get("price_change_percentage_7d_in_currency"),
            "last_updated": row.get("last_updated"),
        }
        for row in rows
    ]
    return {
        "source": "CoinGecko",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "vs_currency": currency,
        "markets": normalized,
    }


def defillama_protocol(slug: str) -> dict:
    protocol = _clean_identifier(slug)
    row = _json_request(f"https://api.llama.fi/protocol/{quote(protocol)}")
    chain_tvls = row.get("currentChainTvls") or {}
    return {
        "source": "DefiLlama",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "slug": row.get("slug", protocol),
        "name": row.get("name"),
        "category": row.get("category"),
        "chains": row.get("chains", []),
        "tvl": row.get("tvl"),
        "change_1d": row.get("change_1d"),
        "change_7d": row.get("change_7d"),
        "mcap": row.get("mcap"),
        "current_chain_tvls": chain_tvls,
        "url": row.get("url"),
    }


def defillama_chains(limit: int = 20) -> dict:
    rows = _json_request("https://api.llama.fi/v2/chains")
    top = sorted(rows, key=lambda row: float(row.get("tvl") or 0), reverse=True)[: max(1, min(limit, 100))]
    return {
        "source": "DefiLlama",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "chains": [
            {
                "name": row.get("name"),
                "token_symbol": row.get("tokenSymbol"),
                "tvl": row.get("tvl"),
                "change_1d": row.get("change_1d"),
                "change_7d": row.get("change_7d"),
            }
            for row in top
        ],
    }
