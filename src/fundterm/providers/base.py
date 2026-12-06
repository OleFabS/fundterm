from typing import Protocol


class ProviderError(RuntimeError):
    """A data source could not fulfill a request."""


class PricesProvider(Protocol):
    async def prices(self, ticker: str) -> dict: ...
    async def valuation_market(self, ticker: str) -> dict: ...


class AnalystsProvider(Protocol):
    async def analysts(self, ticker: str) -> dict: ...


class FinancialsProvider(Protocol):
    async def quarterly(self, ticker: str) -> list[dict]: ...


class NewsProvider(Protocol):
    name: str

    async def news(self, ticker: str, company: str) -> list[dict]: ...
