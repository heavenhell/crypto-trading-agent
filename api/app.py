"""FastAPI boundary for the local trading console.

The browser never receives exchange or LLM credentials. All write operations
continue through the LangGraph guardrail and interrupt/approval path.
"""

from __future__ import annotations

import json
import hmac
import ipaddress
import math
import os
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.schemas import ChatRequest, ContextPromotionRequest, DecisionRequest
from config.settings import (
    API_BIND_HOST,
    API_BIND_PORT,
    Guardrails,
    LOCAL_API_TOKEN,
    TRADING_MODE,
    require_trading_mode_confirmation,
)
from context_engine import get_context_engine
from tools.order_store import init_db, recent_orders

app = FastAPI(title="Crypto Agent API", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

_graph = None
_graph_init_lock = threading.RLock()
_session_locks_guard = threading.Lock()
_session_locks: dict[str, tuple[threading.RLock, int]] = {}


def _get_graph():
    global _graph
    with _graph_init_lock:
        if _graph is None:
            from agent.trade_agent import build_graph

            _graph = build_graph()
    return _graph


@contextmanager
def _session_guard(session_id: str):
    """Serialize one LangGraph thread without blocking unrelated sessions."""
    with _session_locks_guard:
        lock, users = _session_locks.get(session_id, (threading.RLock(), 0))
        _session_locks[session_id] = (lock, users + 1)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _session_locks_guard:
            current_lock, users = _session_locks.get(session_id, (lock, 1))
            if current_lock is lock and users <= 1:
                _session_locks.pop(session_id, None)
            elif current_lock is lock:
                _session_locks[session_id] = (lock, users - 1)


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@app.middleware("http")
async def protect_api(request: Request, call_next):
    """Require a bearer token when configured or when the caller is non-local."""
    if request.url.path.startswith("/api/"):
        caller_is_local = _is_loopback(request.client.host if request.client else None)
        token_required = bool(LOCAL_API_TOKEN) or not caller_is_local
        if token_required:
            if not LOCAL_API_TOKEN:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Remote API access is disabled until LOCAL_API_TOKEN is configured"},
                )
            authorization = request.headers.get("authorization", "")
            scheme, _, supplied = authorization.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied,
                LOCAL_API_TOKEN,
            ):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid local API token"},
                )
    return await call_next(request)


def _config(session_id: str) -> dict:
    return {"configurable": {"thread_id": f"web-{session_id}"}}


def _last_ai_text(messages: list) -> str:
    for message in reversed(messages):
        if getattr(message, "type", None) == "ai" and message.content:
            return str(message.content)
    return "操作已完成。"


def _serialize_agent_result(result: dict) -> dict:
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        value = interrupts[0].value
        return {
            "status": "pending_confirmation",
            "message": "订单已通过硬风控，等待人工确认。",
            "order": value.get("order", {}),
        }
    return {
        "status": "completed",
        "message": _last_ai_text(result.get("messages", [])),
        "order": None,
    }


def _binance_json(path: str, params: dict) -> list | dict:
    query = urlencode(params)
    request = Request(
        f"https://api.binance.com{path}?{query}",
        headers={"User-Agent": "CryptoAgentDashboard/1.0"},
    )
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def _demo_candles(symbol: str, limit: int) -> list[dict]:
    now = int(datetime.now(timezone.utc).timestamp())
    base = {"BTC": 68420.0, "ETH": 3540.0, "BNB": 612.0}.get(symbol, 100.0)
    candles = []
    price = base
    for index in range(limit):
        wave = math.sin(index / 7) * base * 0.004
        drift = (index - limit / 2) * base * 0.00008
        open_price = price
        close = base + wave + drift
        high = max(open_price, close) * 1.002
        low = min(open_price, close) * 0.998
        candles.append(
            {
                "time": now - (limit - index) * 3600,
                "open": round(open_price, 4),
                "high": round(high, 4),
                "low": round(low, 4),
                "close": round(close, 4),
                "volume": round(100 + 35 * abs(math.sin(index / 4)), 2),
            }
        )
        price = close
    return candles


def _account_snapshot(payload: dict) -> dict:
    """Add normalized portfolio totals without exposing exchange credentials."""
    spot = payload.get("spot") if isinstance(payload.get("spot"), dict) else {}
    futures = payload.get("futures") if isinstance(payload.get("futures"), dict) else {}
    positions = payload.get("positions") if isinstance(payload.get("positions"), list) else []
    stablecoins = {"USDT", "USDC", "FDUSD", "TUSD", "BUSD"}
    prices: dict[str, float] = {}

    non_stable_assets = [asset for asset in spot if asset not in stablecoins]
    if non_stable_assets:
        try:
            ticker_rows = _binance_json("/api/v3/ticker/price", {})
            if isinstance(ticker_rows, list):
                prices = {
                    str(row.get("symbol")): float(row.get("price") or 0)
                    for row in ticker_rows
                    if isinstance(row, dict)
                }
        except Exception as exc:
            payload["errors"].append({"scope": "valuation", "message": str(exc)})

    spot_assets = []
    spot_value = 0.0
    unpriced_assets = 0
    for asset, raw_total in spot.items():
        total = float(raw_total or 0)
        price = 1.0 if asset in stablecoins else prices.get(f"{asset}USDT")
        value = total * price if price is not None else None
        if value is None:
            unpriced_assets += 1
        else:
            spot_value += value
        spot_assets.append(
            {
                "asset": asset,
                "total": total,
                "price_usdt": price,
                "value_usdt": value,
            }
        )
    spot_assets.sort(key=lambda item: item["value_usdt"] or 0, reverse=True)

    futures_equity = float(futures.get("USDT_total") or 0)
    available_margin = float(futures.get("USDT_free") or 0)
    unrealized_pnl = sum(float(position.get("unrealized_pnl") or 0) for position in positions)
    payload["spot_assets"] = spot_assets
    payload["summary"] = {
        "total_equity_usdt": spot_value + futures_equity,
        "spot_value_usdt": spot_value,
        "futures_equity_usdt": futures_equity,
        "available_margin_usdt": available_margin,
        "unrealized_pnl_usdt": unrealized_pnl,
        "position_count": len(positions),
        "unpriced_asset_count": unpriced_assets,
    }
    return payload


@app.on_event("startup")
def startup() -> None:
    require_trading_mode_confirmation()
    if not _is_loopback(API_BIND_HOST) and not LOCAL_API_TOKEN:
        raise RuntimeError(
            "Refusing non-loopback API bind without LOCAL_API_TOKEN"
        )
    init_db()


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "mode": TRADING_MODE,
        "guardrails": {
            "max_order_usdt": Guardrails.MAX_ORDER_USDT,
            "max_leverage": Guardrails.MAX_LEVERAGE,
            "max_daily_loss_usdt": Guardrails.MAX_DAILY_LOSS_USDT,
            "allowed_symbols": sorted(Guardrails.ALLOWED_SYMBOLS),
            "confirmation_required": Guardrails.REQUIRE_CONFIRM_ALL_WRITES,
        },
        "capabilities": {
            "mcp": True,
            "persistent_context": True,
            "context_compression": True,
            "context_retrieval": "sqlite_fts5",
            "context_quality_control": True,
            "api_token_configured": bool(LOCAL_API_TOKEN),
        },
    }


@app.get("/api/context/{session_id}/stats")
def context_stats(session_id: str) -> dict:
    if not 8 <= len(session_id) <= 128:
        raise HTTPException(status_code=400, detail="Invalid session id")
    return get_context_engine().stats(session_id)


@app.post("/api/context/{session_id}/items/{item_id}/promote")
def promote_context_item(
    session_id: str,
    item_id: int,
    request: ContextPromotionRequest,
) -> dict:
    """Promote reviewed external context; the explicit body prevents accidental writes."""
    if not 8 <= len(session_id) <= 128:
        raise HTTPException(status_code=400, detail="Invalid session id")
    engine = get_context_engine()
    item = engine.store.get_item(session_id, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Context item not found")
    if item["quarantined"]:
        raise HTTPException(status_code=409, detail="Quarantined context cannot be promoted")
    if not engine.promote(session_id, item_id):
        raise HTTPException(status_code=409, detail="Context item could not be promoted")
    return {"status": "promoted", "item_id": item_id}


@app.get("/api/market/{symbol}/candles")
def market_candles(
    symbol: str,
    interval: str = Query(default="1h", pattern="^(1m|5m|15m|1h|4h|1d)$"),
    limit: int = Query(default=120, ge=30, le=500),
) -> dict:
    base = symbol.upper().replace("USDT", "").replace("/", "")
    if base not in Guardrails.ALLOWED_SYMBOLS:
        raise HTTPException(status_code=400, detail="Symbol is not in the guardrail allowlist")
    try:
        raw = _binance_json(
            "/api/v3/klines",
            {"symbol": f"{base}USDT", "interval": interval, "limit": limit},
        )
        candles = [
            {
                "time": int(item[0] / 1000),
                "open": float(item[1]),
                "high": float(item[2]),
                "low": float(item[3]),
                "close": float(item[4]),
                "volume": float(item[5]),
            }
            for item in raw
        ]
        return {"symbol": f"{base}/USDT", "interval": interval, "source": "binance", "candles": candles}
    except Exception:
        return {
            "symbol": f"{base}/USDT",
            "interval": interval,
            "source": "demo",
            "candles": _demo_candles(base, limit),
        }


@app.get("/api/account")
def account() -> dict:
    from tools.query_tools import get_futures_balance, get_positions, get_spot_balance

    payload: dict = {"spot": {}, "futures": {}, "positions": [], "errors": []}
    for key, callback in (
        ("spot", get_spot_balance),
        ("futures", get_futures_balance),
        ("positions", get_positions),
    ):
        try:
            payload[key] = callback()
        except Exception as exc:
            payload["errors"].append({"scope": key, "message": str(exc)})
    return _account_snapshot(payload)


@app.get("/api/orders")
def orders(limit: int = Query(default=50, ge=1, le=200)) -> dict:
    rows = recent_orders(limit)
    for row in rows:
        for key in ("order_intent", "execution_result"):
            if row.get(key):
                try:
                    row[key] = json.loads(row[key])
                except (TypeError, json.JSONDecodeError):
                    pass
    return {"orders": rows}


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict:
    from langchain_core.messages import HumanMessage

    graph = _get_graph()
    config = _config(request.session_id)
    with _session_guard(request.session_id):
        snapshot = graph.get_state(config)
        if snapshot and snapshot.next:
            raise HTTPException(status_code=409, detail="Resolve the pending order before sending a new message")
        result = graph.invoke(
            {
                "messages": [HumanMessage(content=request.message)],
                "last_user_query": request.message,
                "pending_order": None,
            },
            config,
        )
    return _serialize_agent_result(result)


@app.post("/api/chat/{session_id}/decision")
def decide(session_id: str, request: DecisionRequest) -> dict:
    from langgraph.types import Command

    graph = _get_graph()
    config = _config(session_id)
    with _session_guard(session_id):
        snapshot = graph.get_state(config)
        if not snapshot or not snapshot.next:
            raise HTTPException(status_code=409, detail="There is no pending order")
        result = graph.invoke(Command(resume=request.decision), config)
    return _serialize_agent_result(result)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host=API_BIND_HOST, port=API_BIND_PORT, reload=False)
