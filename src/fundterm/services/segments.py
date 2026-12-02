"""Build SEC segment histories and reconcile them with consolidated facts."""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from xml.etree.ElementTree import ParseError

from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.normalize import (
    PERIODIC_FORMS,
    filing_rank,
    fiscal_period,
    normalize,
    period,
)
from fundterm.providers.sec.segments import AXES, parse_segments
from fundterm.services.company import COMPANY_TTL, CompanyService, served
from fundterm.services.financials import trailing_twelve_months

SEGMENTS_VERSION = 1
TITLES = {
    ("revenue", "business"): "Umsatz nach Segment",
    ("revenue", "product"): "Umsatz nach Produkt/Plattform",
    ("revenue", "region"): "Umsatz nach Region",
}
WARNING = "Die Summe der Zeilen weicht um mehr als 0,5 % vom Konzernwert ab."


def _series(facts: list[dict], fiscal_year_end: str, anchors: list[tuple[str, str]]) -> list[dict]:
    # Each series is one exact XBRL tag and a flow, so use the same duration,
    # deduplication and subtraction rules as Financials without mixing tags.
    units: dict[str, list[dict]] = defaultdict(list)
    for fact in facts:
        units[fact["unit"]].append(fact)
    payload = {"facts": {"us-gaap": {"Revenues": {"units": units}}}}
    rows = normalize(payload, fiscal_year_end, include_ytd=True)
    tag = facts[0]["tag"]
    for row in rows:
        year, quarter, end = fiscal_period(row, anchors, fiscal_year_end)
        row.update(tag=tag, namespace=tag.split(":")[0], fiscal_year=year, fiscal_year_end=end)
        if row["period"] == "quarter":
            row["fiscal_quarter"] = quarter
        if row["derivation"]:
            row["derivation"]["tags"] = [tag, tag]
    ltm = trailing_twelve_months(rows)
    if ltm:
        for value in ltm["values"]:
            value["derivation"]["tags"] = [tag] * 3
    return [row for row in rows if row["period"] in {"annual", "quarter"}] + (
        ltm["values"] if ltm else []
    )


def _cell(value: dict) -> tuple:
    return value["unit"], value["period"], value["start"], value["end"]


def _latest(row: dict) -> tuple:
    values = row["values"]
    if not values:
        return "", 0
    latest = max(values, key=lambda value: (value["end"], value["period"] == "quarter"))
    return latest["end"], latest["value"]


def build_segments(facts: list[dict], fiscal_year_end: str = "") -> list[dict]:
    totals: dict[str, list[dict]] = defaultdict(list)
    groups: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for fact in facts:
        tag, axis = fact["tag"], fact["axis"]
        if axis is None:
            totals[tag].append(fact)
        else:
            groups[tag, axis, fact["fixed_axis"], fact["fixed_member"]][fact["member"]].append(fact)
    anchor_facts = [
        fact for series in totals.values() for fact in series if period(fact) == "annual"
    ]
    anchors = sorted(
        {
            (fact["start"], fact["end"])
            for fact in (anchor_facts or facts)
            if period(fact) == "annual"
        },
        reverse=True,
    )
    blocks = []
    for (tag, axis, fixed_axis, fixed_member), members in groups.items():
        rows = []
        latest_fact = max((fact for series in members.values() for fact in series), key=filing_rank)
        metric = latest_fact["metric"]
        title = TITLES.get((metric, AXES[axis]))
        if title is None:
            title = (
                "Betriebsergebnis nach Segment"
                if metric == "operating_income"
                else "Segmentkennzahl"
            )
        if fixed_member:
            title += f" · {latest_fact['fixed_label']}"
        sums: dict[tuple, int | float] = defaultdict(int)
        for member, series in members.items():
            label = max(series, key=filing_rank)["label"]
            values = _series(series, fiscal_year_end, anchors)
            if not values:
                continue
            rows.append({"member": member, "label": label, "values": values})
            for value in values:
                sums[_cell(value)] += value["value"]
        if not rows:
            continue
        total = _series(totals[tag], fiscal_year_end, anchors) if totals[tag] else []
        mismatches = [
            value
            for value in total
            if _cell(value) in sums
            and abs(sums[_cell(value)] - value["value"]) > abs(value["value"]) * 0.005
        ]
        rows.sort(key=lambda row: row["label"])
        rows.sort(key=_latest, reverse=True)
        blocks.append(
            {
                "tag": tag,
                "axis": axis,
                "fixed_axis": fixed_axis,
                "fixed_member": fixed_member,
                "title": title,
                "rows": rows,
                "total": {"member": None, "label": "Konzern gesamt", "values": total},
                "warning": WARNING if mismatches else None,
                "mismatches": mismatches,
            }
        )
    order = {
        title: index
        for index, title in enumerate(
            (*TITLES.values(), "Betriebsergebnis nach Segment", "Segmentkennzahl")
        )
    }
    return sorted(
        blocks,
        key=lambda block: (order[block["title"].split(" · ", 1)[0]], block["title"], block["tag"]),
    )


async def company_segments(company: CompanyService, ticker: str) -> dict:
    match = await company.exact_match(ticker)
    cik = match["cik"]

    async def load() -> dict:
        now = company.clock()
        cached = await asyncio.to_thread(
            company.repo.get, "segments", cik, ttl=COMPANY_TTL, now=now
        )
        if cached is not None and cached.value.get("version") != SEGMENTS_VERSION:
            cached = None
        if cached is not None and cached.fresh:
            return served(cached, stale=False)
        try:
            issuer = await company.company(ticker)
            today = datetime.fromtimestamp(now, UTC).date()
            cutoff = today.replace(
                year=today.year - 10,
                day=min(today.day, 28) if today.month == 2 and today.day == 29 else today.day,
            )
            facts = []
            seen = set()
            for filing in issuer["filings"]:
                accn = filing["accessionNumber"]
                if (
                    filing.get("form", "").removesuffix("/A") not in PERIODIC_FORMS
                    or filing.get("isXBRL") != 1
                    or (filing.get("reportDate") or filing["filingDate"]) < cutoff.isoformat()
                    or accn in seen
                ):
                    continue
                seen.add(accn)
                xml, labels, _ = await company._instance_documents(cik, filing, labels=True)
                if xml:
                    facts.extend(
                        await asyncio.to_thread(
                            parse_segments, xml, filing, labels, include_totals=True
                        )
                    )
            blocks = await asyncio.to_thread(
                build_segments, facts, issuer.get("fiscal_year_end") or ""
            )
        except (SecError, ParseError) as error:
            if cached is not None:
                return served(cached, stale=True)
            if isinstance(error, ParseError):
                raise SecError("Ungültige XBRL-Datei von SEC.") from error
            raise
        result = {"version": SEGMENTS_VERSION, "blocks": blocks, "source": "SEC"}
        now = company.clock()
        await asyncio.to_thread(company.repo.put, "segments", cik, result, "SEC", now=now)
        return {**result, "fetched_at": now, "stale": issuer["stale"]}

    return await company.flight.run(f"segments:{cik}", load)
