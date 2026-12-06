import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from fundterm.db.cache import SingleFlight
from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError

PRICE_TTL = 15 * 60
ANALYST_TTL = 24 * 60 * 60
NEWS_TTL = 30 * 60


def rating_history(current: dict, previous: dict, now: float) -> dict:
    today = datetime.fromtimestamp(now, UTC)
    current_month = today.year * 12 + today.month - 1
    history = {row["month"]: row for row in previous.get("rating_history", [])}
    for row in current.pop("ratings"):
        period = row["period"].removesuffix("m")
        if not period.lstrip("-").isdigit():
            continue
        year, month = divmod(current_month + int(period), 12)
        date = f"{year:04d}-{month + 1:02d}"
        history[date] = {"month": date, **{key: val for key, val in row.items() if key != "period"}}
    return {**current, "rating_history": [history[key] for key in sorted(history)]}


class MarketCache:
    def __init__(self, repo: Repository, clock: Callable[[], float] = time.time) -> None:
        self.repo = repo
        self.clock = clock
        self.flight = SingleFlight()

    async def load(
        self,
        kind: str,
        ticker: str,
        source: str,
        ttl: int,
        fetch: Callable[[], Awaitable[dict]],
        *,
        require_forward: bool = False,
    ) -> dict:
        async def refresh() -> dict:
            cached = await asyncio.to_thread(self.repo.get, kind, ticker, ttl=ttl, now=self.clock())
            if (
                cached is not None
                and cached.fresh
                and (not require_forward or "forward_consensus" in cached.value)
            ):
                return {**cached.value, "fetched_at": cached.fetched_at, "stale": False}
            try:
                value = await fetch()
            except ProviderError:
                if cached is not None:
                    return {**cached.value, "fetched_at": cached.fetched_at, "stale": True}
                raise
            now = self.clock()
            if kind == "analysts":
                value = rating_history(value, cached.value if cached is not None else {}, now)
                consensus = value.get("forward_consensus")
                if consensus:
                    observed = datetime.fromtimestamp(now, UTC).date().isoformat()
                    await asyncio.to_thread(
                        self.repo.save_consensus, ticker, now, observed, consensus
                    )
            await asyncio.to_thread(self.repo.put, kind, ticker, value, source, now=now)
            return {**value, "fetched_at": now, "stale": False}

        return await self.flight.run(f"{kind}:{ticker}", refresh)
