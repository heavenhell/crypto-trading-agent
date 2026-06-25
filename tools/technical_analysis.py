"""
技术分析工具 —— 从交易所拉 OHLCV 数据，纯 Python 计算指标。

四个指标：
  - MA 移动平均线 — 快慢均线交叉信号
  - RSI 相对强弱指数 — 超买超卖判断
  - MACD 指数平滑异同移动平均 — 趋势拐点捕捉
  - Bollinger 布林带 — 波动率通道

设计原则：
  - 每个函数返回**结构化信号**，不返回原始数组（不塞给 LLM 几百行数据）
  - 零外部依赖（不用 numpy/pandas/ta-lib），纯 Python 计算
  - 复用 exchange.get_spot() 拉 K 线
"""

import logging
import math
from exchange import get_spot

logger = logging.getLogger(__name__)

# 允许的 K 线周期
VALID_TIMEFRAMES = {"5m", "15m", "30m", "1h", "4h", "1d"}


# ==================== 内部辅助 ====================

def _norm_symbol(symbol: str) -> str:
    """'BTC' -> 'BTC/USDT'"""
    s = symbol.upper().strip()
    if "/" not in s:
        s = f"{s}/USDT"
    return s


def _fetch_ohlcv(symbol: str, timeframe: str, limit: int) -> list:
    """从现货交易所拉 OHLCV 数据。返回 [[t, o, h, l, c, v], ...]。"""
    if timeframe not in VALID_TIMEFRAMES:
        raise ValueError(f"不支持的周期 {timeframe}，可选：{VALID_TIMEFRAMES}")
    ex = get_spot()
    sym = _norm_symbol(symbol)
    raw = ex.fetch_ohlcv(sym, timeframe, limit=limit)
    if not raw or len(raw) < limit // 2:
        raise ValueError(f"{symbol} {timeframe} K 线数据不足（需要 {limit}，实际 {len(raw)}）")
    return raw


def _sma(values: list, period: int) -> float:
    """简单移动平均：最后 period 个值的算术平均。"""
    if len(values) < period:
        return 0.0
    return sum(values[-period:]) / period


def _ema(values: list, period: int) -> list:
    """指数移动平均（整条序列）。返回与输入等长的 EMA 序列。"""
    if len(values) < period:
        return [0.0] * len(values)
    result = [0.0] * len(values)
    # 用 SMA 做初始值
    result[period - 1] = sum(values[:period]) / period
    multiplier = 2.0 / (period + 1)
    for i in range(period, len(values)):
        result[i] = (values[i] - result[i - 1]) * multiplier + result[i - 1]
    # period 之前的值保持 0
    return result


def _stdev(values: list) -> float:
    """总体标准差。"""
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / n
    return math.sqrt(variance)


# ==================== 对外工具 ====================

def analyze_ma(symbol: str, timeframe: str = "1h",
               fast: int = 7, slow: int = 25) -> dict:
    """移动平均线分析。计算短期(快)和长期(慢)均线，判断金叉死叉和趋势方向。

    参数：
    - symbol: 币种（BTC/ETH/BNB）
    - timeframe: K线周期（5m/15m/30m/1h/4h/1d），默认 1h
    - fast: 快线周期，默认 7
    - slow: 慢线周期，默认 25

    返回：快慢线当前值、交叉信号（golden/death/none）、趋势方向（bullish/bearish/neutral）。

    适用场景：用户问「BTC趋势如何」「金叉了吗」「ETH 该做多还是做空」时调用。
    """
    sym = symbol.upper().strip()
    try:
        ohlcv = _fetch_ohlcv(sym, timeframe, limit=slow + 10)
    except Exception as e:
        return {"error": f"无法获取 {sym} K线数据: {e}"}

    closes = [candle[4] for candle in ohlcv]
    fast_ma = _sma(closes, fast)
    slow_ma = _sma(closes, slow)

    # 前一根 K 线的均线值（判断交叉）
    prev_closes = closes[:-1]
    prev_fast = _sma(prev_closes, fast)
    prev_slow = _sma(prev_closes, slow)

    # 交叉信号
    if prev_fast <= prev_slow and fast_ma > slow_ma:
        signal = "golden_cross"
        signal_cn = "金叉（看涨信号）"
    elif prev_fast >= prev_slow and fast_ma < slow_ma:
        signal = "death_cross"
        signal_cn = "死叉（看跌信号）"
    else:
        signal = "none"
        signal_cn = "无明显交叉"

    # 趋势方向：快线在慢线上方 = 多头
    trend = "bullish" if fast_ma > slow_ma else "bearish" if fast_ma < slow_ma else "neutral"

    return {
        "symbol": sym,
        "timeframe": timeframe,
        "fast_ma": round(fast_ma, 2),
        "slow_ma": round(slow_ma, 2),
        "fast_period": fast,
        "slow_period": slow,
        "signal": signal,
        "signal_cn": signal_cn,
        "trend": trend,
        "last_close": round(closes[-1], 2),
    }


def analyze_rsi(symbol: str, timeframe: str = "1h", period: int = 14) -> dict:
    """RSI 相对强弱指数分析。14 周期 RSI，判断超买超卖。

    参数：
    - symbol: 币种（BTC/ETH/BNB）
    - timeframe: K线周期，默认 1h
    - period: RSI 周期，默认 14

    返回：RSI 值 (0-100)、状态（oversold/neutral/overbought）、解读。

    适用场景：用户问「BTC 超买了吗」「ETH RSI 多少」「现在抄底合适吗」时调用。
    """
    sym = symbol.upper().strip()
    try:
        ohlcv = _fetch_ohlcv(sym, timeframe, limit=period * 5)
    except Exception as e:
        return {"error": f"无法获取 {sym} K线数据: {e}"}

    closes = [candle[4] for candle in ohlcv]

    # 计算涨跌
    gains, losses = [], []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(delta if delta > 0 else 0.0)
        losses.append(-delta if delta < 0 else 0.0)

    # Wilder 平滑
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        rsi = 100.0
    else:
        rs = avg_gain / avg_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))

    rsi = round(rsi, 2)

    # 状态判断
    if rsi >= 70:
        status = "overbought"
        advice = "超买区域，短期可能回调，不宜追高"
    elif rsi >= 50:
        status = "neutral_high"
        advice = "中性偏强，趋势偏多但未过热"
    elif rsi >= 30:
        status = "neutral_low"
        advice = "中性偏弱，趋势偏空但未极端"
    else:
        status = "oversold"
        advice = "超卖区域，短期可能反弹，不宜恐慌抛售"

    return {
        "symbol": sym,
        "timeframe": timeframe,
        "rsi": rsi,
        "period": period,
        "status": status,
        "advice": advice,
        "last_close": round(closes[-1], 2),
    }


def analyze_macd(symbol: str, timeframe: str = "1h") -> dict:
    """MACD 指数平滑异同移动平均分析。快线(DIF)/慢线(DEA)/柱状图。
    固定参数：EMA12 - EMA26 = DIF; DIF 的 EMA9 = DEA。

    参数：
    - symbol: 币种（BTC/ETH/BNB）
    - timeframe: K线周期，默认 1h

    返回：DIF/DEA 当前值、柱状图值、金叉/死叉信号、趋势强度。

    适用场景：用户问「MACD 怎么样」「趋势拐点来了吗」时调用。
    """
    sym = symbol.upper().strip()
    try:
        # MACD 需要足够数据：26 + 9 + margin
        ohlcv = _fetch_ohlcv(sym, timeframe, limit=60)
    except Exception as e:
        return {"error": f"无法获取 {sym} K线数据: {e}"}

    closes = [candle[4] for candle in ohlcv]
    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)

    dif = [ema12[i] - ema26[i] for i in range(len(closes))]
    dea = _ema(dif, 9)
    histogram = [2.0 * (dif[i] - dea[i]) for i in range(len(closes))]

    cur_dif = round(dif[-1], 4)
    cur_dea = round(dea[-1], 4)
    cur_hist = round(histogram[-1], 4)
    prev_hist = histogram[-2] if len(histogram) >= 2 else 0

    # 金叉：DIF 上穿 DEA；死叉：DIF 下穿 DEA
    prev_dif = dif[-2] if len(dif) >= 2 else 0
    prev_dea = dea[-2] if len(dea) >= 2 else 0

    if prev_dif <= prev_dea and cur_dif > cur_dea:
        signal = "golden_cross"
        signal_cn = "金叉（看涨信号，趋势可能反转向上）"
    elif prev_dif >= prev_dea and cur_dif < cur_dea:
        signal = "death_cross"
        signal_cn = "死叉（看跌信号，趋势可能反转向下）"
    else:
        signal = "none"
        signal_cn = "无交叉"

    # 柱状图变化：翻红（由负转正）= 多头动能增强
    if prev_hist < 0 and cur_hist > 0:
        hist_signal = "bullish_flip"
        hist_signal_cn = "柱翻红（多头动能增强）"
    elif prev_hist > 0 and cur_hist < 0:
        hist_signal = "bearish_flip"
        hist_signal_cn = "柱翻绿（空头动能增强）"
    else:
        hist_signal = "continuing"
        hist_signal_cn = "柱方向延续"

    # 趋势强度：柱状图绝对值越大动能越强
    hist_abs = abs(cur_hist)
    if hist_abs > 20:
        momentum = "strong"
    elif hist_abs > 5:
        momentum = "moderate"
    else:
        momentum = "weak"

    return {
        "symbol": sym,
        "timeframe": timeframe,
        "dif": cur_dif,
        "dea": cur_dea,
        "histogram": cur_hist,
        "signal": signal,
        "signal_cn": signal_cn,
        "histogram_signal": hist_signal,
        "histogram_signal_cn": hist_signal_cn,
        "momentum": momentum,
        "last_close": round(closes[-1], 2),
    }


def analyze_bollinger(symbol: str, timeframe: str = "1h",
                      period: int = 20, std_mult: float = 2.0) -> dict:
    """布林带分析。中轨(SMA)、上轨、下轨，判断价格波动通道。

    参数：
    - symbol: 币种（BTC/ETH/BNB）
    - timeframe: K线周期，默认 1h
    - period: 中轨 SMA 周期，默认 20
    - std_mult: 标准差倍数，默认 2.0

    返回：三轨价格、当前位置描述、带宽（窄=变盘前兆）、波动率。

    适用场景：用户问「BTC 到布林带上轨了吗」「波动率怎么样」「行情要变盘了吗」时调用。
    """
    sym = symbol.upper().strip()
    try:
        ohlcv = _fetch_ohlcv(sym, timeframe, limit=period * 3)
    except Exception as e:
        return {"error": f"无法获取 {sym} K线数据: {e}"}

    closes = [candle[4] for candle in ohlcv]
    recent = closes[-period:]
    mid = _sma(recent, period)
    std_val = _stdev(recent)

    upper = mid + std_mult * std_val
    lower = mid - std_mult * std_val
    last = closes[-1]

    # 当前位置
    if last >= upper:
        position = "above_upper"
        position_cn = "触及/突破上轨（超买，可能回调）"
    elif last >= mid:
        position = "above_mid"
        position_cn = "中轨上方（偏多，通道内正常）"
    elif last >= lower:
        position = "below_mid"
        position_cn = "中轨下方（偏空，通道内正常）"
    else:
        position = "below_lower"
        position_cn = "触及/跌破下轨（超卖，可能反弹）"

    # 带宽 = (upper - lower) / mid * 100%
    bandwidth = (upper - lower) / mid * 100 if mid > 0 else 0

    # 带宽收窄 = 变盘前兆
    # 也需要算前一根 K 线的带宽做对比
    prev_closes = closes[-(period + 1):-1]
    prev_mid = _sma(prev_closes, period) if len(prev_closes) >= period else mid
    prev_upper = prev_mid + std_mult * (_stdev(prev_closes) if len(prev_closes) >= 2 else std_val)
    prev_lower = prev_mid - std_mult * (_stdev(prev_closes) if len(prev_closes) >= 2 else std_val)
    prev_bw = (prev_upper - prev_lower) / prev_mid * 100 if prev_mid > 0 else bandwidth

    if bandwidth < prev_bw * 0.95:
        squeeze = "squeezing"
        squeeze_cn = "带宽收窄（变盘前兆，行情即将突破）"
    elif bandwidth > prev_bw * 1.2:
        squeeze = "expanding"
        squeeze_cn = "带宽扩张（波动加大，趋势中）"
    else:
        squeeze = "stable"
        squeeze_cn = "带宽稳定"

    return {
        "symbol": sym,
        "timeframe": timeframe,
        "upper": round(upper, 2),
        "mid": round(mid, 2),
        "lower": round(lower, 2),
        "last_close": round(last, 2),
        "position": position,
        "position_cn": position_cn,
        "bandwidth_pct": round(bandwidth, 2),
        "squeeze": squeeze,
        "squeeze_cn": squeeze_cn,
        "volatility": round(std_val, 2),
    }


# ==================== 工具注册表 ====================

TECHNICAL_TOOLS = [
    {"func": analyze_ma, "is_write": False},
    {"func": analyze_rsi, "is_write": False},
    {"func": analyze_macd, "is_write": False},
    {"func": analyze_bollinger, "is_write": False},
]
