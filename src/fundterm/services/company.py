import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING
from xml.etree.ElementTree import ParseError

from fundterm import text
from fundterm.db.cache import SingleFlight
from fundterm.db.repo import Cached, Repository
from fundterm.providers.base import (
    AnalystsProvider,
    FinancialsProvider,
    NewsProvider,
    PricesProvider,
)
from fundterm.providers.sec.client import SecClient, SecError
from fundterm.providers.sec.filings import archive_dir, expand_filings
from fundterm.providers.sec.instances import (
    instance_name,
    merge_instance,
    missing_filings,
    parse_instance,
)
from fundterm.providers.sec.tickers import normalize_ticker, parse_tickers, search
from fundterm.providers.yahoo import YahooProvider
from fundterm.services.financials import financials
from fundterm.services.market import MarketCache
from fundterm.services.news import news_providers

if TYPE_CHECKING:
    from fundterm.services.valuation import Valuation

COMPANY_TTL = 24 * 60 * 60
FACTS_RETRY_TTL = 60
REVALIDATE_ERROR_TTL = 60
FINANCIALS_VERSION = 16
TICKERS_TTL = 86400
FINANCIAL_FORMS = {"10-K", "10-Q", "8-K", "20-F", "40-F", "6-K"}
ANNUAL_FORMS = {"10-K", "20-F", "40-F"}


def base_form(row: dict) -> str:
    return row.get("form", "").removesuffix("/A")


def financial_accessions(filings: list[dict]) -> list[str]:
    return [row["accessionNumber"] for row in filings if base_form(row) in FINANCIAL_FORMS]


def foreign_issuer(filings: list[dict]) -> bool:
    annual = [base_form(row) for row in filings if base_form(row) in ANNUAL_FORMS]
    if annual:
        return annual[0] in {"20-F", "40-F"}
    return any(row.get("form") == "6-K" for row in filings)


def served(cached: Cached, *, stale: bool, refreshing: bool = False) -> dict:
    return {
        **cached.value,
        "fetched_at": cached.fetched_at,
        "stale": stale,
        "refreshing": refreshing,
    }


class CompanyService:
    def __init__(
        self,
        repo: Repository,
        sec: SecClient,
        *,
        clock: Callable[[], float] = time.time,
        prices: PricesProvider | None = None,
        analysts: AnalystsProvider | None = None,
        quarterly: FinancialsProvider | None = None,
        news: list[NewsProvider] | None = None,
    ) -> None:
        self.repo, self.sec, self.clock = repo, sec, clock
        self.flight = SingleFlight()
        self._error_until: dict[str, float] = {}
        self.valuations: OrderedDict[tuple, tuple[float, Valuation]] = OrderedDict()
        yahoo = YahooProvider()
        self.prices = prices if prices is not None else yahoo
        self.analysts = analysts if analysts is not None else yahoo
        self.quarterly = quarterly if quarterly is not None else yahoo
        self.news = news if news is not None else news_providers(yahoo)
        self.market = MarketCache(repo, clock, on_update=self._on_market_update)

    def _on_market_update(self, kind: str, key: str) -> None:
        if kind in {"prices", "prices_max", "valuation_market", "analysts", "quarterly_ratios_v2"}:
            self.evict_valuations(ticker=key)

    def evict_valuations(self, *, cik: str | None = None, ticker: str | None = None) -> None:
        for state in [
            item
            for item in self.valuations
            if (ticker is not None and item[0] == ticker) or (cik is not None and item[1] == cik)
        ]:
            self.valuations.pop(state, None)

    def clear_revalidate_errors(self, cik: str, ticker: str) -> None:
        self._error_until.pop(f"company:{cik}", None)
        self._error_until.pop(f"segments:{cik}", None)
        self.market.clear_errors(ticker, cik)

    async def wait_for_revalidation(self) -> None:
        await self.flight.drain()
        await self.market.flight.drain()

    def today(self) -> date:
        return datetime.fromtimestamp(self.clock(), UTC).date()

    async def close(self) -> None:
        await self.flight.cancel_background()
        await self.market.flight.cancel_background()
        await self.sec.close()
        await asyncio.to_thread(self.repo.close)

    async def search(self, query: str) -> list[dict]:
        now = self.clock()
        cached = await asyncio.to_thread(self.repo.get, "tickers", "all", ttl=TICKERS_TTL, now=now)
        if cached is not None and cached.fresh:
            return search(cached.value, query)
        if cached is not None and cached.fetched_at > 0:
            if not self.flight.is_running("tickers") and now >= self._error_until.get(
                "tickers", 0.0
            ):

                async def revalidate_tickers() -> None:
                    try:
                        rows = parse_tickers(await self.sec.tickers())
                    except SecError:
                        self._error_until["tickers"] = self.clock() + REVALIDATE_ERROR_TTL
                        return
                    self._error_until.pop("tickers", None)
                    await asyncio.to_thread(
                        self.repo.put, "tickers", "all", rows, "SEC", now=self.clock()
                    )

                self.flight.start_background("tickers", revalidate_tickers)
            return search(cached.value, query)

        async def load() -> list[dict]:
            current = await asyncio.to_thread(
                self.repo.get, "tickers", "all", ttl=TICKERS_TTL, now=self.clock()
            )
            if current and current.fresh:
                return current.value
            try:
                rows = parse_tickers(await self.sec.tickers())
            except SecError:
                self._error_until["tickers"] = self.clock() + REVALIDATE_ERROR_TTL
                if current is None:
                    raise
                return current.value
            self._error_until.pop("tickers", None)
            await asyncio.to_thread(self.repo.put, "tickers", "all", rows, "SEC", now=self.clock())
            return rows

        return search(await self.flight.run("tickers", load), query)

    async def exact_match(self, ticker: str) -> dict:
        ticker = normalize_ticker(ticker)
        match = next((item for item in await self.search(ticker) if item["ticker"] == ticker), None)
        if match is None:
            raise SecError("Unbekannter Ticker", 404)
        return match

    async def company(self, ticker: str) -> dict:
        match = await self.exact_match(ticker)
        cik = match["cik"]
        key = f"company:{cik}"

        def decorate(issuer: dict) -> dict:
            return {
                **issuer,
                "ticker": match["ticker"],
                "exchange": match["exchange"],
                "name": issuer.get("name") or match["name"],
            }

        now = self.clock()
        cached = await asyncio.to_thread(self.repo.get, "company", cik, ttl=COMPANY_TTL, now=now)
        usable = cached is not None and cached.value.get("financials_version") == FINANCIALS_VERSION
        if usable and cached is not None and cached.fresh:
            return decorate(served(cached, stale=False, refreshing=False))
        if usable and cached is not None and cached.fetched_at > 0:
            pending = await asyncio.to_thread(
                self.repo.get, "facts_pending", cik, ttl=FACTS_RETRY_TTL, now=now
            )
            if pending is not None and pending.fresh:
                return decorate(served(cached, stale=True, refreshing=False))
            if self.flight.is_running(key):
                return decorate(served(cached, stale=True, refreshing=True))
            if now < self._error_until.get(key, 0.0):
                return decorate(served(cached, stale=True, refreshing=False))

            async def revalidate() -> None:
                try:
                    await self._refresh(cik, cached)
                except SecError:
                    self._error_until[key] = self.clock() + REVALIDATE_ERROR_TTL
                    return
                self._error_until.pop(key, None)
                self.evict_valuations(cik=cik)

            self.flight.start_background(key, revalidate)
            return decorate(served(cached, stale=True, refreshing=True))

        async def load() -> dict:
            current = await asyncio.to_thread(
                self.repo.get, "company", cik, ttl=COMPANY_TTL, now=self.clock()
            )
            if (
                current is not None
                and current.fresh
                and current.value.get("financials_version") == FINANCIALS_VERSION
            ):
                return served(current, stale=False, refreshing=False)
            try:
                refreshed = await self._refresh(cik, current)
            except SecError:
                self._error_until[key] = self.clock() + REVALIDATE_ERROR_TTL
                if current is None:
                    raise
                return served(current, stale=True, refreshing=False)
            self._error_until.pop(key, None)
            self.evict_valuations(cik=cik)
            return refreshed

        return decorate(await self.flight.run(key, load))

    async def _refresh(self, cik: str, cached: Cached | None) -> dict:
        if cached is not None and cached.value.get("financials_version") == FINANCIALS_VERSION:
            pending = await asyncio.to_thread(
                self.repo.get, "facts_pending", cik, ttl=FACTS_RETRY_TTL, now=self.clock()
            )
            if pending is not None and pending.fresh:
                return served(cached, stale=True)
        submissions = await self._submissions(cik)
        filings = submissions["all_filings"]
        accessions = financial_accessions(filings)
        foreign = foreign_issuer(filings)
        stored = False
        if (
            cached is not None
            and cached.value.get("financials_version", 0) >= 7
            and cached.value.get("filing_accessions") == accessions
        ):
            stored = await asyncio.to_thread(self.repo.exists, "companyfacts", cik)
        if (
            cached is not None
            and stored
            and cached.value["foreign_issuer"] == foreign
            and cached.value.get("financials_version") == FINANCIALS_VERSION
        ):
            normalized = cached.value["financials"]
        else:
            raw_facts = await self._facts(cik, stored=stored)
            missing = missing_filings(raw_facts, filings)
            facts = raw_facts
            recovered = set()
            if missing:
                instances = []
                for filing in missing:
                    instance = await self._instance(cik, filing)
                    if instance:
                        recovered.add(filing["accessionNumber"])
                        instances.append(instance)
                if instances:

                    def merge_all() -> dict:
                        merged = deepcopy(raw_facts)
                        for item in instances:
                            merge_instance(merged, item)
                        return merged

                    facts = await asyncio.to_thread(merge_all)
            if not stored:
                known = set(cached.value.get("filing_accessions", [])) if cached else set()
                expected = next(
                    (
                        row["accessionNumber"]
                        for row in filings
                        if row.get("form") in ANNUAL_FORMS | {"10-Q"}
                        and row["accessionNumber"] not in known
                    ),
                    None,
                )
                if (
                    cached is not None
                    and expected
                    and expected not in recovered
                    and not any(
                        fact.get("accn") == expected
                        for taxonomy in raw_facts.get("facts", {}).values()
                        for concept in taxonomy.values()
                        for values in concept.get("units", {}).values()
                        for fact in values
                    )
                ):
                    await asyncio.to_thread(
                        self.repo.put, "facts_pending", cik, True, "SEC", now=self.clock()
                    )
                    return served(cached, stale=True)
                now = self.clock()
                await asyncio.to_thread(self.repo.save_facts, cik, raw_facts, now=now)
                await asyncio.to_thread(
                    self.repo.put, "companyfacts", cik, raw_facts, "SEC", now=now
                )
            normalized = await asyncio.to_thread(
                financials,
                facts,
                foreign,
                fiscal_year_end=submissions.get("fiscalYearEnd") or "",
                sic=submissions.get("sic"),
            )
        now = self.clock()
        result = {
            "cik": cik,
            "name": submissions.get("name"),
            "sic": submissions.get("sic"),
            "sic_description": submissions.get("sicDescription"),
            "fiscal_year_end": submissions.get("fiscalYearEnd"),
            "foreign_issuer": foreign,
            "source": "SEC",
            "filing_accessions": accessions,
            "filings": filings,
            "financials": normalized,
            "financials_version": FINANCIALS_VERSION,
        }
        await asyncio.to_thread(self.repo.put, "company", cik, result, "SEC", now=now)
        return {**result, "fetched_at": now, "stale": False, "refreshing": False}

    async def _submissions(self, cik: str) -> dict:
        data = await self.sec.submissions(cik)
        return await expand_filings(data, self._submission_page)

    async def _submission_page(self, name: str) -> dict:
        # Older submission pages never change, so each is fetched once.
        cached = await asyncio.to_thread(self.repo.get, "submission_page", name)
        if cached is not None:
            return cached.value
        page = await self.sec.submission_page(name)
        await asyncio.to_thread(
            self.repo.put, "submission_page", name, page, "SEC", now=self.clock()
        )
        return page

    async def _filing_document(self, kind: str, url: str) -> str:
        async def load() -> str:
            cached = await asyncio.to_thread(self.repo.get, kind, url)
            if cached is not None:
                return cached.value
            try:
                xml = (await self.sec.get(url)).text
            except SecError as error:
                if error.status != 404:
                    raise
                xml = ""
            await asyncio.to_thread(self.repo.put, kind, url, xml, "SEC", now=self.clock())
            return xml

        return await self.flight.run(url, load)

    async def _instance_documents(
        self, cik: str, filing: dict, *, labels: bool = False, presentation: bool = False
    ) -> tuple[str, str | None, str | None]:
        if filing.get("isXBRL") != 1:
            return "", None, None
        directory = archive_dir(cik, filing["accessionNumber"])
        index_url = f"{directory}/index.json"

        async def load_index() -> dict:
            cached = await asyncio.to_thread(self.repo.get, "filing_index", index_url)
            if cached is not None:
                return cached.value
            try:
                index = await self.sec.json(index_url)
            except SecError as error:
                if error.status != 404:
                    raise
                index = {}
            await asyncio.to_thread(
                self.repo.put, "filing_index", index_url, index, "SEC", now=self.clock()
            )
            return index

        index = await self.flight.run(index_url, load_index)
        name = instance_name(index, filing.get("primaryDocument", ""), filing["form"])
        if name is None:
            return "", None, None
        xml = await self._filing_document("xbrl_instance", f"{directory}/{name}")

        async def linkbase(kind: str, suffix: str) -> str | None:
            expected = name.removesuffix("_htm.xml").removesuffix(".xml") + suffix
            names = [
                item["name"]
                for item in index.get("directory", {}).get("item", [])
                if item["name"].endswith(suffix)
                and "/" not in item["name"]
                and chr(92) not in item["name"]
            ]
            if expected in names:
                return await self._filing_document(kind, f"{directory}/{expected}")
            if len(names) == 1:
                return await self._filing_document(kind, f"{directory}/{names[0]}")
            return None

        label_xml = await linkbase("xbrl_label", "_lab.xml") if xml and labels else None
        presentation_xml = (
            await linkbase("xbrl_presentation", "_pre.xml") if xml and presentation else None
        )
        return xml, label_xml, presentation_xml

    async def _instance(self, cik: str, filing: dict) -> dict:
        xml, _, _ = await self._instance_documents(cik, filing)
        try:
            return await asyncio.to_thread(parse_instance, xml, filing) if xml else {}
        except ParseError as error:
            raise SecError(text.INVALID_XBRL_INSTANCE_FROM_THE_SEC) from error

    async def _facts(self, cik: str, *, stored: bool) -> dict:
        if stored:
            raw = await asyncio.to_thread(self.repo.get, "companyfacts", cik)
            if raw is not None:
                return raw.value
        return await self.sec.companyfacts(cik)
