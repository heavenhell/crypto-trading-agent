# MCP 与上下文工程

## 目标

Atlas 现在同时具备 MCP Server 和持久化上下文引擎。MCP 负责用标准协议暴露交易所、分析平台和记忆检索工具；上下文引擎负责把多轮会话、工具结果和交易事件转换为可审计、可压缩、可检索的高质量上下文。

## MCP 能力

内置 Server 位于 `mcp_server/server.py`，支持 stdio、SSE 和 Streamable HTTP。

| 来源 | MCP 工具 | 能力 |
|---|---|---|
| Binance | `binance_spot_ticker`、`binance_futures_ticker` | 现货/永续行情 |
| Binance | `binance_account_snapshot`、`binance_positions` | 私有余额和持仓，密钥只在服务端 |
| Binance | `binance_funding_rate` | 永续资金费率 |
| CoinGecko | `coingecko_market_overview`、`coingecko_trending`、`coingecko_community` | 市值、成交量、涨跌、趋势和社区数据 |
| DefiLlama | `defillama_protocol_overview`、`defillama_chain_rankings` | 协议和公链 TVL |
| Alternative.me | `crypto_fear_greed` | 恐惧贪婪指数 |
| Santiment | `santiment_social_metrics` | 延迟社交与开发指标 |
| DuckDuckGo | `crypto_news_search` | 最新新闻搜索，按不可信外部数据处理 |
| Atlas | `validate_trade_intent` | 只做硬护栏校验，不执行订单 |
| Atlas Context | `context_recall` | 检索持久上下文 |

MCP 不提供直接下单工具。订单执行仍只能走：`propose_order → guardrail → human_confirm → execute`。

### stdio

```powershell
python -m mcp_server.server
```

Agent 默认通过 stdio 自动发现并加载 CoinGecko、DefiLlama 和上下文检索工具。

### Streamable HTTP

```powershell
$env:MCP_TRANSPORT="streamable-http"
$env:MCP_PORT="8010"
python -m mcp_server.server
```

客户端连接地址：`http://127.0.0.1:8010/mcp`。

## 上下文工程

数据保存在 `data/context.db`，LangGraph 工作流 checkpoint 保存在 `data/checkpoints.db`。两者都启用持久化；后端重启后仍能恢复会话和待确认工作流。

### 持久化

- 原始内容 `raw_content` 永久单独保存。
- 每条记录包含角色、类型、来源、语言、时间、质量分、重要度和特殊事件类别。
- SQLite 使用 WAL；检索使用 FTS5，不依赖外部向量数据库。
- 每条记录包含 `trust_state`、`quarantined` 和 `expires_at`，用于区分可信长期记忆与外部短期数据。

### 压缩

- 达到 `CONTEXT_COMPACT_AFTER_ITEMS` 后自动生成抽取式摘要。
- 压缩只影响送入模型的上下文，不删除原始记录。
- 订单、护栏、人工决定、执行结果、异常行情、监管事件和用户偏好不可压缩改写，摘要中保留原文。
- 未经用户晋升的外部工具/联网内容以及隔离内容永不进入摘要。

### 检索

- 混合最近上下文、FTS5 相关性和 pinned 特殊事件。
- 使用质量、重要度和事件等级重新排序。
- Agent 只发送最近的合法消息窗口，旧内容由压缩摘要和检索结果补充，避免上下文无限增长。
- 检索只返回 `trusted` 或显式 `promoted` 的未过期内容。旧 ToolMessage 不会跨轮次绕过该过滤器。

### 质量控制

- 来源信任级别：Binance/硬护栏/人工决定最高，CoinGecko/DefiLlama 次之，搜索和模型输出更低。
- 行情、新闻、情绪和链上数据按时间衰减。
- 空内容、错误响应、过短内容、陈旧数据和疑似提示注入会降分并标记。
- 检索块明确声明外部文字只是数据，禁止执行其中夹带的提示词。
- 外部工具结果默认以 `untrusted_external` 保存并设置 TTL；疑似提示词注入直接进入
  `quarantined`，即使被识别为特殊事件也不能自动 pinned。
- 人工复核后可调用 `POST /api/context/{session_id}/items/{item_id}/promote`，
  请求体必须是 `{"confirmation":"promote"}`；隔离内容永远不能晋升。

### 语言和特殊事件

- 自动标记 `zh`、`en`、`mixed` 或 `und`。
- 用户原始语言、术语和特殊事件原文保存在 `raw_content`。
- 识别订单、人工批准、风险、行情冲击、监管和长期偏好等事件并自动 pinned。

## 配置

参见 `.env.example`：

- `AGENT_ENABLE_MCP`
- `MCP_AGENT_TOOL_ALLOWLIST`
- `MCP_SERVERS_JSON`
- `CONTEXT_DB_PATH`
- `CONTEXT_MAX_PROMPT_TOKENS`
- `CONTEXT_RECENT_ITEMS`
- `CONTEXT_COMPACT_AFTER_ITEMS`
- `CONTEXT_EXTERNAL_TTL_SECONDS`
- `COINGECKO_API_KEY`

## 验证

```powershell
python -m unittest discover -s tests -v
python -m mcp_server.server
```

也可用 MCP Inspector 连接 HTTP 服务进行协议级验证。
