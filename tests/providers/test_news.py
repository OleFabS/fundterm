import asyncio
from pathlib import Path

import pytest

from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError
from fundterm.providers.news.google import parse_rss
from fundterm.services.market import NEWS_TTL, MarketCache
from fundterm.services.news import merge_articles, news, news_providers

YAHOO = [
    {
        "title": "Uber expands airport bookings!",
        "url": "https://finance.yahoo.com/example",
        "published_at": "2025-01-03T15:00:00Z",
    }
]


def test_merge_newest_first_with_both_sources():
    fixture = Path(__file__).parents[1] / "fixtures/news/google.xml"
    result = merge_articles([("Google News", parse_rss(fixture.read_text())), ("Yahoo", YAHOO)])
    assert len(result) == 2
    assert result[0]["sources"] == ["Google News", "Yahoo"]
    assert result[0]["source_urls"]["Google News"].startswith("https://news.google.com/")
    assert result[0]["published_at"] > result[1]["published_at"]


def test_news_partial_outage_caches_only_available_sources(tmp_path, monkeypatch):
    calls = []

    class Feed:
        def __init__(self, name):
            self.name = name

        async def news(self, ticker, company):
            calls.append(self.name)
            if self.name == "Google News":
                raise ProviderError("unavailable")
            return YAHOO

    monkeypatch.delenv("FMP_API_KEY", raising=False)
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setattr("fundterm.services.news.GoogleNews", lambda: Feed("Google News"))
    yahoo = Feed("Yahoo")

    async def run():
        repo = Repository(tmp_path / "news.duckdb")
        now = 0
        cache = MarketCache(repo, lambda: now)
        try:
            feeds = news_providers(yahoo)
            for _ in range(2):
                result = await news(cache, feeds, "UBER", "Uber Technologies")
                assert result["unavailable_sources"] == ["Google News"]
                assert result["articles"][0]["sources"] == ["Yahoo"]
            assert calls.count("Yahoo") == 1
            assert calls.count("Google News") == 2
            now += NEWS_TTL + 1
            await news(cache, feeds, "UBER", "Uber Technologies")
            assert calls.count("Yahoo") == 2
            with pytest.raises(ProviderError):
                await news(cache, feeds[1:], "UBER", "Uber Technologies")
        finally:
            repo.close()

    asyncio.run(run())
