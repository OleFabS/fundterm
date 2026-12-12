import asyncio
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request

from fundterm import text
from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecClient, SecError
from fundterm.providers.sec.tickers import normalize_ticker
from fundterm.services.company import CompanyService
from fundterm.services.company_ratios import Cadence, company_ratios, daily_ratios
from fundterm.services.evidence import locate_evidence
from fundterm.services.financials import with_quarterly
from fundterm.services.market import ANALYST_TTL, PRICE_TTL
from fundterm.services.news import news
from fundterm.services.ownership import company_ownership
from fundterm.services.segments import company_segments
from fundterm.services.valuation import VALUATIONS

router = APIRouter(prefix="/api")


def freshness(result: dict) -> dict:
    return {
        "stale": result["stale"],
        "fetched_at": result["fetched_at"],
        "refreshing": bool(result.get("refreshing", False)),
    }


def service(request: Request) -> CompanyService:
    state = request.app.state
    if state.config.read() is None:
        raise HTTPException(428, text.SET_UP_SEC_ACCESS_FIRST)
    if state.company_service is None:
        state.company_service = CompanyService(
            Repository(state.directory / "fundterm.duckdb"), SecClient(state.config.read)
        )
    return state.company_service


@router.get("/search")
async def search_companies(
    request: Request, q: str = Query(min_length=1, max_length=200)
) -> list[dict]:
    return await service(request).search(q)


@router.get("/company/{ticker}")
async def company(ticker: str, request: Request) -> dict:
    result = await service(request).company(ticker)
    return {
        key: value
        for key, value in result.items()
        if key not in {"filings", "financials", "filing_accessions"}
    }


@router.get("/company/{ticker}/financials")
async def company_financials(ticker: str, request: Request) -> dict:
    provider = service(request)
    return text.display_payload(await financial_data(provider, await provider.company(ticker)))


async def financial_data(provider: CompanyService, result: dict) -> dict:
    sec = result["financials"]
    if not result["foreign_issuer"]:
        return {**sec, **freshness(result)}

    async def fetch() -> dict:
        return {"values": await provider.quarterly.quarterly(result["ticker"])}

    try:
        quarterly = await provider.market.load(
            "quarterly_statements_v1", result["ticker"], "Yahoo", ANALYST_TTL, fetch
        )
    except ProviderError:
        return {
            **sec,
            **freshness(result),
            "quarterly_note": text.QUARTERLY_DATA_FROM_YAHOO_IS_UNAVAILABLE,
        }
    return {
        **with_quarterly(
            sec, quarterly, result.get("fiscal_year_end") or "", sic=result.get("sic")
        ),
        **freshness(result),
        "refreshing": bool(result.get("refreshing")) or bool(quarterly.get("refreshing")),
    }


@router.get("/company/{ticker}/ratios")
async def ratios(ticker: str, request: Request, cadence: Cadence = "annual") -> dict:
    return await company_ratios(service(request), ticker, cadence)


@router.get("/company/{ticker}/ratios/overview")
async def ratio_overview(ticker: str, request: Request) -> dict:
    return await company_ratios(service(request), ticker, "ltm", overview=True)


@router.get("/company/{ticker}/ratios/daily")
async def ratio_daily(ticker: str, request: Request, key: str, start: date | None = None) -> dict:
    if key not in VALUATIONS:
        raise HTTPException(422, text.UNKNOWN_HISTORICAL_MULTIPLE)
    return await daily_ratios(service(request), ticker, key, start)


@router.get("/company/{ticker}/segments")
async def segments(ticker: str, request: Request) -> dict:
    return text.display_payload(await company_segments(service(request), ticker), segments=True)


@router.get("/company/{ticker}/filings")
async def company_filings(ticker: str, request: Request) -> dict:
    result = await service(request).company(ticker)
    return {"filings": result["filings"], **freshness(result)}


@router.get("/company/{ticker}/evidence")
async def filing_evidence(
    ticker: str,
    accession: str,
    request: Request,
    quote: str | None = None,
    tag: str | None = None,
    value: float | None = None,
    label: str | None = None,
) -> dict:
    """Locate and highlight a reported value or quote in the original SEC HTML filing."""
    company = service(request)
    issuer = await company.company(ticker)
    cik = issuer["cik"]
    clean_accession = accession.strip()
    if not clean_accession:
        raise HTTPException(422, text.DOCUMENT_IS_NOT_STORED)

    kpi_docs = await asyncio.to_thread(company.repo.kpi_documents, cik)
    kpi_doc = kpi_docs.get(clean_accession)
    normalized_text = kpi_doc["text"] if isinstance(kpi_doc, dict) else None

    cache_key = f"{cik}:{clean_accession}"
    cached = await asyncio.to_thread(company.repo.get, "filing_html", cache_key)
    raw_html: str | None = None
    doc_url: str | None = None
    if cached is not None and isinstance(cached.value, dict):
        raw_html = cached.value.get("html")
        doc_url = cached.value.get("url")

    if not doc_url and isinstance(kpi_doc, dict):
        doc_url = kpi_doc.get("url")
    if not doc_url:
        for filing in issuer.get("filings", []):
            if filing.get("accessionNumber") == clean_accession and filing.get("url"):
                doc_url = filing["url"]
                break

    if raw_html is None:
        if not doc_url:
            raise HTTPException(404, text.DOCUMENT_IS_NOT_STORED)
        response = await company.sec.get(doc_url)
        raw_html = response.text
        await asyncio.to_thread(
            company.repo.put, "filing_html", cache_key, {"html": raw_html, "url": doc_url}, "SEC"
        )

    evidence = await asyncio.to_thread(
        locate_evidence, raw_html, quote=quote, tag=tag, value=value, label=label
    )
    return {
        "accession": clean_accession,
        "url": doc_url,
        "matched": evidence.matched,
        "match_kind": evidence.match_kind,
        "excerpt_html": evidence.excerpt_html,
        "text": normalized_text,
    }


@router.get("/company/{ticker}/prices")
async def company_prices(ticker: str, request: Request) -> dict:
    provider = service(request)
    ticker = normalize_ticker(ticker)
    try:
        return await provider.market.load(
            "prices_max", ticker, "Yahoo", PRICE_TTL, lambda: provider.prices.prices(ticker)
        )
    except ProviderError as error:
        raise HTTPException(503, str(error)) from error


@router.get("/company/{ticker}/analysts")
async def company_analysts(ticker: str, request: Request) -> dict:
    provider = service(request)
    ticker = normalize_ticker(ticker)
    try:
        return await provider.market.load(
            "analysts", ticker, "Yahoo", ANALYST_TTL, lambda: provider.analysts.analysts(ticker)
        )
    except ProviderError as error:
        raise HTTPException(503, str(error)) from error


@router.get("/company/{ticker}/ownership")
async def ownership(ticker: str, request: Request) -> dict:
    return await company_ownership(service(request), ticker)


@router.post("/company/{ticker}/refresh")
async def refresh_company(ticker: str, request: Request) -> dict:
    provider = service(request)
    canonical = normalize_ticker(ticker)
    match = await provider.exact_match(canonical)
    cik = match["cik"]
    await asyncio.to_thread(provider.repo.invalidate_company, cik, canonical)
    provider.clear_revalidate_errors(cik, canonical)
    provider.evict_valuations(cik=cik, ticker=canonical)
    return {"ok": True}


@router.get("/company/{ticker}/news")
async def company_news(ticker: str, request: Request) -> dict:
    provider = service(request)
    ticker = normalize_ticker(ticker)
    try:
        company = (await provider.exact_match(ticker))["name"]
    except SecError as error:
        if error.status == 404:
            raise
        company = ticker
    try:
        return await news(provider.market, provider.news, ticker, company)
    except ProviderError as error:
        raise HTTPException(503, str(error)) from error
