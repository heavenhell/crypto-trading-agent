"""
联网搜索工具 —— LLM 可自由调用，自己决定搜什么、怎么理解结果。

用 DuckDuckGo（免费、无需 API key），返回标题+摘要+链接。
"""
from duckduckgo_search import DDGS


def search_web(query: str, max_results: int = 5) -> list[dict]:
    """
    联网搜索。LLM 根据用户意图构造查询词，拿到结果后综合分析。

    参数：
    - query: 搜索词，建议中英文关键词。例："BTC ETF 最新消息" "Ethereum 监管 2026"
    - max_results: 返回条数，默认 5，最多 10

    返回：[{title, body, href}, ...]
    """
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=min(max_results, 10)))
        return [
            {"title": r["title"], "body": r["body"], "href": r["href"]}
            for r in results
        ] or [{"title": "无结果", "body": "未找到相关内容", "href": ""}]
    except Exception as e:
        return [{"title": "搜索失败", "body": str(e), "href": ""}]
