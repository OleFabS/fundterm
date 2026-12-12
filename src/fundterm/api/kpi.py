import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from fundterm import text
from fundterm.api.company import service
from fundterm.kpi.extract import JOB_PROMPT_VERSION
from fundterm.kpi.propose import (
    MAX_KPI_ENTRIES,
    ProposalResult,
    normalize_unit,
    propose,
    segment_coverage,
)
from fundterm.llm.registry import build, unavailable_reason
from fundterm.services.company import CompanyService
from fundterm.services.kpi import DEFAULT_QUARTERS, Job, KpiService

router = APIRouter(prefix="/api/company/{ticker}/kpis")


def kpi_service(request: Request) -> KpiService:
    state = request.app.state
    company = service(request)
    if state.kpi_service is None:
        state.kpi_service = KpiService(company.repo, company.sec)
    return state.kpi_service


class KpiEntry(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit: str = ""


class KpiListUpdate(BaseModel):
    entries: list[KpiEntry] = Field(min_length=1)


class ExtractRequest(BaseModel):
    entries: list[KpiEntry] | None = None
    quarters: int = Field(default=DEFAULT_QUARTERS, ge=1, le=40)
    # A single KPI retries only that cell, not the whole quarter.
    only: list[str] = Field(default_factory=list)


def _check_entry_limit(entries: list[KpiEntry] | None) -> None:
    if entries is not None and len(entries) > MAX_KPI_ENTRIES:
        raise HTTPException(422, text.KPI_LIST_LIMIT.format(MAX_KPI_ENTRIES))


@router.get("")
async def kpi_view(ticker: str, request: Request) -> dict:
    """Current KPI list, stored values, and job progress. Never starts a run."""
    company = service(request)
    issuer = await company.company(ticker)
    cik = issuer["cik"]
    stored = await stored_kpi_values(company, cik)
    job = kpi_service(request).jobs.get(ticker)
    settings = request.app.state.config.read_llm()
    reason = unavailable_reason(settings, directory=request.app.state.directory)
    return {
        "ticker": issuer["ticker"],
        "cik": cik,
        "entries": (await stored_kpi_entries(company, cik)) or [],
        "values": stored,
        "job": job.status() if job else None,
        "llm_configured": reason is None,
        "llm_unavailable_reason": reason if settings.provider else None,
    }


async def stored_kpi_values(company: CompanyService, cik: str) -> list[dict]:
    values = await asyncio.to_thread(company.repo.kpi_values, cik)
    return [value for value in values if value["prompt_version"] == JOB_PROMPT_VERSION]


async def stored_kpi_entries(company: CompanyService, cik: str) -> list[dict] | None:
    return await asyncio.to_thread(company.repo.kpi_list, cik)


@router.post("/propose")
async def propose_list(ticker: str, request: Request) -> ProposalResult:
    """Let the model suggest a KPI list from the latest earnings document.

    Confirming the list is a separate POST; proposing alone stores nothing.
    """
    company = service(request)
    provider = build(
        request.app.state.config.read_llm(),
        directory=request.app.state.directory,
        oauth=request.app.state.chatgpt_oauth,
    )
    if provider is None:
        raise HTTPException(428, text.NO_LANGUAGE_MODEL_CONFIGURED)
    issuer = await company.company(ticker)
    cik = issuer["cik"]
    coverage = await segment_coverage(company, cik, issuer["filings"])
    return await propose(
        provider,
        company.sec,
        cik,
        issuer["name"],
        issuer["filings"],
        sic_description=issuer.get("sic_description"),
        xbrl_segments=coverage,
    )


@router.post("/list")
async def save_list(ticker: str, update: KpiListUpdate, request: Request) -> dict:
    """Store the confirmed KPI list. Extraction is a separate, explicit POST."""
    _check_entry_limit(update.entries)
    company = service(request)
    issuer = await company.company(ticker)
    entries = [entry.model_dump() for entry in update.entries]
    await asyncio.to_thread(company.repo.save_kpi_list, issuer["cik"], entries)
    return {"entries": entries}


@router.post("/extract")
async def start_extraction(ticker: str, body: ExtractRequest, request: Request) -> dict:
    """Start extraction in the background. The only route that calls the model."""
    _check_entry_limit(body.entries)
    company = service(request)
    provider = build(
        request.app.state.config.read_llm(),
        directory=request.app.state.directory,
        oauth=request.app.state.chatgpt_oauth,
    )
    if provider is None:
        raise HTTPException(428, text.NO_LANGUAGE_MODEL_CONFIGURED)
    issuer = await company.company(ticker)
    cik = issuer["cik"]
    entries = [entry.model_dump() for entry in body.entries] if body.entries else None
    if entries is None:
        entries = await asyncio.to_thread(company.repo.kpi_list, cik)
    if not entries:
        raise HTTPException(409, text.CONFIRM_THE_KPI_LIST_FIRST)
    kpis = [entry["name"] for entry in entries if not body.only or entry["name"] in body.only]
    if not kpis:
        raise HTTPException(422, text.NO_MATCHING_METRIC_IN_THE_KPI_LIST)
    service_ = kpi_service(request)
    job = Job(
        ticker=issuer["ticker"],
        cik=cik,
        kpis=kpis,
        periods=[],
        quarters=body.quarters,
        provider_name=provider.name,
        units={
            entry["name"]: unit
            for entry in entries
            if (unit := normalize_unit(entry.get("unit", "")))
        },
    )
    started = service_.start(job, provider, service_.run)
    return started.status()


@router.get("/document")
async def source_text(ticker: str, accession: str, request: Request) -> dict:
    """The normalized text of an extracted document, for the source viewer.

    Reading this never downloads or extracts: the text is served from the
    stored document, so a GET cannot trigger a model call.
    """
    company = service(request)
    issuer = await company.company(ticker)
    documents = await asyncio.to_thread(company.repo.kpi_documents, issuer["cik"])
    document = documents.get(accession)
    if document is None:
        raise HTTPException(404, text.DOCUMENT_IS_NOT_STORED)
    return {"text": document["text"]}
