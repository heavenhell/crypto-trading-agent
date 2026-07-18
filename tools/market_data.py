"""
外部市场数据（非交易所 API）—— 免费、无需 API key。

数据源：
  - Fear & Greed Index (alternative.me) — 市场情绪 0-100
  - CoinGecko 趋势榜 — 当前热门币种
  - CoinGecko 社区数据 — Telegram/Facebook/Reddit 粉丝数（部分币种有数据）
  - LunarCrush v2 — 社交热度/新闻动态（⚠️ v2 API 已下线，不可用）
  - Santiment — 社交量/开发活跃度（GraphQL，免费 tier 有 30 天延迟）
"""

import json
import logging
from urllib.request import Request, urlopen
from urllib.error import URLError

logger = logging.getLogger(__name__)


# ==================== Fear & Greed Index ====================

def fetch_fear_greed_index() -> dict:
    """获取当前加密货币恐惧贪婪指数（0-100）。
    0=极度恐惧，100=极度贪婪。数据来自 alternative.me，免费无需 key。
    返回当前值、分类标签和历史值。

    适用场景：用户问「市场情绪」「恐惧贪婪」「现在该买还是该卖」时调用。
    """
    try:
        req = Request(
            "https://api.alternative.me/fng/?limit=3",
            headers={"User-Agent": "CryptoAgent/1.0"},
        )
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except URLError as e:
        logger.warning("Fear & Greed API 不可达: %s", e)
        return {"error": f"Fear & Greed API 不可达: {e}"}
    except json.JSONDecodeError:
        return {"error": "恐惧贪婪指数接口返回格式异常"}

    items = data.get("data", [])
    if not items:
        return {"error": "恐惧贪婪指数无数据"}

    result = {
        "source": "alternative.me",
        "current": {
            "value": int(items[0]["value"]),
            "classification": items[0]["value_classification"],
        },
    }

    # 加一条昨天的做对比
    if len(items) > 1:
        result["yesterday"] = {
            "value": int(items[1]["value"]),
            "classification": items[1]["value_classification"],
        }

    return result


# ==================== CoinGecko 趋势榜 ====================

def fetch_trending_coins() -> dict:
    """获取 CoinGecko 当前热门搜索币种。免费，无需 key。
    返回币种名称、代号、排名、市值排名等信息。

    适用场景：用户问「最近什么币火」「热门币种」「趋势榜」时调用。
    """
    try:
        req = Request(
            "https://api.coingecko.com/api/v3/search/trending",
            headers={"User-Agent": "CryptoAgent/1.0"},
        )
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except URLError as e:
        # HTTPError 429 (rate limit) or other
        err_str = str(e)
        if "429" in err_str:
            logger.warning("CoinGecko rate limited")
            return {"error": "CoinGecko 请求太频繁，请稍后重试"}
        logger.warning("CoinGecko API 不可达: %s", e)
        return {"error": f"CoinGecko API 不可达: {e}"}
    except json.JSONDecodeError:
        return {"error": "CoinGecko 接口返回格式异常"}

    coins_data = data.get("coins", [])
    if not coins_data:
        return {"source": "CoinGecko", "trending": []}

    trending = []
    for entry in coins_data[:7]:  # top 7
        item = entry.get("item", {})
        trending.append({
            "name": item.get("name", ""),
            "symbol": (item.get("symbol") or "").upper(),
            "market_cap_rank": item.get("market_cap_rank"),
            "score": item.get("score"),  # CoinGecko 内部排名分
        })

    return {"source": "CoinGecko", "trending": trending}


# ==================== CoinGecko 社区数据 ====================

def fetch_coingecko_community(symbol: str) -> dict:
    """获取某币种的社区数据（Telegram、Facebook 等），来自 CoinGecko 免费 API。
    参数 symbol 如 'bitcoin'、'ethereum'、'bnb'（小写全名，非代码）。
    返回 Telegram 用户数、Facebook 点赞数等社交指标。

    适用场景：用户问「BTC社区热度」「以太坊有多少粉丝」时调用。
    """
    sym = symbol.lower().strip()
    try:
        req = Request(
            f"https://api.coingecko.com/api/v3/coins/{sym}"
            "?localization=false&tickers=false&market_data=false"
            "&community_data=true&developer_data=false",
            headers={"User-Agent": "CryptoAgent/1.0"},
        )
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except URLError as e:
        logger.warning("CoinGecko community API 不可达: %s", e)
        return {"error": f"CoinGecko 社区数据 API 不可达: {e}"}
    except json.JSONDecodeError:
        return {"error": "CoinGecko 社区数据接口返回格式异常"}

    community = data.get("community_data", {})
    if not community:
        return {"source": "CoinGecko", "symbol": sym, "community": {},
                "note": "无社区数据"}

    result = {
        "source": "CoinGecko",
        "symbol": sym,
        "name": data.get("name", sym),
        "community": {},
    }

    # Telegram
    tg = community.get("telegram_channel_user_count")
    if tg:
        result["community"]["telegram_users"] = tg

    # Facebook
    fb = community.get("facebook_likes")
    if fb:
        result["community"]["facebook_likes"] = fb

    # Twitter — 虽已废弃但可能还有历史数据
    tw = community.get("twitter_followers")
    if tw:
        result["community"]["twitter_followers"] = tw

    # Reddit
    rd = community.get("reddit_subscribers")
    if rd:
        result["community"]["reddit_subscribers"] = rd
        result["community"]["reddit_avg_posts_48h"] = community.get("reddit_average_posts_48h", 0)
        result["community"]["reddit_active_48h"] = community.get("reddit_accounts_active_48h", 0)

    return result


# ==================== Santiment 链上+社交情绪 ====================

SANTIMENT_GQL = "https://api.santiment.net/graphql"


def fetch_santiment_social(symbol: str) -> dict:
    """获取 Santiment 社交指标（社交量、开发活跃度）。
    GraphQL 公开 API，免费 tier 无需 key 但有 30 天数据延迟。

    适用场景：用户问「BTC社交情绪」「ETH开发活跃度」「某个币的链上社交数据」时调用。
    """
    import datetime as _dt
    sym = symbol.lower().strip()

    # ★ 免费 tier 有 30 天延迟，需用过期的日期
    to_date = (_dt.datetime.utcnow() - _dt.timedelta(days=30)).strftime("%Y-%m-%dT00:00:00Z")
    from_date = (_dt.datetime.utcnow() - _dt.timedelta(days=37)).strftime("%Y-%m-%dT00:00:00Z")

    # GraphQL: 必须用 getMetric + timeseriesData 格式
    query = """
    {
      socialVolume: getMetric(metric: "social_volume_total") {
        timeseriesData(
          slug: "%s"
          from: "%s"
          to: "%s"
          interval: "1d"
        ) {
          datetime
          value
        }
      }
      devActivity: getMetric(metric: "dev_activity") {
        timeseriesData(
          slug: "%s"
          from: "%s"
          to: "%s"
          interval: "1w"
        ) {
          datetime
          value
        }
      }
    }
    """ % (sym, from_date, to_date, sym, from_date, to_date)

    try:
        req = Request(
            SANTIMENT_GQL,
            data=json.dumps({"query": query}).encode("utf-8"),
            headers={
                "User-Agent": "CryptoAgent/1.0",
                "Content-Type": "application/json",
            },
        )
        with urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode())
    except URLError as e:
        err_str = str(e)
        if "429" in err_str:
            return {"error": "Santiment API 请求太频繁，请稍后重试（免费版限速）"}
        logger.warning("Santiment API 不可达: %s", e)
        return {"error": f"Santiment API 不可达: {e}"}
    except json.JSONDecodeError:
        return {"error": "Santiment 接口返回格式异常"}

    # 检查错误
    errors = result.get("errors", [])
    if errors:
        return {"error": f"Santiment 查询失败: {errors[0].get('message', str(errors))}"}

    data = result.get("data", {})
    if not data:
        return {"source": "Santiment", "symbol": sym, "note": "无数据（可能是不支持的币种）"}

    out = {"source": "Santiment", "symbol": sym,
           "note": "数据有 ~30 天延迟（免费 tier 限制）"}

    # 社交量趋势
    sv_metric = data.get("socialVolume", {})
    sv = sv_metric.get("timeseriesData") if sv_metric else None
    if sv:
        out["social_volume"] = {
            "latest": sv[-1].get("value") if sv else 0,
            "trend": _describe_trend([d.get("value", 0) for d in sv]),
            "data_points": len(sv),
        }

    # 开发活跃度
    da_metric = data.get("devActivity", {})
    da = da_metric.get("timeseriesData") if da_metric else None
    if da:
        out["dev_activity"] = {
            "latest": da[-1].get("value") if da else 0,
            "trend": _describe_trend([d.get("value", 0) for d in da]),
            "data_points": len(da),
        }

    return out


def _describe_trend(values: list) -> str:
    """给定数值序列，返回趋势描述：上升/下降/平稳。"""
    if not values or len(values) < 2:
        return "数据不足"
    first, last = values[0], values[-1]
    if first == 0:
        return "up" if last > 0 else "flat"
    change = (last - first) / abs(first)
    if change > 0.1:
        return "up"
    elif change < -0.1:
        return "down"
    return "flat"


# ==================== 工具注册表 ====================

MARKET_TOOLS = [
    {"func": fetch_fear_greed_index, "is_write": False},
    {"func": fetch_trending_coins, "is_write": False},
    {"func": fetch_coingecko_community, "is_write": False},
    {"func": fetch_santiment_social, "is_write": False},
]
