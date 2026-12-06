import asyncio
import random
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any

from fundterm.providers.base import ProviderError
from fundterm.providers.yahoo.analysts import analysts
from fundterm.providers.yahoo.financials import quarterly
from fundterm.providers.yahoo.prices import prices, valuation_market

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="yahoo")


class YahooProvider:
    name = "Yahoo"

    @staticmethod
    def _load[T](ticker: str, read: Callable[[Any], T]) -> T:
        from yfinance import Ticker, config
        from yfinance.exceptions import YFRateLimitError

        # Surface errors that yfinance otherwise logs and converts to empty data.
        previous = config.debug.hide_exceptions
        config.debug.hide_exceptions = False
        try:
            for attempt in range(3):
                try:
                    return read(Ticker(ticker))
                except YFRateLimitError as error:
                    if attempt == 2:
                        raise ProviderError("Yahoo rate limit reached") from error
                    time.sleep(2**attempt + random.uniform(0, 0.5))
                except Exception as error:
                    raise ProviderError("Yahoo could not load this data") from error
        finally:
            config.debug.hide_exceptions = previous
        raise AssertionError("Retry loop ended unexpectedly")

    async def _run[T](self, ticker: str, read: Callable[[Any], T]) -> T:
        return await asyncio.get_running_loop().run_in_executor(_worker, self._load, ticker, read)

    async def prices(self, ticker: str) -> dict:
        return await self._run(ticker, prices)

    async def valuation_market(self, ticker: str) -> dict:
        return await self._run(ticker, valuation_market)

    async def analysts(self, ticker: str) -> dict:
        return await self._run(ticker, analysts)

    async def quarterly(self, ticker: str) -> list[dict]:
        return await self._run(ticker, quarterly)

    async def quarterly_ratios(self, ticker: str) -> list[dict]:
        return await self._run(ticker, partial(quarterly, for_ratios=True))

    async def news(self, ticker: str, company: str) -> list[dict]:
        return await self._run(ticker, news)


def news(stock: Any) -> list[dict]:
    articles = []
    for raw in stock.get_news():
        item = raw.get("content", {})
        link = (item.get("canonicalUrl") or item.get("clickThroughUrl") or {}).get("url")
        if item.get("title") and item.get("pubDate") and link:
            articles.append({"title": item["title"], "published_at": item["pubDate"], "url": link})
    return articles
