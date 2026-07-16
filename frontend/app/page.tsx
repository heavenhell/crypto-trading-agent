"use client";

import {
  Activity,
  Bot,
  Check,
  ChevronDown,
  CircleDollarSign,
  Clock3,
  LayoutDashboard,
  ListChecks,
  Loader2,
  LockKeyhole,
  Maximize2,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Minimize2,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  WalletCards,
  X,
  Zap,
} from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Candle, MarketChart } from "@/components/market-chart";
import { api } from "@/lib/api";

type Health = {
  status: string;
  mode: string;
  guardrails: {
    max_order_usdt: number;
    max_leverage: number;
    allowed_symbols: string[];
    confirmation_required: boolean;
  };
};

type Market = { symbol: string; interval: string; source: string; candles: Candle[] };
type Account = {
  futures: { USDT_total: number; USDT_free: number };
  positions: Array<{ unrealized_pnl: number }>;
};
type Order = {
  id: number;
  ts: string;
  user_query: string;
  order_intent: Record<string, unknown>;
  guardrail_pass: number;
  human_decision?: string;
  execution_result?: Record<string, unknown>;
};
type ChatResponse = {
  status: "completed" | "pending_confirmation";
  message: string;
  order: Record<string, unknown> | null;
};
type ChatMessage = { role: "user" | "assistant"; content: string };

const nav = [
  { icon: LayoutDashboard, label: "交易总览", target: "overview" },
  { icon: WalletCards, label: "持仓与资产", target: "portfolio" },
  { icon: Bot, label: "交易 Agent", target: "agent" },
  { icon: ListChecks, label: "订单与审计", target: "orders" },
];

const pairMeta: Record<string, { name: string; tint: string }> = {
  BTC: { name: "Bitcoin", tint: "#f6a821" },
  ETH: { name: "Ethereum", tint: "#7c8cff" },
  BNB: { name: "BNB", tint: "#f4ba2a" },
};

function getSessionId() {
  if (typeof window === "undefined") return "server-session";
  const existing = localStorage.getItem("atlas-session-id");
  if (existing) return existing;
  const created = crypto.randomUUID();
  localStorage.setItem("atlas-session-id", created);
  return created;
}

function formatPrice(value: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: value > 1000 ? 2 : 3,
  }).format(value);
}

function formatTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export default function Dashboard() {
  const [symbol, setSymbol] = useState("BTC");
  const [interval, setInterval] = useState("1h");
  const [pairOpen, setPairOpen] = useState(false);
  const [agentExpanded, setAgentExpanded] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [activeSection, setActiveSection] = useState("overview");
  const [market, setMarket] = useState<Market | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [apiOnline, setApiOnline] = useState(false);
  const [loadingMarket, setLoadingMarket] = useState(true);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: "assistant",
      content: "晚上好。我可以查询行情、分析指标，也可以为你生成一笔经过硬风控的待确认订单。",
    },
  ]);
  const [pendingOrder, setPendingOrder] = useState<Record<string, unknown> | null>(null);

  const loadMarket = useCallback(async () => {
    setLoadingMarket(true);
    try {
      const result = await api<Market>(`/api/market/${symbol}/candles?interval=${interval}&limit=120`);
      setMarket(result);
      setApiOnline(true);
    } catch {
      setApiOnline(false);
    } finally {
      setLoadingMarket(false);
    }
  }, [interval, symbol]);

  const loadOverview = useCallback(async () => {
    try {
      const [healthResult, orderResult, accountResult] = await Promise.all([
        api<Health>("/api/health"),
        api<{ orders: Order[] }>("/api/orders?limit=20"),
        api<Account>("/api/account").catch(() => null),
      ]);
      setHealth(healthResult);
      setOrders(orderResult.orders);
      setAccount(accountResult);
      setApiOnline(true);
    } catch {
      setApiOnline(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    void loadMarket();
  }, [loadMarket]);

  const ticker = useMemo(() => {
    if (!market?.candles.length) return { last: 0, change: 0, high: 0, low: 0, volume: 0 };
    const values = market.candles;
    const first = values[0].open;
    const last = values.at(-1)?.close ?? first;
    return {
      last,
      change: ((last - first) / first) * 100,
      high: Math.max(...values.map((item) => item.high)),
      low: Math.min(...values.map((item) => item.low)),
      volume: values.reduce((sum, item) => sum + item.volume, 0),
    };
  }, [market]);

  const accountMetrics = useMemo(() => {
    const equity = account?.futures.USDT_total ?? 0;
    const free = account?.futures.USDT_free ?? 0;
    const pnl = account?.positions.reduce((sum, position) => sum + position.unrealized_pnl, 0) ?? 0;
    const freeRatio = equity > 0 ? (free / equity) * 100 : 0;
    const passed = orders.filter((order) => Boolean(order.guardrail_pass)).length;
    const blocked = orders.length - passed;
    return { equity, free, pnl, freeRatio, passed, blocked };
  }, [account, orders]);

  function navigateTo(target: string) {
    setActiveSection(target);
    document.getElementById(target)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function submitChat(event: FormEvent) {
    event.preventDefault();
    const message = chatInput.trim();
    if (!message || chatBusy || pendingOrder) return;
    setChatInput("");
    setMessages((current) => [...current, { role: "user", content: message }]);
    setChatBusy(true);
    try {
      const result = await api<ChatResponse>("/api/chat", {
        method: "POST",
        body: JSON.stringify({ session_id: getSessionId(), message }),
      });
      setMessages((current) => [...current, { role: "assistant", content: result.message }]);
      if (result.order) setPendingOrder(result.order);
    } catch (error) {
      setMessages((current) => [
        ...current,
        { role: "assistant", content: error instanceof Error ? error.message : "Agent 暂时不可用。" },
      ]);
    } finally {
      setChatBusy(false);
    }
  }

  async function decide(decision: "approve" | "reject") {
    setChatBusy(true);
    try {
      const result = await api<ChatResponse>(`/api/chat/${getSessionId()}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      setPendingOrder(result.order);
      setMessages((current) => [
        ...current,
        { role: "user", content: decision === "approve" ? "批准该订单" : "拒绝该订单" },
        { role: "assistant", content: result.message },
      ]);
      await loadOverview();
    } catch (error) {
      setMessages((current) => [
        ...current,
        { role: "assistant", content: error instanceof Error ? error.message : "确认失败。" },
      ]);
    } finally {
      setChatBusy(false);
    }
  }

  return (
    <div className={`shell ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={19} /></div>
          <div><strong>ATLAS</strong><span>TRADE AGENT</span></div>
        </div>
        <nav>
          <p className="nav-caption">WORKSPACE</p>
          {nav.map((item) => (
            <button
              className={`nav-item ${activeSection === item.target ? "active" : ""}`}
              key={item.label}
              onClick={() => navigateTo(item.target)}
              title={item.label}
            >
              <item.icon size={18} />
              <span>{item.label}</span>
              {activeSection === item.target && <i />}
            </button>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="safety-card">
          <div className="safety-title"><LockKeyhole size={15} /> 安全执行链</div>
          <p>所有写操作均经过硬风控，并要求人工批准。</p>
          <div className="safety-row"><span>模式</span><b>{health?.mode?.toUpperCase() ?? "TESTNET"}</b></div>
          <div className="safety-row"><span>单笔上限</span><b>{health?.guardrails.max_order_usdt ?? 100} USDT</b></div>
          <div className="safety-row"><span>杠杆上限</span><b>{health?.guardrails.max_leverage ?? 20}×</b></div>
        </div>
        <button className="collapse" onClick={() => setSidebarCollapsed((value) => !value)} title={sidebarCollapsed ? "展开导航" : "收起导航"}>
          {sidebarCollapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          <span>{sidebarCollapsed ? "展开导航" : "收起导航"}</span>
        </button>
      </aside>

      <main>
        <header className="topbar">
          <div>
            <h1>交易总览</h1>
            <p>市场、Agent 与风险状态集中监控</p>
          </div>
          <div className="top-actions">
            <div className={`status-pill ${apiOnline ? "online" : "offline"}`}>
              <span /> {apiOnline ? "Agent 在线" : "API 未连接"}
            </div>
            <div className="mode-pill"><ShieldCheck size={15} /> {health?.mode?.toUpperCase() ?? "TESTNET"}</div>
            <button className="icon-button" onClick={() => { void loadOverview(); void loadMarket(); }} aria-label="刷新">
              <RefreshCw size={17} />
            </button>
            <div className="avatar">CH</div>
          </div>
        </header>

        <div className="content" id="overview">
          {!apiOnline && (
            <div className="connection-banner">
              <Zap size={17} />
              <span>前端预览模式：启动 <code>python -m api.app</code> 后将连接实时行情与 Agent。</span>
            </div>
          )}

          <section className="metrics-grid" id="portfolio">
            <article className="metric-card hero-metric">
              <div className="metric-head"><span>合约账户权益</span><CircleDollarSign size={18} /></div>
              <strong>{account ? formatPrice(accountMetrics.equity) : "—"}</strong>
              <p><em>{health?.mode?.toUpperCase() ?? "TESTNET"}</em> Binance 账户</p>
              <div className="mini-bars"><i /><i /><i /><i /><i /><i /><i /><i /></div>
            </article>
            <article className="metric-card">
              <div className="metric-head"><span>可用保证金</span><WalletCards size={18} /></div>
              <strong>{account ? formatPrice(accountMetrics.free) : "—"}</strong>
              <p>占账户权益 <b>{accountMetrics.freeRatio.toFixed(1)}%</b></p>
              <div className="progress"><i style={{ width: `${Math.min(accountMetrics.freeRatio, 100)}%` }} /></div>
            </article>
            <article className="metric-card">
              <div className="metric-head"><span>未实现盈亏</span><Activity size={18} /></div>
              <strong className={accountMetrics.pnl >= 0 ? "positive" : "negative"}>{account ? `${accountMetrics.pnl >= 0 ? "+" : ""}${formatPrice(accountMetrics.pnl)}` : "—"}</strong>
              <p>{account?.positions.length ?? 0} 个测试网持仓</p>
              <span className={`metric-tag ${accountMetrics.pnl >= 0 ? "positive" : "negative"}`}>实时账户数据</span>
            </article>
            <article className="metric-card">
              <div className="metric-head"><span>最近 Agent 请求</span><Bot size={18} /></div>
              <strong>{orders.length}</strong>
              <p><b>{accountMetrics.passed}</b> 次通过 · <b>{accountMetrics.blocked}</b> 次拦截</p>
              <span className="metric-tag">完整审计记录</span>
            </article>
          </section>

          <section className="workspace-grid" id="trade-console">
            <article className="panel market-panel">
              <div className="panel-header market-header">
                <div className="pair-select" onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) setPairOpen(false);
                }}>
                  <button className="pair-trigger" onClick={() => setPairOpen((value) => !value)} aria-expanded={pairOpen} aria-haspopup="listbox">
                    <span className="coin" style={{ background: pairMeta[symbol].tint }}>{symbol.slice(0, 1)}</span>
                    <span><strong>{symbol}/USDT</strong><small>{pairMeta[symbol].name}</small></span>
                    <ChevronDown className={pairOpen ? "rotated" : ""} size={16} />
                  </button>
                  {pairOpen && <div className="pair-menu" role="listbox">
                    {Object.keys(pairMeta).map((pair) => (
                      <button className={symbol === pair ? "selected" : ""} key={pair} onClick={() => { setSymbol(pair); setPairOpen(false); }} role="option" aria-selected={symbol === pair}>
                        <span className="coin mini" style={{ background: pairMeta[pair].tint }}>{pair.slice(0, 1)}</span>
                        <span>{pair}/USDT<small>{pairMeta[pair].name}</small></span>
                        {symbol === pair && <Check size={13} />}
                      </button>
                    ))}
                  </div>}
                </div>
                <div className="price-block">
                  <strong>{ticker.last ? formatPrice(ticker.last) : "—"}</strong>
                  <span className={ticker.change >= 0 ? "positive" : "negative"}>{ticker.change >= 0 ? "+" : ""}{ticker.change.toFixed(2)}%</span>
                </div>
                <div className="market-stat"><span>周期高点</span><b>{ticker.high ? formatPrice(ticker.high) : "—"}</b></div>
                <div className="market-stat"><span>周期低点</span><b>{ticker.low ? formatPrice(ticker.low) : "—"}</b></div>
                <div className="market-stat"><span>成交量</span><b>{ticker.volume ? `${(ticker.volume / 1000).toFixed(1)}K` : "—"}</b></div>
              </div>
              <div className="chart-toolbar">
                <div className="timeframes">
                  {["15m", "1h", "4h", "1d"].map((value) => (
                    <button className={interval === value ? "active" : ""} key={value} onClick={() => setInterval(value)}>{value}</button>
                  ))}
                </div>
                <span className="data-source"><i /> {market?.source === "binance" ? "Binance 实时数据" : "演示数据"}</span>
              </div>
              <div className="chart-wrap">
                {loadingMarket ? <div className="chart-loader"><Loader2 className="spin" /> 加载行情</div> : market && <MarketChart candles={market.candles} />}
              </div>
            </article>

            <article className={`panel agent-panel ${agentExpanded ? "expanded" : ""}`} id="agent">
              <div className="panel-header agent-title">
                <div><span className="agent-icon"><Bot size={18} /></span><div><strong>交易 Agent</strong><small>LangGraph · 风控隔离</small></div></div>
                <div className="agent-actions">
                  <span className="live-dot"><i /> LIVE</span>
                  <button className="expand-agent" onClick={() => setAgentExpanded((value) => !value)} aria-label={agentExpanded ? "缩小 Agent 界面" : "放大 Agent 界面"} title={agentExpanded ? "还原" : "放大"}>
                    {agentExpanded ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
                  </button>
                </div>
              </div>
              <div className="chat-scroll">
                {messages.map((message, index) => (
                  <div className={`message ${message.role}`} key={`${message.role}-${index}`}>
                    {message.role === "assistant" && <span className="message-avatar"><Sparkles size={13} /></span>}
                    <div><p>{message.content}</p><time>{message.role === "assistant" ? "ATLAS" : "你"}</time></div>
                  </div>
                ))}
                {chatBusy && <div className="message assistant"><span className="message-avatar"><Loader2 className="spin" size={13} /></span><div><p>正在分析并调用工具…</p></div></div>}
              </div>
              <div className="quick-prompts">
                {["分析 BTC 1h 趋势", "查询我的持仓", "恐慌贪婪指数"].map((text) => (
                  <button key={text} onClick={() => setChatInput(text)}>{text}</button>
                ))}
              </div>
              <form className="chat-form" onSubmit={submitChat}>
                <textarea value={chatInput} onChange={(event) => setChatInput(event.target.value)} placeholder="输入行情问题或交易意图…" rows={2} />
                <button disabled={!chatInput.trim() || chatBusy || Boolean(pendingOrder)}><Send size={16} /></button>
              </form>
              <p className="chat-hint"><LockKeyhole size={12} /> Agent 无法绕过风控或直接执行订单</p>
            </article>
          </section>

          <section className="panel orders-panel" id="orders">
            <div className="panel-header orders-title">
              <div><strong>最近操作</strong><span>Agent 提议、风控与人工决策的完整审计链</span></div>
              <button>查看全部 <ChevronDown size={14} /></button>
            </div>
            <div className="table-scroll">
              <table>
                <thead><tr><th>时间</th><th>用户意图</th><th>市场</th><th>操作</th><th>标的</th><th>风控</th><th>人工决策</th></tr></thead>
                <tbody>
                  {orders.length ? orders.slice(0, 6).map((order) => (
                    <tr key={order.id}>
                      <td>{formatTime(order.ts)}</td>
                      <td className="query-cell">{order.user_query}</td>
                      <td><span className="market-chip">{String(order.order_intent?.market ?? "—")}</span></td>
                      <td>{String(order.order_intent?.action ?? "—")}</td>
                      <td><b>{String(order.order_intent?.symbol ?? "—")}</b></td>
                      <td><span className={order.guardrail_pass ? "audit-ok" : "audit-stop"}>{order.guardrail_pass ? <Check size={13} /> : <X size={13} />}{order.guardrail_pass ? "通过" : "拦截"}</span></td>
                      <td>{order.human_decision ? <span className="decision">{order.human_decision}</span> : <span className="muted">等待中</span>}</td>
                    </tr>
                  )) : (
                    <tr><td colSpan={7} className="empty-state"><Clock3 size={16} /> 暂无审计记录，完成一次 Agent 交易流程后会显示在这里。</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </main>

      {pendingOrder && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="订单人工确认">
          <div className="confirm-modal">
            <div className="confirm-glow" />
            <div className="modal-icon"><ShieldCheck size={23} /></div>
            <p className="eyebrow">HUMAN APPROVAL REQUIRED</p>
            <h2>确认执行这笔订单？</h2>
            <p className="modal-copy">订单已通过硬风控。批准后将发送至 <b>{health?.mode?.toUpperCase() ?? "TESTNET"}</b>。</p>
            <div className="order-preview">
              {Object.entries(pendingOrder).map(([key, value]) => (
                <div key={key}><span>{key.replaceAll("_", " ")}</span><b>{String(value)}</b></div>
              ))}
            </div>
            <div className="guardrail-proof"><ShieldCheck size={16} /><div><b>硬风控检查通过</b><span>白名单、单笔额度与杠杆限制均已验证</span></div></div>
            <div className="modal-actions">
              <button className="reject" onClick={() => void decide("reject")} disabled={chatBusy}><X size={16} /> 拒绝</button>
              <button className="approve" onClick={() => void decide("approve")} disabled={chatBusy}>{chatBusy ? <Loader2 className="spin" size={16} /> : <Check size={16} />} 批准执行</button>
            </div>
            <p className="modal-warning">批准属于高风险操作，请再次核对交易方向、数量与杠杆。</p>
          </div>
        </div>
      )}
    </div>
  );
}
