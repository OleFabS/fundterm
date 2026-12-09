"""Yahoo quarter observations dated by the corresponding SEC earnings filing."""

import asyncio
import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from fundterm import text
from fundterm.kpi.documents import (
    DATED_END,
    classify_6k,
    dated_end,
    document_period,
    fiscal_quarter,
    parse_index_rows,
)
from fundterm.kpi.text import parse
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.filings import archive_dir
from fundterm.providers.sec.normalize import fiscal_period
from fundterm.services.market import ANALYST_TTL
from fundterm.services.ratios import Fact

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

QUARTER_END = re.compile(rf"\bquarter\s+ended\s+{DATED_END.pattern}", re.IGNORECASE)
BALANCE = re.compile(
    r"\b(?:consolidated balance sheets?|consolidated statements? of financial position)\b", re.I
)
INCOME = re.compile(
    r"\b(?:consolidated statements? of (?:comprehensive )?income|net income|earnings per share)\b",
    re.I,
)


def matching_results(html: str, end: str, fiscal_label: str) -> bool:
    document = parse(html)
    classification = classify_6k(document.text)
    if classification == "not_results":
        return False
    label, _, printed_end = document_period(document)
    if classification == "results":
        exact = QUARTER_END.search(document.text[:2500])
        printed_end = dated_end(exact.group()) if exact else printed_end
        return (
            printed_end == end
            if printed_end
            else bool(
                fiscal_label and (label == fiscal_label or fiscal_quarter(label) == fiscal_label)
            )
        )
    # Some 6-K exhibits open with the full accounting statements, without a press release.
    return printed_end == end and bool(
        BALANCE.search(document.text) and INCOME.search(document.text)
    )


async def quarter_filing(
    service: "CompanyService",
    company: dict,
    end: str,
    fiscal_label: str,
) -> dict | None:
    latest = (date.fromisoformat(end) + timedelta(days=93)).isoformat()

    async def read(kind: str, url: str) -> str:
        try:
            return await service._filing_document(kind, url) or ""
        except SecError:
            return ""

    async def matches(filing: dict) -> bool:
        accession = filing["accessionNumber"]
        directory = archive_dir(company["cik"], accession)
        primary = f"{directory}/{filing['primaryDocument']}"
        index = await read("filing_index_html", f"{directory}/{accession}-index.html")
        exhibits = [
            doc["url"]
            for doc in parse_index_rows(index)
            if doc["type"].upper().startswith("EX-99")
            and doc["url"].lower().endswith((".htm", ".html"))
        ]
        for url in dict.fromkeys([*exhibits, primary]):
            html = await read("quarter_earnings_html", url)
            if html:
                match: bool = await asyncio.to_thread(matching_results, html, end, fiscal_label)
                if match:
                    return True
        return False

    candidates = sorted(
        (
            item
            for item in company["filings"]
            if item.get("form", "").removesuffix("/A") == "6-K"
            and item.get("primaryDocument")
            and end <= item["filingDate"]
            and (item.get("reportDate") == end or item["filingDate"] <= latest)
            and (item.get("reportDate") or end) >= end
        ),
        key=lambda item: (item["filingDate"], item["accessionNumber"]),
    )
    # Scan likely period-matched filings first. A press release can instead use its
    # own release date in submissions, so check earlier candidates before settling.
    matched = None
    for filing in (item for item in candidates if item.get("reportDate") == end):
        if await matches(filing):
            matched = filing
            break
    for filing in (item for item in candidates if item.get("reportDate") != end):
        if matched and filing["filingDate"] >= matched["filingDate"]:
            break
        if await matches(filing):
            return filing
    return matched


async def date_quarter_rows(
    service: "CompanyService",
    company: dict,
    rows: list[Fact],
    sec_rows: Iterable[Fact],
) -> list[Fact]:
    anchors = sorted(
        {
            (row["start"], row["end"])
            for row in sec_rows
            if row["period"] == "annual" and row.get("start")
        }
    )

    async def available(end: str) -> tuple[str, dict]:
        year, quarter, _ = fiscal_period(
            {
                "start": (date.fromisoformat(end) - timedelta(days=90)).isoformat(),
                "end": end,
                "period": "quarter",
            },
            anchors,
            company.get("fiscal_year_end") or "",
        )
        label = f"{year}-Q{quarter}" if year and quarter else ""
        if filing := await quarter_filing(service, company, end, label):
            return end, {
                "filed": filing["filingDate"],
                "accessions": [filing["accessionNumber"]],
                "availability": text.FORM_6_K_WITH_QUARTERLY_RESULTS_FILED,
            }
        return end, {
            "filed": (date.fromisoformat(end) + timedelta(days=60)).isoformat(),
            "availability": text.NO_MATCHING_FORM_6_K_FOUND_PERIOD_END_PLUS_60_DAYS,
        }

    dates = dict(
        await asyncio.gather(*(available(end) for end in sorted({row["end"] for row in rows})))
    )
    return [{**row, **dates[row["end"]]} for row in rows]


async def yahoo_quarter_rows(service: "CompanyService", company: dict) -> list[Fact]:
    ticker = company["ticker"]

    async def fetch() -> dict:
        provider = service.quarterly
        load = getattr(provider, "quarterly_ratios", provider.quarterly)
        return {"values": await load(ticker)}

    try:
        cached = await service.market.load(
            "quarterly_ratios_v2", ticker, "Yahoo", ANALYST_TTL, fetch
        )
    except ProviderError:
        return []
    return [
        {**row, "period": "instant"} if row["statement"] == "balance" else row
        for row in cached["values"]
    ]
