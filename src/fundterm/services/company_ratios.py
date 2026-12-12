"""Company ratio tables, current multiples and chart data."""

import asyncio
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal

from fundterm import text
from fundterm.services.company import CompanyService
from fundterm.services.financials import LTM_PER_SHARE
from fundterm.services.forward_ratios import (
    FORWARD_CATALOG,
    company_consensus,
    forward_cells,
    forward_columns,
    forward_series,
)
from fundterm.services.ratios import CATALOG, Inputs, Ratio, RatioPeriods, calculate
from fundterm.services.valuation import (
    REALIZED_CATALOG,
    VALUATION_CATALOG,
    Valuation,
    company_valuation,
)

Cadence = Literal["annual", "quarter", "ltm"]


def definition(ratio: Ratio, currency: str = "") -> dict:
    unit = ratio.unit
    if currency:
        if unit == text.CURRENCY:
            unit = currency
        elif unit == "currency/shares":
            unit = f"{currency}/shares"
    return {
        "key": ratio.key,
        "group": ratio.group,
        "name": ratio.name,
        "formula": ratio.formula,
        "unit": unit,
        "inputs": ratio.inputs,
    }


# Bound retention of in-memory filing snapshots and allow provider refreshes soon.
VALUATION_TTL = 60
VALUATION_CACHE_SIZE = 8


async def valuation_for(service: CompanyService, company: dict) -> Valuation:
    state = (
        company["ticker"],
        company["cik"],
        company.get("fetched_at"),
        tuple(company.get("filing_accessions", ())),
        service.today(),
    )
    cached = service.valuations.get(state)
    if cached is not None and service.clock() < cached[0]:
        service.valuations.move_to_end(state)
        return cached[1]

    async def load() -> Valuation:
        valuation = await company_valuation(service, company)
        if valuation.prices.days:
            service.valuations[state] = (service.clock() + VALUATION_TTL, valuation)
            service.valuations.move_to_end(state)
            if len(service.valuations) > VALUATION_CACHE_SIZE:
                service.valuations.popitem(last=False)
        return valuation

    return await service.flight.run(f"valuation:{state!r}", load)


def reporting_periods(valuation: Valuation, today: str) -> RatioPeriods:
    rows = [
        *valuation.fundamentals.rows,
        *(row for row in valuation.quarter_rows if row["filed"] <= today),
    ]
    return RatioPeriods(rows, valuation.fundamentals.currency)


def period_columns(periods: RatioPeriods, cadence: Cadence, today: str) -> list[str]:
    anchor = max((end for end in periods.ends("annual") if end <= today), default="")
    known = [end for end in periods.ends(cadence) if end <= today]
    if not anchor:
        return sorted(known, reverse=True)[: 10 if cadence == "annual" else 40]
    # Keep periods with missing filings visible. A reported stop date always wins over
    # a date estimated from the fiscal calendar (including 52/53-week calendars).
    if cadence != "annual":
        known = sorted(set(known) | set(periods.ends("annual")))
    years = 10
    step = 12 if cadence == "annual" else 3
    columns = set(known)
    end = date.fromisoformat(anchor)
    for offset in range(-years * 12 + step, 13, step):
        year, month = divmod(end.year * 12 + end.month - 1 + offset, 12)
        month += 1
        nominal = date(year, month, min(end.day, monthrange(year, month)[1]))
        if nominal.isoformat() <= today and not any(
            abs((date.fromisoformat(item) - nominal).days) <= 14 for item in columns
        ):
            columns.add(nominal.isoformat())
    return sorted((item for item in columns if item <= today), reverse=True)[: years * 12 // step]


def ratio_rows(
    periods: RatioPeriods,
    valuation: Valuation,
    cadence: Cadence,
    columns: Iterable[str],
    *,
    period_inputs: dict[str, Inputs] | None = None,
) -> list[dict]:
    columns = list(columns)
    inputs = (
        period_inputs
        if period_inputs is not None
        else {day: periods.inputs(cadence, day) for day in columns}
    )
    quotes = {
        day: valuation.period_inputs(day, inputs[day], quarter=cadence == "quarter")
        for day in columns
    }
    rows = []
    for ratio in CATALOG:
        rows.append(
            {
                **definition(ratio, periods.currency),
                "cells": [
                    {"end": day, **calculate(ratio, quotes[day][0], valuation.bank)}
                    for day in columns
                ],
            }
        )
    for ratio in (*VALUATION_CATALOG, *REALIZED_CATALOG):
        rows.append(
            {
                **definition(ratio, periods.currency),
                "cells": [
                    valuation.cell(
                        ratio.key,
                        day,
                        prepared=quotes[day],
                        convention="Period-end close with financials from that fiscal period.",
                    )
                    for day in columns
                ],
            }
        )
    return sorted(rows, key=lambda row: GROUP_ORDER.index(row["group"]))


GROUP_ORDER = (
    "Trailing Valuation",
    "Forward Valuation",
    "Realized Forward Valuation",
    "Dividends",
    "Margins",
    "Capital Efficiency",
    "Financial Health",
    "Per Share",
    "Growth",
    "Common Size",
)


def latest_cells(valuation: Valuation, snapshots: list[dict], today: str) -> dict:
    snapshot = snapshots[-1] if snapshots else {"date": today, "source": "Yahoo"}
    prepared = valuation.inputs(today)
    cells = {
        ratio.key: valuation.cell(
            ratio.key,
            today,
            prepared=prepared,
            convention="Latest available close and latest reported trailing financials.",
        )
        for ratio in VALUATION_CATALOG
    }
    cells.update(forward_cells(valuation, snapshot, quote_day=today))
    periods = reporting_periods(valuation, today)
    end = max((end for end in periods.ends("ltm") if end <= today), default="")
    if end:
        values = {**periods.inputs("ltm", end), **prepared[0]}
        cells.update(
            {
                ratio.key: {
                    "end": today,
                    "basis_end": end,
                    **calculate(ratio, values, valuation.bank),
                }
                for ratio in CATALOG
            }
        )
    return cells


async def company_ratios(
    service: CompanyService,
    ticker: str,
    cadence: Cadence,
    *,
    overview: bool = False,
) -> dict:
    company = await service.company(ticker)
    valuation, snapshots = await asyncio.gather(
        valuation_for(service, company),
        company_consensus(service, company["ticker"]),
    )
    today = service.today().isoformat()
    current = await asyncio.to_thread(latest_cells, valuation, snapshots, today)
    refreshing = (
        bool(company.get("refreshing"))
        or service.market.is_refreshing("valuation_market", company["ticker"])
        or service.market.is_refreshing("analysts", company["ticker"])
        or service.market.is_refreshing("quarterly_ratios_v2", company["ticker"])
    )
    if overview:
        valuations = (*VALUATION_CATALOG, *FORWARD_CATALOG)
        return {
            "rows": [definition(ratio, valuation.fundamentals.currency) for ratio in valuations],
            "current": {ratio.key: current[ratio.key] for ratio in valuations},
            "refreshing": refreshing,
        }
    periods = reporting_periods(valuation, today)
    columns = period_columns(periods, cadence, today)
    rows, history = await asyncio.gather(
        asyncio.to_thread(ratio_rows, periods, valuation, cadence, columns),
        asyncio.to_thread(forward_series, valuation, snapshots),
    )
    return {
        "columns": columns,
        "rows": [
            *[row for row in rows if row["group"] == GROUP_ORDER[0]],
            *({**definition(ratio), "cells": []} for ratio in FORWARD_CATALOG),
            *[row for row in rows if row["group"] != GROUP_ORDER[0]],
        ],
        "current": current,
        "ltm": current,
        "forward": history,
        "forward_columns": forward_columns(
            valuation,
            snapshots[-1] if snapshots else {"date": today, "source": "Yahoo"},
            today,
            ntm={ratio.key: current[ratio.key] for ratio in FORWARD_CATALOG},
        ),
        "stale": company["stale"],
        "refreshing": refreshing,
    }


async def daily_ratios(service: CompanyService, ticker: str, key: str, start: date | None) -> dict:
    company = await service.company(ticker)
    valuation = await valuation_for(service, company)
    first = start or service.today() - timedelta(days=3660)

    def series() -> list[dict]:
        return [
            {
                **{
                    name: cell[name]
                    for name in ("end", "value", "derived", "reason", "basis_end", "convention")
                },
                "source": " + ".join(
                    dict.fromkeys(part["source"] for part in cell["inputs"] if part.get("source"))
                ),
            }
            for cell in valuation.series(key, first.isoformat())
        ]

    return {"points": await asyncio.to_thread(series)}


async def chart_ratio_rows(service: CompanyService, company: dict) -> tuple[dict, dict]:
    valuation, snapshots = await asyncio.gather(
        valuation_for(service, company),
        company_consensus(service, company["ticker"]),
    )
    today = service.today().isoformat()
    periods = reporting_periods(valuation, today)

    def build() -> tuple[dict, dict]:
        forward = forward_series(valuation, snapshots)
        current = latest_cells(valuation, snapshots, today)
        consensus = forward_columns(
            valuation,
            snapshots[-1] if snapshots else {"date": today, "source": "Yahoo"},
            today,
            ntm={ratio.key: current[ratio.key] for ratio in FORWARD_CATALOG},
        )
        cadences: tuple[Cadence, ...] = ("annual", "quarter", "ltm")
        columns = {cadence: period_columns(periods, cadence, today) for cadence in cadences}
        inputs = {
            cadence: {end: periods.inputs(cadence, end) for end in columns[cadence]}
            for cadence in cadences
        }
        rows = {
            cadence: [
                *ratio_rows(
                    periods, valuation, cadence, columns[cadence], period_inputs=inputs[cadence]
                ),
                *(
                    {
                        **definition(ratio),
                        "cells": forward[ratio.key],
                        "observation": True,
                        "consensus": {
                            col["id"]: {"fiscal_end": col["end"], **col["cells"][ratio.key]}
                            for col in consensus
                        },
                    }
                    for ratio in FORWARD_CATALOG
                ),
            ]
            for cadence in cadences
        }
        for cadence in cadences:
            for end in set(periods.ends(cadence)) - inputs[cadence].keys():
                inputs[cadence][end] = (
                    periods.ltm(end) if cadence == "ltm" else periods.at(cadence, end)
                )
        basis = {
            cadence: {
                end: {key: facts[key] for key in ("revenue", "diluted_shares") if key in facts}
                for end, facts in inputs[cadence].items()
            }
            for cadence in cadences
        }
        for end in periods.ends("ltm"):
            facts = periods.ltm(end)
            basis["ltm"].setdefault(end, {}).update(
                {metric: facts[metric] for metric in LTM_PER_SHARE if metric in facts}
            )
        # The current P/E may also adjust the filed EPS to the quote's share basis.
        valuation_inputs, _ = valuation.inputs(today)
        if (eps := valuation_inputs.get("eps_diluted")) and (end := eps.get("end")):
            basis["ltm"].setdefault(end, {})["eps_diluted"] = eps
        for items in rows.values():
            for row in items:
                if row["key"] in current:
                    row["current"] = current[row["key"]]
        return rows, basis

    return await asyncio.to_thread(build)
