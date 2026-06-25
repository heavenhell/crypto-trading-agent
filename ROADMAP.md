# Roadmap

## 待实现（优先级排序）

### 1. 新闻源接入 🟢 简单
- [x] ~~CryptoCompare 新闻~~ → CoinDesk Data 机构级，无免费 key
- [x] ~~LunarCrush v2~~ → api2.lunarcrush.com 域名已下线
- [x] CoinGecko 趋势币种 (`fetch_trending_coins`)
- [x] CoinGecko 社区数据 (`fetch_coingecko_community`) — Telegram/Facebook/Reddit（部分币种有数据）
- [x] Fear & Greed Index 市场情绪 (`fetch_fear_greed_index`)
- [x] Santiment 社交情绪 (`fetch_santiment_social`) — GraphQL 免费 tier，有 30 天延迟

### 2. 分析 Skill 🟡 中等
- [x] 技术分析：MA/RSI/MACD/布林带（OHLCV 自算） — `tools/technical_analysis.py`
- [x] Fear & Greed Index 已接入（v0.1）
- [ ] 链上数据（Glassnode / Dune）

### 3. Web + 飞书界面 🔴 较大
- [x] Web 端：Gradio 聊天界面 (`web/gradio_app.py`) — 支持 interrupt 确认按钮
- [x] 飞书：自定义机器人 webhook (`web/feishu_bot.py`) — Flask HTTP 服务，只读查询

### 4. 风控增强
- [ ] 止损增强：开仓后补设/修改止损（futures_modify_stop）
- [ ] 日亏损上限：当日累计亏损超阈值禁止交易
- [ ] 交易日志回查：CLI 命令查最近订单

---

## 已完成
- [x] v0.1：现货+合约交易、护栏+人工确认、止盈自动算价、杠杆显示修复
