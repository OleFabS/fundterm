from datetime import UTC
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import httpx

from fundterm.providers.base import ProviderError


class GoogleNews:
    name = "Google News"

    async def news(self, ticker: str, company: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(
                    "https://news.google.com/rss/search",
                    params={
                        "q": f'"{company}" {ticker} when:30d',
                        "hl": "en-US",
                        "gl": "US",
                        "ceid": "US:en",
                    },
                )
                response.raise_for_status()
            return parse_rss(response.text)
        except (httpx.HTTPError, ElementTree.ParseError) as error:
            raise ProviderError("Google News is unavailable") from error


def parse_rss(xml: str) -> list[dict]:
    articles = []
    for item in ElementTree.fromstring(xml).findall("./channel/item"):
        title, link = item.findtext("title"), item.findtext("link")
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
        except (TypeError, ValueError):
            continue
        if not title or not link:
            continue
        publisher = item.findtext("source")
        if publisher:
            title = title.removesuffix(f" - {publisher}")
        articles.append(
            {
                "title": title,
                "url": link,
                "published_at": published.astimezone(UTC).isoformat(),
            }
        )
    return articles
