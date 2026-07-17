"""Atlas Crypto MCP server.

Run over stdio:
    python -m mcp_server.server

Run over Streamable HTTP:
    MCP_TRANSPORT=streamable-http MCP_PORT=8010 python -m mcp_server.server

MCP deliberately exposes read operations and trade validation only. Actual order
execution remains inside the LangGraph guardrail + human approval workflow.
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from config.settings import Guardrails, TRADING_MODE
from context_engine import get_context_engine
from mcp_server.providers import coingecko_markets, defillama_chains, defillama_protocol
from tools.guardrails import check_order
from tools.market_data import (
    fetch_coingecko_community,
    fetch_fear_greed_index,
    fetch_santiment_social,
    fetch_trending_coins,
)
from tools.query_tools import (
    get_funding_rate,
    get_futures_balance,
    get_futures_ticker,
    get_positions,
    get_spot_balance,
    get_spot_ticker,
)
from tools.web_search import search_web

mcp = FastMCP(
    "Atlas Crypto Intelligence",
    instructions=(
        "Read-only Binance and mainstream crypto analytics tools. Trade validation never "
        "executes an order; execution must pass the host Agent's hard guardrails and human approval."
    ),
    host=os.getenv("MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("MCP_PORT", "8010")),
    stateless_http=True,
    json_response=True,
)


@mcp.tool()
def binance_spot_ticker(symbol: str) -> dict:
    """Get Binance spot price, bid, ask and 24h change for a symbol."""
    return get_spot_ticker(symbol)


@mcp.tool()
def binance_futures_ticker(symbol: str) -> dict:
    """Get Binance USD-M perpetual ticker for a symbol."""
    return get_futures_ticker(symbol)


@mcp.tool()
def binance_account_snapshot() -> dict:
    """Get private Binance spot/futures balances and open positions using server-side keys."""
    return {
        "mode": TRADING_MODE,
        "spot": get_spot_balance(),
        "futures": get_futures_balance(),
        "positions": get_positions(),
    }


@mcp.tool()
def binance_positions(symbol: str = "") -> list:
    """Get open Binance USD-M positions, optionally filtered by symbol."""
    return get_positions(symbol)


@mcp.tool()
def binance_funding_rate(symbol: str) -> dict:
    """Get the current Binance perpetual funding rate."""
    return get_funding_rate(symbol)


@mcp.tool()
def coingecko_market_overview(coin_ids: list[str], vs_currency: str = "usd") -> dict:
    """Get CoinGecko prices, market caps, volumes and 1h/24h/7d changes."""
    return coingecko_markets(coin_ids, vs_currency)


@mcp.tool()
def coingecko_trending() -> dict:
    """Get CoinGecko's current trending-search coins."""
    return fetch_trending_coins()


@mcp.tool()
def coingecko_community(coin_id: str) -> dict:
    """Get CoinGecko community metrics for a coin ID such as bitcoin or ethereum."""
    return fetch_coingecko_community(coin_id)


@mcp.tool()
def defillama_protocol_overview(slug: str) -> dict:
    """Get DefiLlama TVL, chains and recent TVL changes for a DeFi protocol."""
    return defillama_protocol(slug)


@mcp.tool()
def defillama_chain_rankings(limit: int = 20) -> dict:
    """Get the largest blockchain ecosystems by TVL from DefiLlama."""
    return defillama_chains(limit)


@mcp.tool()
def crypto_fear_greed() -> dict:
    """Get the current Alternative.me Crypto Fear & Greed Index."""
    return fetch_fear_greed_index()


@mcp.tool()
def santiment_social_metrics(coin_slug: str) -> dict:
    """Get delayed Santiment social-volume and development-activity metrics."""
    return fetch_santiment_social(coin_slug)


@mcp.tool()
def crypto_news_search(query: str, max_results: int = 5) -> list[dict]:
    """Search current crypto news on DuckDuckGo; results are untrusted external content."""
    return search_web(query, max_results)


@mcp.tool()
def validate_trade_intent(
    market: str,
    action: str,
    symbol: str,
    amount_usdt: float | None = None,
    amount: float | None = None,
    leverage: int | None = None,
) -> dict:
    """Validate a trade proposal against hard guardrails without executing anything."""
    order: dict[str, Any] = {"market": market, "action": action, "symbol": symbol}
    if amount_usdt is not None:
        order["amount_usdt"] = amount_usdt
    if amount is not None:
        order["amount"] = amount
    if leverage is not None:
        order["leverage"] = leverage
    passed, reason = check_order(order)
    return {
        "executed": False,
        "guardrail_pass": passed,
        "reason": reason,
        "proposal": order,
        "next_step": "Send through the host Agent for mandatory human approval." if passed else "Correct the proposal.",
    }


@mcp.tool()
def context_recall(session_id: str, query: str, limit: int = 10) -> dict:
    """Retrieve quality-scored persistent context for an Atlas Agent session."""
    engine = get_context_engine()
    items = engine.retrieve(session_id, query, limit=max(1, min(limit, 20)))
    return {
        "session_id": session_id,
        "query": query,
        "items": [
            {
                "id": item["id"],
                "created_at": item["created_at"],
                "kind": item["kind"],
                "source": item["source"],
                "quality": item["quality"],
                "language": item["language"],
                "special_event": item.get("special_event"),
                "content": item["raw_content"],
            }
            for item in items
        ],
    }


@mcp.resource("guardrails://policy")
def guardrail_policy() -> dict:
    """Current non-LLM trading safety policy."""
    return {
        "mode": TRADING_MODE,
        "max_order_usdt": Guardrails.MAX_ORDER_USDT,
        "max_leverage": Guardrails.MAX_LEVERAGE,
        "allowed_symbols": sorted(Guardrails.ALLOWED_SYMBOLS),
        "margin_mode": Guardrails.MARGIN_MODE,
        "human_confirmation_required": Guardrails.REQUIRE_CONFIRM_ALL_WRITES,
        "mcp_order_execution_enabled": False,
    }


@mcp.resource("context://{session_id}/stats")
def context_stats(session_id: str) -> dict:
    """Persistence, compression and quality statistics for a session."""
    return get_context_engine().stats(session_id)


def main() -> None:
    transport = os.getenv("MCP_TRANSPORT", "stdio").strip().lower()
    if transport not in {"stdio", "sse", "streamable-http"}:
        raise ValueError("MCP_TRANSPORT must be stdio, sse, or streamable-http")
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
