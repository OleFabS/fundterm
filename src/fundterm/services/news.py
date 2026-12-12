import asyncio
import os
import re
import unicodedata
from datetime import UTC, datetime
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from fundterm.providers.base import NewsProvider, ProviderError
from fundterm.providers.news.google import GoogleNews
from fundterm.providers.news.optional import OptionalNews
from fundterm.services.market import NEWS_TTL, MarketCache


def news_providers(yahoo: NewsProvider) -> list[NewsProvider]:
    providers: list[NewsProvider] = [yahoo, GoogleNews()]
    for name, variable in (("FMP", "FMP_API_KEY"), ("Finnhub", "FINNHUB_API_KEY")):
        if key := os.getenv(variable, "").strip():
            providers.append(OptionalNews(name, key))
    return providers


def title_key(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return " ".join(re.findall(r"[^\W_]+", normalized))


def merge_articles(feeds: list[tuple[str, list[dict]]]) -> list[dict]:
    candidates = []
    for source, articles in feeds:
        for article in articles:
            try:
                date = datetime.fromisoformat(article["published_at"])
                date = date.replace(tzinfo=date.tzinfo or UTC).astimezone(UTC)
                url = urlsplit(article["url"])
            except (KeyError, TypeError, ValueError):
                continue
            key = title_key(article["title"])
            if key and url.scheme in {"https", "http"} and url.netloc:
                candidates.append((date, key, article, source))
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    merged: list[tuple[str, dict]] = []
    for date, key, article, source in candidates:
        match = next(
            (
                item
                for prior, item in merged
                if prior == key
                or (
                    min(len(prior), len(key)) >= 20
                    and SequenceMatcher(None, prior, key, autojunk=False).ratio() >= 0.93
                )
            ),
            None,
        )
        if match is None:
            merged.append(
                (
                    key,
                    {
                        **article,
                        "published_at": date.isoformat(),
                        "sources": [source],
                        "source_urls": {source: article["url"]},
                    },
                )
            )
        elif source not in match["sources"]:
            match["sources"].append(source)
            match["source_urls"][source] = article["url"]
    return [article for _, article in merged]


async def news(
    cache: MarketCache,
    providers: list[NewsProvider],
    ticker: str,
    company: str,
) -> dict:
    async def load(provider: NewsProvider) -> dict:
        async def fetch() -> dict:
            return {"articles": await provider.news(ticker, company)}

        return await cache.load(f"news:{provider.name}", ticker, provider.name, NEWS_TTL, fetch)

    results = await asyncio.gather(
        *(load(provider) for provider in providers), return_exceptions=True
    )
    feeds = []
    unavailable = []
    stale_sources = []
    refreshing = False
    for provider, result in zip(providers, results, strict=True):
        if isinstance(result, ProviderError):
            unavailable.append(provider.name)
        elif isinstance(result, BaseException):
            raise result
        else:
            feeds.append((provider.name, result["articles"]))
            if result["stale"]:
                stale_sources.append(provider.name)
            if result.get("refreshing"):
                refreshing = True
    if not feeds:
        raise ProviderError("No news source is currently available")
    return {
        "articles": merge_articles(feeds),
        "unavailable_sources": unavailable,
        "stale_sources": stale_sources,
        "refreshing": refreshing,
    }
