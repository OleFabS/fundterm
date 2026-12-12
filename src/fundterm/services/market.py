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
REVALIDATE_ERROR_TTL = 60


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
    def __init__(
        self,
        repo: Repository,
        clock: Callable[[], float] = time.time,
        *,
        on_update: Callable[[str, str], None] | None = None,
    ) -> None:
        self.repo = repo
        self.clock = clock
        self.flight = SingleFlight()
        self._error_until: dict[str, float] = {}
        self._on_update = on_update

    def is_refreshing(self, kind: str, key: str) -> bool:
        return self.flight.is_running(f"{kind}:{key}")

    def clear_errors(self, ticker: str, cik: str | None = None) -> None:
        suffixes = (f":{ticker}",) if cik is None else (f":{ticker}", f":{cik}")
        for key in [item for item in self._error_until if item.endswith(suffixes)]:
            self._error_until.pop(key, None)

    async def _store(
        self, kind: str, ticker: str, source: str, value: dict, previous: dict | None
    ) -> tuple[dict, float]:
        now = self.clock()
        if kind == "analysts":
            value = rating_history(value, previous if previous is not None else {}, now)
            consensus = value.get("forward_consensus")
            if consensus:
                observed = datetime.fromtimestamp(now, UTC).date().isoformat()
                await asyncio.to_thread(self.repo.save_consensus, ticker, now, observed, consensus)
        await asyncio.to_thread(self.repo.put, kind, ticker, value, source, now=now)
        if self._on_update is not None:
            self._on_update(kind, ticker)
        return value, now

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
        key = f"{kind}:{ticker}"
        now = self.clock()
        cached = await asyncio.to_thread(self.repo.get, kind, ticker, ttl=ttl, now=now)
        usable = cached is not None and (not require_forward or "forward_consensus" in cached.value)
        if usable and cached is not None and cached.fresh:
            return {
                **cached.value,
                "fetched_at": cached.fetched_at,
                "stale": False,
                "refreshing": False,
            }
        if usable and cached is not None and cached.fetched_at > 0:
            if self.flight.is_running(key):
                return {
                    **cached.value,
                    "fetched_at": cached.fetched_at,
                    "stale": True,
                    "refreshing": True,
                }
            if now < self._error_until.get(key, 0.0):
                return {
                    **cached.value,
                    "fetched_at": cached.fetched_at,
                    "stale": True,
                    "refreshing": False,
                }

            async def revalidate() -> None:
                try:
                    value = await fetch()
                except ProviderError:
                    self._error_until[key] = self.clock() + REVALIDATE_ERROR_TTL
                    return
                self._error_until.pop(key, None)
                await self._store(kind, ticker, source, value, cached.value)

            self.flight.start_background(key, revalidate)
            return {
                **cached.value,
                "fetched_at": cached.fetched_at,
                "stale": True,
                "refreshing": True,
            }

        async def refresh() -> dict:
            current = await asyncio.to_thread(
                self.repo.get, kind, ticker, ttl=ttl, now=self.clock()
            )
            if (
                current is not None
                and current.fresh
                and (not require_forward or "forward_consensus" in current.value)
            ):
                return {
                    **current.value,
                    "fetched_at": current.fetched_at,
                    "stale": False,
                    "refreshing": False,
                }
            try:
                value = await fetch()
            except ProviderError:
                self._error_until[key] = self.clock() + REVALIDATE_ERROR_TTL
                if current is not None:
                    return {
                        **current.value,
                        "fetched_at": current.fetched_at,
                        "stale": True,
                        "refreshing": False,
                    }
                raise
            self._error_until.pop(key, None)
            stored, saved_at = await self._store(
                kind, ticker, source, value, current.value if current is not None else None
            )
            return {**stored, "fetched_at": saved_at, "stale": False, "refreshing": False}

        return await self.flight.run(key, refresh)
