"""KPI extraction runs in the background and its progress is queried.

A run survives a single failed document or KPI: whatever verified stays stored,
and the tab shows per-cell status. Nothing here is triggered by a GET request.
"""

import asyncio
import logging
import math
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field

from fundterm import text
from fundterm.db.repo import Repository
from fundterm.kpi.documents import (
    Source,
    Unsupported,
    choose_document,
    classify_6k,
    document_period,
    earnings_filings,
    fetch_document,
    fiscal_quarter,
    fiscal_year_end_period,
    quarter_end_of,
)
from fundterm.kpi.extract import JOB_BATCH_SIZE, JOB_PROMPT_VERSION, extract, job_spans
from fundterm.kpi.text import Document
from fundterm.kpi.verify import UNCONFIRMED, verify
from fundterm.llm.base import LlmProvider
from fundterm.providers.sec.client import SecClient, SecError

logger = logging.getLogger(__name__)

DEFAULT_QUARTERS = 8

# Parallel model requests per KPI batch. Hosted models answer several at once;
# free OpenRouter models are rate-limited and a local server queues requests,
# where overlap only risks timeouts.
REMOTE_CONCURRENCY = 6
FREE_CONCURRENCY = 2
LOCAL_CONCURRENCY = 1


def call_concurrency(provider: LlmProvider) -> int:
    base_url = getattr(provider, "base_url", "") or ""
    host = base_url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
    if host in {"127.0.0.1", "localhost"}:
        return LOCAL_CONCURRENCY
    if str(getattr(provider, "model", "")).endswith(":free"):
        return FREE_CONCURRENCY
    return REMOTE_CONCURRENCY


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
    quarters: int = 0
    filing: Source | None = None
    period: str | None = None
    units: dict[str, str] = field(default_factory=dict)

    def call_finished(self) -> None:
        self.done += 1

    def status(self) -> dict:
        return {
            "ticker": self.ticker,
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "errors": self.errors,
            "filing": (
                {"form": self.filing.form, "accession": self.filing.accession}
                if self.filing
                else None
            ),
            "period": self.period,
        }


@dataclass(frozen=True)
class PlannedDocument:
    source: Source
    document: Document
    period: str
    label: str
    column: str
    end: str
    spans: list[tuple[int, int]]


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
        cached = await asyncio.to_thread(self.repo.get, "company", job.cik)
        company = cached.value if cached else {}
        requested = set(job.periods)
        count = job.quarters or len(requested)
        if not count:
            return
        primary, fallbacks = await self._plan(job, company, requested, count)
        job.total = math.ceil(len(job.kpis) / JOB_BATCH_SIZE) * sum(
            len(item.spans) for item in (*primary.values(), *fallbacks.values())
        )
        for period, item in primary.items():
            absent = await self._extract_period(
                job,
                provider,
                item.source,
                item.document,
                period,
                item.label,
                item.column,
                item.end,
                spans=item.spans,
            )
            if absent and (fallback := fallbacks.get(period)):
                await self._extract_period(
                    job,
                    provider,
                    fallback.source,
                    fallback.document,
                    period,
                    fallback.label,
                    fallback.column,
                    fallback.end,
                    absent,
                    fallback=True,
                    spans=fallback.spans,
                )
        job.total = job.done

    async def _plan(
        self, job: Job, company: dict, requested: set[str], count: int
    ) -> tuple[dict[str, PlannedDocument], dict[str, PlannedDocument]]:
        financial_rows = company.get("financials", {}).get("values", [])
        fiscal_ends = {
            row["end"]: f"{row['fiscal_year']}-Q{row['fiscal_quarter']}"
            for row in financial_rows
            if row.get("period") == "quarter"
            and row.get("end")
            and row.get("fiscal_year")
            and row.get("fiscal_quarter")
        }
        annual_dates = {
            row["reportDate"]
            for row in company.get("filings", [])
            if row.get("form") == "10-K" and row.get("reportDate")
        }
        fiscal_year_end = company.get("fiscal_year_end") or ""
        primary: dict[str, PlannedDocument] = {}
        fallbacks: dict[str, PlannedDocument] = {}
        fallback_ends: dict[str, str] = {}
        filings = earnings_filings(company.get("filings", []), limit=count * 3, prefer_results=True)
        for filing in filings:
            periodic = filing.base_form in {"10-Q", "10-K"}
            if len(primary) == count:
                if not fallback_ends:
                    break
                if not periodic or not any(
                    not end or end == filing.report_date for end in fallback_ends.values()
                ):
                    continue
            try:
                documents = await self.sec.filing_documents(job.cik, filing.accession)
                source = choose_document(filing, documents)
                if isinstance(source, Unsupported):
                    job.errors.append(f"{filing.accession}: {source.reason}")
                    continue
                document = await fetch_document(self.sec, source)
            except SecError as error:
                job.errors.append(f"{filing.accession}: {error}")
                continue
            if filing.base_form == "6-K" and classify_6k(document.text) == "not_results":
                continue
            label, column, end = document_period(document)
            if periodic and filing.report_date:
                end = filing.report_date
            period = fiscal_ends.get(end)
            reported_period = fiscal_quarter(label) or label
            explicit_label = reported_period and (not column or fiscal_quarter(column))
            if explicit_label and period and reported_period != period:
                job.errors.append(
                    text.PERIOD_MISMATCH.format(filing.accession, reported_period, period, end)
                )
                continue
            if filing.base_form == "10-K":
                period = fiscal_year_end_period(end, fiscal_year_end, annual_dates)
                if not period:
                    years = {
                        row["fiscal_year"]
                        for row in financial_rows
                        if row.get("end") == end
                        and (row.get("period") == "annual" or row.get("fiscal_quarter") == 4)
                        and row.get("fiscal_year")
                    }
                    if len(years) == 1:
                        period = f"{years.pop()}-Q4"
            else:
                period = period or reported_period
            if not period and filing.base_form == "10-Q" and end:
                period = quarter_end_of(end)
            if not period or (requested and period not in requested):
                continue
            if not end:
                end = next(
                    (
                        date
                        for date, fiscal_period in fiscal_ends.items()
                        if fiscal_period == period
                    ),
                    "",
                )
            spans = job_spans(document, filing.base_form)
            if not spans:
                if periodic:
                    job.errors.append(text.KPI_SECTION_UNAVAILABLE.format(filing.accession))
                continue
            item = PlannedDocument(source, document, period, label, column, end, spans)
            if period in primary:
                if periodic and period in fallback_ends and fallback_ends[period] in {"", end}:
                    fallbacks[period] = item
                    del fallback_ends[period]
            elif len(primary) < count:
                primary[period] = item
                if not periodic:
                    fallback_ends[period] = end
        for period in job.periods:
            if period not in primary:
                job.errors.append(text.EARNINGS_REPORT_UNAVAILABLE.format(period))
        if job.quarters and len(primary) < count:
            job.errors.append(text.KPI_HEADER_QUARTERS.format(len(primary), count))
        return primary, fallbacks

    async def _extract_period(
        self,
        job: Job,
        provider: LlmProvider,
        source: Source,
        document: Document,
        period: str,
        label: str,
        header_column: str,
        end: str,
        names: list[str] | None = None,
        *,
        fallback: bool = False,
        spans: list[tuple[int, int]] | None = None,
    ) -> list[str]:
        await asyncio.to_thread(
            self.repo.put,
            "kpi_document",
            f"{job.cik}:{source.accession}",
            {"text": document.text, "url": source.url, "period": period, "period_end": end},
            "SEC",
        )
        job.filing = source
        job.period = period
        answers = await extract(
            provider,
            document,
            job.kpis if names is None else names,
            label or period,
            spans=spans,
            on_call=job.call_finished,
            batch_size=JOB_BATCH_SIZE,
            scan_all=not fallback,
            concurrency=call_concurrency(provider),
        )
        now = time.time()
        absent = []
        for answer in answers:
            if fallback and not answer.found:
                continue
            if not answer.found:
                # A provider failure is not "not reported": the plan requires
                # the cell to be marked failed and retried, never stored as an
                # absent figure.
                if answer.error:
                    job.errors.append(f"{period} · {answer.name}: {answer.error}")
                    await asyncio.to_thread(
                        self.repo.save_kpi,
                        job.cik,
                        answer.name,
                        period,
                        None,
                        answer.unit,
                        "fehlgeschlagen",
                        source.accession,
                        "",
                        None,
                        None,
                        job.provider_name,
                        JOB_PROMPT_VERSION,
                        now,
                    )
                    continue
                absent.append(answer.name)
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
                    JOB_PROMPT_VERSION,
                    now,
                )
                continue
            if answer.value is None:
                job.errors.append(text.KPI_MODEL_VALUE_MISSING.format(period, answer.name))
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
                    JOB_PROMPT_VERSION,
                    now,
                )
                continue
            evidence = verify(
                document,
                kpi_name=answer.name,
                row_label=answer.row or (answer.name if not answer.quote else ""),
                quote=answer.quote,
                unit=answer.unit,
                expected_unit=job.units.get(answer.name),
                value=answer.value or 0.0,
                period=period,
                period_end=end,
                require_quarterly_prose=source.form == "10-K",
                resolve_rounded_table=True,
                column=answer.column or header_column,
                xbrl_value=self._xbrl(job.cik, answer.name, period),
            )
            status = evidence.status if evidence.status == "bestaetigt" else UNCONFIRMED
            # The stored quote is the span the check accepted, not model text.
            quote = (
                document.text[evidence.quote_start : evidence.quote_end]
                if evidence.quote_start is not None and evidence.quote_end is not None
                else answer.quote or answer.row
            )
            await asyncio.to_thread(
                self.repo.save_kpi,
                job.cik,
                answer.name,
                period,
                evidence.table_value if evidence.table_value is not None else answer.base_value,
                answer.unit,
                status,
                source.accession,
                quote,
                evidence.quote_start,
                evidence.quote_end,
                job.provider_name,
                JOB_PROMPT_VERSION,
                now,
            )
            if evidence.status != "bestaetigt":
                job.errors.append(f"{period} · {answer.name}: {evidence.reason}")

        return absent

    def _xbrl(self, cik: str, name: str, period: str) -> float | None:
        """Revenue is cross-checked against the XBRL facts within 0.5 %.

        Other KPIs have no company-defined taxonomy tag, so no cross-check
        exists for them.
        """
        if name.casefold() not in {"revenue", "umsatz", "total revenue", "revenues"}:
            return None
        return self.repo.xbrl_value(cik, "revenue", period)
