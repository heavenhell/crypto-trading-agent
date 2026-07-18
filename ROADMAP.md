# Roadmap

## 待实现（优先级排序）

### 1. 账户级风控 🔴 mainnet 前置条件

- [x] USDⓈ-M 日亏损熔断：当日累计已实现亏损达到阈值后，禁止所有增加风险的订单
  - 数据必须来自 Binance realized PnL / income history，或新增结构化已实现盈亏流水
  - 现有 `order_log.execution_result` 只是普通订单回执，不能可靠计算已实现盈亏
  - testnet 覆盖跨日边界、接口不可用时 fail-closed、平仓仍允许等场景
- [ ] 紧急停止机制：停止开仓，并保留人工可控的撤单/平仓通道
- [ ] 止损增强：开仓后补设/修改止损（`futures_modify_stop`）

### 2. 审计与运维 🟡 中等

- [ ] 交易日志回查：CLI 命令查最近订单
- [ ] 审计记录补充结构化成交与已实现盈亏字段
- [x] mainnet 独立密钥、启动确认和醒目的运行模式提示
- [x] mainnet 确认短语按 UTC 日期每日失效，并在每次写操作前复核
- [x] 批准后、执行前持久化 `executing` 审计状态
- [x] 本地 API Bearer Token 支持，非本机监听强制配置
- [x] API 从全局串行锁改为按会话隔离锁

### 3. 分析数据 🟡 信息展示

- [x] 技术分析：MA/RSI/MACD/布林带（OHLCV 自算）— `tools/technical_analysis.py`
- [x] Fear & Greed Index 市场情绪（`fetch_fear_greed_index`）
- [x] CoinGecko 趋势币种（`fetch_trending_coins`）
- [x] CoinGecko 社区数据（`fetch_coingecko_community`）
- [x] Santiment 社交情绪（`fetch_santiment_social`，免费 tier 有约 30 天延迟）
- [ ] 链上数据（Glassnode / Dune）

分析数据只用于事实展示、来源说明和风险提示。不得让 Agent 基于新闻、情绪或技术指标
主动荐单；只有用户明确给出交易指令时，才允许进入 `propose_order` 安全链路。

### 4. Web + 飞书界面

- [x] Web 端：Gradio 聊天界面（`web/gradio_app.py`）— 支持 interrupt 确认按钮
- [x] Web 控制台：资产、持仓、订单与审计视图
- [x] 飞书：已验证入站 token、出站签名、安全本地监听、会话隔离；只读查询

---

## 已完成

- [x] v0.1：现货+合约交易、护栏+人工确认、止盈自动算价、杠杆显示修复
- [x] MCP 只读分析接入与持久化上下文工程
- [x] 合约保证金口径、fail-closed、持仓模式和多 tool-call 安全修复
- [x] 止盈杠杆字段与交易对 tick size 精度修复
- [x] 外部上下文 TTL、隔离、显式晋升和旧数据安全迁移
- [x] 止盈方向歧义在护栏阶段拒绝
- [x] 日亏损读取短缓存（过期/错误仍 fail-closed）
- [x] 自动重试检测改为结构化用户轮次状态
- [x] 联网搜索依赖从弃用的 `duckduckgo_search` 迁移到 `ddgs`
