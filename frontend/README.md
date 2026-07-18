# Atlas Trade Console

面向本项目的 Next.js 交易控制台。它通过同源 `/api` 代理连接 FastAPI，浏览器端不会接触 Binance 或模型密钥。

## 本地启动

先在项目根目录启动安全 API：

```powershell
pip install -r requirements.txt
python -m api.app
```

再启动前端：

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:3000>。默认 API 地址为 `http://127.0.0.1:8000`；如需修改，复制 `.env.example` 为 `.env.local` 并设置 `API_PROXY_TARGET`。

## 安全边界

- 交易提议仍由原 LangGraph 流程和硬风控检查。
- 所有写操作仍需在确认弹窗中人工批准。
- 默认使用 Binance Testnet，不在前端保存密钥。
- 每个浏览器使用独立会话 ID，避免不同用户共享 Agent 上下文。

## 验证

```powershell
npm run build
```
