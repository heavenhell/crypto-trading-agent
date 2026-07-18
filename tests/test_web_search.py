from tools import web_search


def test_search_uses_ddgs_and_normalizes_results(monkeypatch):
    class FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def text(self, query, max_results):
            assert query == "BTC ETF"
            assert max_results == 3
            return [{
                "title": "Result",
                "body": "Summary",
                "href": "https://example.com",
            }]

    monkeypatch.setattr(web_search, "DDGS", FakeDDGS)
    assert web_search.search_web("BTC ETF", 3) == [{
        "title": "Result",
        "body": "Summary",
        "href": "https://example.com",
    }]
