"""Reported next-four-quarter denominators for realized forward valuation."""

import asyncio
import re
from bisect import bisect_right
from datetime import date

from fundterm.kpi.documents import (
    QUARTER_DURATION,
    YEAR,
    Source,
    choose_document,
    dated_end,
    earnings_filings,
    quarterly_year_end,
)
from fundterm.kpi.text import parse
from fundterm.providers.sec.client import SecError
from fundterm.services.company import CompanyService
from fundterm.services.ratios import Fact, RatioPeriods, derived

EPS_LABEL = re.compile(
    r"(?:diluted (?:earnings|loss) per share|(?:earnings|loss) per diluted share)", re.I
)
PER_SHARE_LABEL = re.compile(r"(?:earnings|loss|income) per (?:common )?share", re.I)


def reported_quarter_eps(html: str, end: str) -> float | None:
    document = parse(html)
    headers = {}
    per_share_rows = {}
    explicit_values: set[float] = set()
    section_values: set[float] = set()
    for index, row in enumerate(document.rows):
        if row.table is None:
            continue
        years = [cell for cell in row.cells if YEAR.fullmatch(cell.text)]
        matching = [
            cell
            for index, cell in enumerate(years)
            if quarterly_year_end(document, row, years, index) == end
        ]
        matching.extend(
            cell
            for cell in row.cells
            if QUARTER_DURATION.search(cell.text) and dated_end(cell.text) == end
        )
        if matching:
            headers[row.table] = matching[0]
            continue
        populated = [cell for cell in row.cells if cell.text.strip()]
        if not populated or row.table not in headers:
            continue
        label = populated[0].text
        if PER_SHARE_LABEL.search(label):
            per_share_rows[row.table] = index
        elif re.search(r"weighted[ -]average|shares outstanding|shares used", label, re.I):
            per_share_rows.pop(row.table, None)
        explicit = bool(EPS_LABEL.search(label))
        if not (
            explicit
            or re.fullmatch(r"diluted:?", label, re.I)
            and index - per_share_rows.get(row.table, -10) <= 3
        ):
            continue
        header = headers[row.table]
        for cell in populated[1:]:
            if not cell.overlaps(header):
                continue
            number = cell.text.strip().replace("$", "").replace(",", "").strip()
            if number.startswith("(") and number.endswith(")"):
                number = "-" + number[1:-1]
            if re.fullmatch(r"-?\d+(?:\.\d+)?", number):
                (explicit_values if explicit else section_values).add(float(number))
    values = explicit_values or section_values
    return next(iter(values)) if len(values) == 1 else None


async def annual_release_eps(
    service: CompanyService, company: dict, rows: list[Fact], currency: str
) -> list[Fact]:
    """Recover reported Q4 EPS from SEC earnings exhibits when Company Facts omits it."""
    if not currency:
        return []
    filings = company["filings"]
    releases = [
        item for item in earnings_filings(filings, limit=len(filings)) if item.form == "8-K"
    ]
    ends = {
        row["end"] for row in rows if row["metric"] == "eps_diluted" and row["period"] == "quarter"
    }
    cik = company["cik"]
    cutoff = str(service.today().year - 11)
    annuals = {
        filing["reportDate"]: filing["filingDate"]
        for filing in filings
        if filing["form"] == "10-K"
        and filing.get("reportDate", "") >= cutoff
        and filing["reportDate"] not in ends
    }

    semaphore = asyncio.Semaphore(4)

    async def read(end: str, filed: str) -> Fact | None:
        async with semaphore:
            key = f"{cik}:{end}"
            cached = await asyncio.to_thread(
                service.repo.get, "realized_quarter_eps_v2", key, ttl=86400
            )
            if cached is not None and (cached.value is not None or cached.fresh):
                return cached.value
            annual_date = date.fromisoformat(filed)
            options = [
                item
                for item in releases
                if end < item.filed <= filed
                and (annual_date - date.fromisoformat(item.filed)).days <= 35
            ]
            unavailable = False
            for item in options:
                try:
                    source = choose_document(
                        item, await service.sec.filing_documents(cik, item.accession)
                    )
                    if not isinstance(source, Source):
                        continue
                    html = await service._filing_document("valuation_earnings_release", source.url)
                except SecError:
                    unavailable = True
                    continue
                value = await asyncio.to_thread(reported_quarter_eps, html, end)
                if value is None:
                    continue
                fact = {
                    "end": end,
                    "filed": source.filed,
                    "value": value,
                    "metric": "eps_diluted",
                    "period": "quarter",
                    "unit": f"{currency}/shares",
                    "source": "SEC · Earnings Release",
                    "accessions": [source.accession],
                    "availability": "Reported diluted earnings per share for the fiscal quarter",
                }
                await asyncio.to_thread(
                    service.repo.put, "realized_quarter_eps_v2", key, fact, "SEC"
                )
                return fact
            if not unavailable:
                await asyncio.to_thread(
                    service.repo.put, "realized_quarter_eps_v2", key, None, "SEC"
                )
            return None

    return [
        fact
        for fact in await asyncio.gather(*(read(end, filed) for end, filed in annuals.items()))
        if fact is not None
    ]


class RealizedPeriods:
    def __init__(self, rows: list[Fact], currency: str, as_of: date) -> None:
        self.periods = RatioPeriods(
            [row for row in rows if row.get("filed") and row["filed"] <= as_of.isoformat()],
            currency,
        )
        self.ends = sorted(set(self.periods.ends("quarter")) | set(self.periods.ends("annual")))

    def following(self, day: str, metric: str) -> list[Fact]:
        start = bisect_right(self.ends, day)
        ends = self.ends[start : start + 4]
        if len(ends) != 4:
            return []
        distances = [
            (date.fromisoformat(right) - date.fromisoformat(left)).days
            for left, right in zip([day, *ends[:-1]], ends, strict=True)
        ]
        if not 0 < distances[0] <= 110 or not all(70 <= days <= 110 for days in distances[1:]):
            return []
        facts = [self.periods.at("quarter", end).get(metric) for end in ends]
        return [fact for fact in facts if fact is not None] if all(facts) else []


def realized_total(parts: list[Fact]) -> Fact:
    return derived(
        sum(part["value"] for part in parts),
        parts,
        "Sum of the four following reported fiscal quarters (realized)",
    )
