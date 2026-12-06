"""Company ratio tables, current multiples and chart data."""

import asyncio
from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal

from fundterm.providers.base import ProviderError
from fundterm.services.company import CompanyService
from fundterm.services.forward_ratios import (
    FORWARD_CATALOG,
    company_consensus,
    forward_cells,
    forward_series,
)
from fundterm.services.market import ANALYST_TTL
from fundterm.services.ratios import CATALOG, Ratio, RatioPeriods, calculate
from fundterm.services.valuation import VALUATION_CATALOG, Valuation, company_valuation

Cadence = Literal["annual", "quarter", "ltm"]
CURRENT_KEYS = ("pe", "forward_pe", "ev_ebitda", "fcf_yield")


def definition(ratio: Ratio) -> dict:
    return {
        "key": ratio.key,
        "group": ratio.group,
        "name": ratio.name,
        "formula": ratio.formula,
        "unit": ratio.unit,
        "inputs": ratio.inputs,
    }


async def valuation_for(service: CompanyService, company: dict) -> Valuation:
    async def load() -> Valuation:
        return await company_valuation(service, company)

    return await service.flight.run(f"valuation:{company['ticker']}", load)


async def reporting_periods(
    service: CompanyService, company: dict, valuation: Valuation
) -> RatioPeriods:
    rows = valuation.fundamentals.rows
    if company["foreign_issuer"]:
        ticker = company["ticker"]

        async def fetch() -> dict:
            fetch_quarters = getattr(
                service.quarterly, "quarterly_ratios", service.quarterly.quarterly
            )
            return {"values": await fetch_quarters(ticker)}

        try:
            yahoo = await service.market.load(
                "quarterly_ratios", ticker, "Yahoo", ANALYST_TTL, fetch
            )
            rows = [
                *rows,
                *(
                    {**row, "period": "instant"} if row["statement"] == "balance" else row
                    for row in yahoo["values"]
                ),
            ]
        except ProviderError:
            pass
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
) -> list[dict]:
    columns = list(columns)
    inputs = {day: periods.inputs(cadence, day) for day in columns}
    quotes = {day: valuation.inputs(day) for day in columns}
    rows = []
    for ratio in CATALOG:
        unit = periods.currency if ratio.unit == "Währung" else ratio.unit
        rows.append(
            {
                **definition(ratio),
                "unit": unit or ratio.unit,
                "cells": [
                    {"end": day, **calculate(ratio, inputs[day], valuation.bank)} for day in columns
                ],
            }
        )
    for ratio in VALUATION_CATALOG:
        rows.append(
            {
                **definition(ratio),
                "cells": [valuation.cell(ratio.key, day, prepared=quotes[day]) for day in columns],
            }
        )
    return rows


def latest_cells(valuation: Valuation, snapshots: list[dict], today: str) -> dict:
    snapshot = snapshots[-1] if snapshots else {"date": today, "source": "Yahoo"}
    cells = {ratio.key: valuation.cell(ratio.key, today) for ratio in VALUATION_CATALOG}
    cells.update(forward_cells(valuation, snapshot))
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
    if overview:
        return {
            "rows": [definition(ratio) for ratio in (*VALUATION_CATALOG, *FORWARD_CATALOG)],
            "current": {key: current[key] for key in CURRENT_KEYS},
        }
    periods = await reporting_periods(service, company, valuation)
    columns = period_columns(periods, cadence, today)
    rows, history = await asyncio.gather(
        asyncio.to_thread(ratio_rows, periods, valuation, cadence, columns),
        asyncio.to_thread(forward_series, valuation, snapshots),
    )
    return {
        "columns": columns,
        "rows": [*rows, *({**definition(ratio), "cells": []} for ratio in FORWARD_CATALOG)],
        "current": current,
        "forward": history,
        "stale": company["stale"],
    }


async def daily_ratios(service: CompanyService, ticker: str, key: str, start: date | None) -> dict:
    company = await service.company(ticker)
    valuation = await valuation_for(service, company)
    first = start or service.today() - timedelta(days=3660)

    def series() -> list[dict]:
        return [
            {name: cell[name] for name in ("end", "value", "derived", "reason")}
            for cell in valuation.series(key, first.isoformat())
        ]

    return {"points": await asyncio.to_thread(series)}
