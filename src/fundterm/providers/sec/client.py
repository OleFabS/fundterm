import asyncio
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from fundterm.config import Identity
from fundterm.providers.sec.filings import archive_dir, parse_index

COOLDOWN_SECONDS = 600
MIN_INTERVAL_SECONDS = 0.126


class SecError(Exception):
    def __init__(self, message: str, status: int = 502, retry_after: int = 0) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class RateGate:
    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self._next = 0.0
        self._blocked_until = 0.0

    def check(self) -> None:
        remaining = self._blocked_until - self.clock()
        if remaining > 0:
            raise SecError(
                "SEC pausiert Anfragen für zehn Minuten. Bitte später erneut versuchen.",
                503,
                max(1, int(remaining + 0.999)),
            )

    async def acquire(self) -> None:
        while True:
            with self._lock:
                self.check()
                delay = self._next - self.clock()
                if delay <= 0:
                    self._next = self.clock() + MIN_INTERVAL_SECONDS
                    return
            await asyncio.sleep(delay)

    def block(self) -> None:
        with self._lock:
            self._blocked_until = self.clock() + COOLDOWN_SECONDS


SHARED_GATE = RateGate()


class SecClient:
    def __init__(
        self,
        identity: Callable[[], Identity | None],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        gate: RateGate | None = None,
    ) -> None:
        self.identity = identity
        self.gate = gate or SHARED_GATE
        self.http = httpx.AsyncClient(transport=transport, timeout=45, follow_redirects=False)

    async def close(self) -> None:
        await self.http.aclose()

    async def get(self, url: str) -> httpx.Response:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in {"www.sec.gov", "data.sec.gov"}
            or parsed.username
            or parsed.port not in {None, 443}
        ):
            raise SecError("Invalid SEC document URL", 400)
        identity = self.identity()
        if identity is None:
            raise SecError("Einrichtung nötig: Name und E-Mail für SEC hinterlegen.", 428)
        await self.gate.acquire()
        try:
            response = await self.http.get(
                url,
                headers={
                    b"User-Agent": identity.user_agent.encode("utf-8"),
                    b"Accept-Encoding": b"gzip",
                },
            )
        except httpx.RequestError as error:
            raise SecError("SEC ist derzeit nicht erreichbar.") from error
        if response.status_code in {403, 429}:
            self.gate.block()
            raise SecError(
                "SEC hat den Zugriff begrenzt. Erneuter Versuch in zehn Minuten.",
                503,
                COOLDOWN_SECONDS,
            )
        if response.status_code == 404:
            raise SecError("SEC antwortet mit HTTP 404.", 404)
        if response.status_code != 200:
            raise SecError(f"SEC antwortet mit HTTP {response.status_code}.")
        return response

    async def json(self, url: str) -> Any:
        response = await self.get(url)
        try:
            # Companyfacts can be several megabytes; parse off the event loop.
            return await asyncio.to_thread(response.json)
        except ValueError as error:
            raise SecError("Ungültige JSON-Antwort von SEC.") from error

    async def tickers(self) -> dict:
        return await self.json("https://www.sec.gov/files/company_tickers_exchange.json")

    async def companyfacts(self, cik: str) -> dict:
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010}.json"
        try:
            return await self.json(url)
        except SecError as error:
            if error.status == 404:
                # Issuers without XBRL filings (new listings, some foreign issuers) have no facts.
                return {"facts": {}}
            raise

    async def submissions(self, cik: str) -> dict:
        return await self.json(f"https://data.sec.gov/submissions/CIK{int(cik):010}.json")

    async def submission_page(self, name: str) -> dict:
        return await self.json(f"https://data.sec.gov/submissions/{name}")

    async def filing_documents(self, cik: str, accession: str) -> list[dict]:
        parts = accession.split("-")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            raise SecError("Invalid accession", 400)
        url = f"{archive_dir(cik, accession)}/{accession}-index.html"
        return parse_index((await self.get(url)).text)
