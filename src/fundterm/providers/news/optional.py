from datetime import UTC, datetime, timedelta

import httpx

from fundterm.providers.base import ProviderError


class OptionalNews:
    def __init__(self, name: str, key: str) -> None:
        self.name = name
        self.key = key

    async def news(self, ticker: str, company: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                if self.name == "FMP":
                    response = await client.get(
                        "https://financialmodelingprep.com/stable/news/stock",
                        params={"symbols": ticker, "limit": 30, "apikey": self.key},
                    )
                    response.raise_for_status()
                    return [
                        {
                            "title": row["title"],
                            "url": row["url"],
                            "published_at": row["publishedDate"],
                        }
                        for row in response.json()
                    ]
                today = datetime.now(UTC).date()
                response = await client.get(
                    "https://finnhub.io/api/v1/company-news",
                    params={
                        "symbol": ticker,
                        "from": (today - timedelta(days=30)).isoformat(),
                        "to": today.isoformat(),
                    },
                    headers={"X-Finnhub-Token": self.key},
                )
                response.raise_for_status()
                return [
                    {
                        "title": row["headline"],
                        "url": row["url"],
                        "published_at": datetime.fromtimestamp(row["datetime"], UTC).isoformat(),
                    }
                    for row in response.json()
                ]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as error:
            raise ProviderError(f"{self.name} news is unavailable") from error
