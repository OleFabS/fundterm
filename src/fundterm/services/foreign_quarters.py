"""Yahoo quarter observations dated by the corresponding SEC earnings filing."""

import asyncio
import re
from collections.abc import Iterable
from datetime import date, timedelta
from math import isclose
from typing import TYPE_CHECKING

from fundterm import text
from fundterm.kpi.documents import (
    DATED_END,
    QUARTER_DURATION,
    YEAR,
    classify_6k,
    dated_end,
    document_period,
    fiscal_quarter,
    parse_index_rows,
    quarterly_year_end,
)
from fundterm.kpi.text import Cell, Document, Row, parse
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.filings import archive_dir
from fundterm.providers.sec.normalize import fiscal_period
from fundterm.services.market import ANALYST_TTL
from fundterm.services.ratios import Fact, report_currency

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
QUARTER_TOKEN = re.compile(
    r"(?:(?<![A-Z0-9])Q(?P<prefix>[1-4])\s*'?(?P<year>(?:19|20)?\d{2})"
    r"|(?<![A-Z0-9])(?P<suffix>[1-4])Q\s*'?(?P<short_year>(?:19|20)?\d{2}))",
    re.I,
)
NON_QUARTER_HEADER = re.compile(
    r"%|yoy|qoq|inc\.|dec\.|change|ytd|year[- ]to[- ]date|"
    r"six months|nine months|twelve months|full year",
    re.I,
)
REVENUE_LABEL = re.compile(
    r"^(?:net\s+sales|net\s+revenues?|total\s+(?:net\s+)?revenues?|revenues?)$", re.I
)
DILUTED_EPS_LABEL = re.compile(
    r"(?:diluted\s+(?:earnings|loss)\s+per\s+(?:ordinary\s+|common\s+)?share"
    r"|(?:earnings|loss)\s+per\s+diluted\s+(?:ordinary\s+|common\s+)?share"
    r"|diluted\s+eps)",
    re.I,
)
GENERIC_EPS_LABEL = re.compile(r"^(?:eps|earnings\s+per\s+(?:ordinary\s+|common\s+)?share)$", re.I)
ADR_OR_NON_DILUTED = re.compile(
    r"\b(?:adr|ads|basic|weighted|shares?\s+outstanding|shares?\s+used)\b", re.I
)
PROSE_DILUTED_EPS = re.compile(
    r"\bdiluted\s+(?:earnings|loss)\s+per\s+(?:ordinary\s+|common\s+)?share|\bdiluted\s+eps\b",
    re.I,
)
SCALE_WORDS = (
    (re.compile(r"\bbillions?\b", re.I), 1_000_000_000.0),
    (re.compile(r"\bmillions?\b", re.I), 1_000_000.0),
    (re.compile(r"\bthousands?\b", re.I), 1_000.0),
)
CURRENCY_PATTERNS: dict[str, re.Pattern[str]] = {
    "TWD": re.compile(r"(?:NT\$|\bNTD\b|\bTWD\b|New\s+Taiwan\s+Dollars?)", re.I),
    "USD": re.compile(r"(?:US\$|\bUSD\b|U\.?S\.?\s+dollars?|(?<![A-Z])\$)", re.I),
    "EUR": re.compile(r"(?:€|\bEUR\b|\beuros?\b)", re.I),
    "GBP": re.compile(r"(?:£|\bGBP\b|pounds?\s+sterling)", re.I),
    "JPY": re.compile(r"(?:¥|\bJPY\b|Japanese\s+yen)", re.I),
    "CNY": re.compile(r"(?:\bRMB\b|\bCNY\b|CN¥|Renminbi)", re.I),
    "HKD": re.compile(r"(?:HK\$|\bHKD\b)", re.I),
    "CAD": re.compile(r"(?:C\$|CA\$|\bCAD\b)", re.I),
    "CHF": re.compile(r"(?:\bCHF\b|Swiss\s+francs?)", re.I),
    "KRW": re.compile(r"(?:₩|\bKRW\b|Korean\s+won)", re.I),
    "BRL": re.compile(r"(?:R\$|\bBRL\b)", re.I),
    "INR": re.compile(r"(?:₹|\bINR\b|Rs\.)", re.I),
}
LEADING_CURRENCY = re.compile(r"^(?:NT\$|US\$|HK\$|CA\$|C\$|R\$|CN¥|Rs\.|[$€£¥₩₹])\s*")
TRAILING_FOOTNOTE = re.compile(r"(?:\(\d+\)|[a-z*])$")
PAREN_SUFFIX = re.compile(r"\s*\([^)]*\)\s*$")


def _currency_pattern(currency: str) -> re.Pattern[str]:
    return CURRENCY_PATTERNS.get(currency.upper()) or re.compile(
        rf"\b{re.escape(currency)}\b", re.I
    )


def _has_currency(snippet: str, currency: str) -> bool:
    return bool(_currency_pattern(currency).search(snippet))


def _has_other_currency(snippet: str, currency: str) -> bool:
    code = currency.upper()
    return any(
        other != code and pattern.search(snippet) for other, pattern in CURRENCY_PATTERNS.items()
    )


def _table_unit(document: Document, table_id: int, currency: str) -> tuple[bool, float | None]:
    first = next((row for row in document.rows if row.table == table_id and row.cells), None)
    if first is None:
        return False, None
    start = first.cells[0].start
    prefix = document.text[max(0, start - 350) : start]
    unit_match = None
    for match in re.finditer(r"\(([^)]{1,140})\)", prefix):
        chunk = match.group(1)
        if re.search(r"unit|million|billion|thousand|except|in\s+", chunk, re.I):
            unit_match = chunk
    snippet = unit_match if unit_match is not None else prefix[-180:]
    currency_ok = _has_currency(snippet, currency) and not _has_other_currency(snippet, currency)
    scale = None
    for pattern, factor in SCALE_WORDS:
        if pattern.search(snippet):
            scale = factor
            break
    return currency_ok, scale


def _header_quarter(cell_text: str) -> str:
    match = QUARTER_TOKEN.search(cell_text)
    if not match:
        return ""
    year = int(match["year"] or match["short_year"])
    if year < 100:
        year += 2000
    quarter = match["prefix"] or match["suffix"]
    return f"{year}-Q{quarter}"


def _matching_column(document: Document, row: Row, end: str, fiscal_label: str) -> Cell | None:
    years = [cell for cell in row.cells if YEAR.fullmatch(cell.text)]
    matching = [
        cell
        for idx, cell in enumerate(years)
        if quarterly_year_end(document, row, years, idx) == end
    ]
    for cell in row.cells:
        if NON_QUARTER_HEADER.search(cell.text):
            continue
        if QUARTER_DURATION.search(cell.text) and dated_end(cell.text) == end:
            matching.append(cell)
        elif fiscal_label and _header_quarter(cell.text) == fiscal_label:
            matching.append(cell)
    return matching[0] if len(matching) == 1 else None


def _parse_number(raw: str) -> float | None:
    cleaned = LEADING_CURRENCY.sub("", raw.strip()).strip()
    cleaned = TRAILING_FOOTNOTE.sub("", cleaned).strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1].strip()
    cleaned = cleaned.replace(",", "")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", cleaned):
        return float(cleaned)
    return None


def _unique_value(values: list[float]) -> float | None:
    if not values:
        return None
    first = values[0]
    if all(isclose(val, first, rel_tol=1e-4, abs_tol=1e-4) for val in values[1:]):
        return first
    return None


def extract_quarter_metrics(
    html: str, end: str, fiscal_label: str, currency: str
) -> dict[str, float]:
    """Extract quarterly revenue and diluted EPS in reporting currency from a 6-K release."""
    if not currency:
        return {}
    document = parse(html)
    if not fiscal_label:
        doc_label, _, printed_end = document_period(document)
        if printed_end == end:
            fiscal_label = fiscal_quarter(doc_label) or doc_label
    prose_diluted = bool(PROSE_DILUTED_EPS.search(document.text))
    headers: dict[int, Cell] = {}
    units: dict[int, tuple[bool, float | None]] = {}
    revenues: list[float] = []
    explicit_eps: list[float] = []
    generic_eps: list[float] = []

    for row in document.rows:
        if row.table is None:
            continue
        matched = _matching_column(document, row, end, fiscal_label)
        if matched is not None and row.table not in headers:
            headers[row.table] = matched
            units[row.table] = _table_unit(document, row.table, currency)
            continue
        if row.table not in headers:
            continue
        populated = [cell for cell in row.cells if cell.text.strip()]
        if len(populated) < 2:
            continue
        raw_label = populated[0].text.strip()
        stripped_label = PAREN_SUFFIX.sub("", raw_label).strip()
        header = headers[row.table]
        currency_ok, scale = units[row.table]
        overlapping = [cell for cell in populated[1:] if cell.overlaps(header)]
        if len(overlapping) != 1:
            continue
        number = _parse_number(overlapping[0].text)
        if number is None:
            continue

        if REVENUE_LABEL.fullmatch(stripped_label):
            row_currency = _has_currency(raw_label, currency) or (
                currency_ok and not _has_other_currency(raw_label, currency)
            )
            if row_currency and scale is not None and number > 0:
                revenues.append(number * scale)
            continue

        if ADR_OR_NON_DILUTED.search(raw_label):
            continue
        is_explicit = bool(DILUTED_EPS_LABEL.search(raw_label))
        is_generic = bool(GENERIC_EPS_LABEL.fullmatch(stripped_label)) and prose_diluted
        if not (is_explicit or is_generic):
            continue
        label_has_currency = _has_currency(raw_label, currency)
        label_has_other = _has_other_currency(raw_label, currency)
        if label_has_other:
            continue
        if label_has_currency or currency_ok:
            (explicit_eps if is_explicit else generic_eps).append(number)

    result: dict[str, float] = {}
    if (rev := _unique_value(revenues)) is not None:
        result["revenue"] = rev
    if (eps := _unique_value(explicit_eps or generic_eps)) is not None:
        result["eps_diluted"] = eps
    return result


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


async def quarter_filing_match(
    service: "CompanyService",
    company: dict,
    end: str,
    fiscal_label: str,
) -> tuple[dict, str] | None:
    latest = (date.fromisoformat(end) + timedelta(days=93)).isoformat()

    async def read(kind: str, url: str) -> str:
        try:
            return await service._filing_document(kind, url) or ""
        except SecError:
            return ""

    async def matches(filing: dict) -> str:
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
                    return html
        return ""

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
    matched: tuple[dict, str] | None = None
    for filing in (item for item in candidates if item.get("reportDate") == end):
        if html := await matches(filing):
            matched = (filing, html)
            break
    for filing in (item for item in candidates if item.get("reportDate") != end):
        if matched and filing["filingDate"] >= matched[0]["filingDate"]:
            break
        if html := await matches(filing):
            return (filing, html)
    return matched


async def quarter_filing(
    service: "CompanyService",
    company: dict,
    end: str,
    fiscal_label: str,
) -> dict | None:
    matched = await quarter_filing_match(service, company, end, fiscal_label)
    return matched[0] if matched else None


async def date_quarter_rows(
    service: "CompanyService",
    company: dict,
    rows: list[Fact],
    sec_rows: Iterable[Fact],
    reporting: str = "",
) -> list[Fact]:
    sec_list = list(sec_rows)
    currency = reporting or report_currency(sec_list)
    if not currency:
        currency = next(
            (
                row["unit"]
                for row in rows
                if row.get("unit") and "/" not in row["unit"] and row["unit"] != "shares"
            ),
            "",
        )
    anchors = sorted(
        {
            (row["start"], row["end"])
            for row in sec_list
            if row["period"] == "annual" and row.get("start")
        }
    )
    present_by_end: dict[str, set[str]] = {}
    for row in rows:
        present_by_end.setdefault(row["end"], set()).add(row["metric"])

    async def available(end: str) -> tuple[str, dict, list[Fact]]:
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
        if not label and (company.get("fiscal_year_end") or "") == "1231":
            parsed_end = date.fromisoformat(end)
            if parsed_end.month in {3, 6, 9, 12}:
                label = f"{parsed_end.year}-Q{parsed_end.month // 3}"
        if matched := await quarter_filing_match(service, company, end, label):
            filing, html = matched
            meta = {
                "filed": filing["filingDate"],
                "accessions": [filing["accessionNumber"]],
                "availability": text.FORM_6_K_WITH_QUARTERLY_RESULTS_FILED,
            }
            extras: list[Fact] = []
            present = present_by_end.get(end, set())
            missing = {"revenue", "eps_diluted"} - present
            if missing and currency:
                extracted = await asyncio.to_thread(
                    extract_quarter_metrics, html, end, label, currency
                )
                for metric in sorted(missing):
                    if metric not in extracted:
                        continue
                    extras.append(
                        {
                            "metric": metric,
                            "statement": "income",
                            "period": "quarter",
                            "end": end,
                            "value": extracted[metric],
                            "unit": currency if metric == "revenue" else f"{currency}/shares",
                            "source": "SEC · Form 6-K",
                            **meta,
                        }
                    )
            return end, meta, extras
        return (
            end,
            {
                "filed": (date.fromisoformat(end) + timedelta(days=60)).isoformat(),
                "availability": text.NO_MATCHING_FORM_6_K_FOUND_PERIOD_END_PLUS_60_DAYS,
            },
            [],
        )

    results = await asyncio.gather(
        *(available(end) for end in sorted({row["end"] for row in rows}))
    )
    dates = {end: meta for end, meta, _ in results}
    extras = [fact for _, _, facts in results for fact in facts]
    return [*(({**row, **dates[row["end"]]}) for row in rows), *extras]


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
