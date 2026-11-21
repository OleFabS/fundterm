"""KPI extraction runs in the background and its progress is queried.

A run survives a single failed document or KPI: whatever verified stays stored,
and the tab shows per-cell status. Nothing here is triggered by a GET request.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field

from fundterm.db.repo import Repository
from fundterm.kpi.documents import (
    Filing,
    Source,
    Unsupported,
    choose_document,
    classify_6k,
    earnings_filings,
    fetch_document,
    period_label,
    quarter_of,
)
from fundterm.kpi.extract import PROMPT_VERSION, extract
from fundterm.kpi.verify import UNCONFIRMED, verify
from fundterm.llm.base import LlmProvider
from fundterm.providers.sec.client import SecClient, SecError

logger = logging.getLogger(__name__)

DEFAULT_QUARTERS = 8


@dataclass
class Job:
    ticker: str
    cik: str
    kpis: list[str]
    periods: list[str]
    provider_name: str
    state: str = "laeuft"
    done: int = 0
    total: int = 0
    errors: list[str] = field(default_factory=list)

    def status(self) -> dict:
        return {
            "ticker": self.ticker,
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "errors": self.errors,
        }


class KpiService:
    def __init__(self, repo: Repository, sec: SecClient) -> None:
        self.repo = repo
        self.sec = sec
        self.jobs: dict[str, Job] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def start(
        self,
        job: Job,
        provider: LlmProvider,
        run: Callable[[Job, LlmProvider], Coroutine[object, object, None]],
    ) -> Job:
        existing = self._tasks.get(job.ticker)
        if existing is not None and not existing.done():
            return self.jobs[job.ticker]
        self.jobs[job.ticker] = job
        self._tasks[job.ticker] = asyncio.create_task(run(job, provider))
        return job

    async def run(self, job: Job, provider: LlmProvider) -> None:
        try:
            await self._run(job, provider)
            job.state = "fertig"
        except asyncio.CancelledError:
            job.state = "abgebrochen"
            raise
        except Exception as error:  # the job must always end in a visible state
            logger.exception("KPI extraction failed")
            job.errors.append(str(error))
            job.state = "fehlgeschlagen"

    async def _run(self, job: Job, provider: LlmProvider) -> None:
        filings = await self._filings(job.cik)
        for period in job.periods:
            filing = _filing_for(filings, period)
            if filing is None:
                job.errors.append(f"Kein Ergebnisbericht für {period}.")
                job.total += len(job.kpis)
                continue
            try:
                documents = await self.sec.filing_documents(job.cik, filing.accession)
            except SecError as error:
                job.errors.append(f"{period}: {error}")
                job.total += len(job.kpis)
                continue
            source = choose_document(filing, documents)
            if isinstance(source, Unsupported):
                job.errors.append(f"{period}: {source.reason}")
                job.total += len(job.kpis)
                continue
            await self._extract_period(job, provider, filing, source, period)

    async def _extract_period(
        self,
        job: Job,
        provider: LlmProvider,
        filing: Filing,
        source: Source,
        period: str,
    ) -> None:
        try:
            document = await fetch_document(self.sec, source)
        except SecError as error:
            job.errors.append(f"{period}: {error}")
            job.total += len(job.kpis)
            return
        await asyncio.to_thread(
            self.repo.put,
            "kpi_document",
            f"{job.cik}:{source.accession}",
            {"text": document.text, "url": source.url},
            "SEC",
        )
        if filing.base_form == "6-K" and classify_6k(document.text) == "not_results":
            job.errors.append(f"{period}: Das 6-K ist keine Ergebnis-Mitteilung.")
            job.total += len(job.kpis)
            return
        # The document's own header says which quarter this is; a calendar rule
        # on the filing date fails for a January fiscal year.
        label, header_column = period_label(document)
        answers = await extract(provider, document, job.kpis, label or period)
        now = time.time()
        for answer in answers:
            job.done += 1
            job.total += 1
            if not answer.found:
                await asyncio.to_thread(
                    self.repo.save_kpi,
                    job.cik,
                    answer.name,
                    period,
                    None,
                    "",
                    "nicht_berichtet",
                    source.accession,
                    "",
                    None,
                    None,
                    job.provider_name,
                    PROMPT_VERSION,
                    now,
                )
                continue
            if answer.value is None:
                job.errors.append(f"{period} · {answer.name}: Das Modell nannte keinen Wert.")
                await asyncio.to_thread(
                    self.repo.save_kpi,
                    job.cik,
                    answer.name,
                    period,
                    None,
                    answer.unit,
                    UNCONFIRMED,
                    source.accession,
                    answer.row,
                    None,
                    None,
                    job.provider_name,
                    PROMPT_VERSION,
                    now,
                )
                continue
            evidence = verify(
                document,
                row_label=answer.row or answer.name,
                value=answer.value or 0.0,
                period=label or period,
                column=answer.column or header_column,
                xbrl_value=self._xbrl(job.cik, answer.name, period),
            )
            status = evidence.status if evidence.status == "bestaetigt" else UNCONFIRMED
            # The stored quote is the span the check accepted, not model text.
            quote = (
                document.text[evidence.quote_start : evidence.quote_end]
                if evidence.quote_start is not None and evidence.quote_end is not None
                else answer.row
            )
            await asyncio.to_thread(
                self.repo.save_kpi,
                job.cik,
                answer.name,
                period,
                answer.value,
                answer.unit,
                status,
                source.accession,
                quote,
                evidence.quote_start,
                evidence.quote_end,
                job.provider_name,
                PROMPT_VERSION,
                now,
            )
            if evidence.status != "bestaetigt":
                job.errors.append(f"{period} · {answer.name}: {evidence.reason}")

    async def _filings(self, cik: str) -> list:
        cached = await asyncio.to_thread(self.repo.get, "company", cik)
        if cached is None:
            return []
        job = next((item for item in self.jobs.values() if item.cik == cik), None)
        limit = max(len(job.periods), DEFAULT_QUARTERS) if job else DEFAULT_QUARTERS
        return earnings_filings(cached.value.get("filings", []), limit=limit)

    def _xbrl(self, cik: str, name: str, period: str) -> float | None:
        """Revenue is cross-checked against the XBRL facts within 0.5 %.

        Other KPIs have no company-defined taxonomy tag, so no cross-check
        exists for them.
        """
        if name.casefold() not in {"revenue", "umsatz", "total revenue", "revenues"}:
            return None
        return self.repo.xbrl_value(cik, "revenue", period)


def _filing_for(filings: list[Filing], period: str) -> Filing | None:
    """The filing that reports `period`, by calendar quarter of its filing date."""
    return next((item for item in filings if quarter_of(item.filed) == period), None)
