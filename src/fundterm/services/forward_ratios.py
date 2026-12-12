"""Forward ratios are evaluated only at observed consensus dates."""

import asyncio
from calendar import monthrange
from datetime import date, timedelta
from math import prod
from typing import TYPE_CHECKING

from fundterm import text
from fundterm.providers.base import ProviderError
from fundterm.services.market import ANALYST_TTL
from fundterm.services.ratios import (
    METRIC_NAMES,
    Fact,
    NotApplicable,
    Ratio,
    calculate,
    derived,
    divided,
    growth,
    multiple,
    quotient,
)
from fundterm.services.valuation import Valuation, earnings_multiple

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

METRIC_NAMES.update(
    {
        "forward_price": text.PRICE_PER_UNIT_OF_EPS_CONSENSUS,
        "forward_eps": "EPS Consensus",
        "forward_sales": "Revenue Consensus",
        "eps_growth_consensus": text.CONSENSUS_EPS_GROWTH_FROM_THE_CURRENT_FISCAL_YEAR_TO_THE_NEXT,
        "forward_pe": text.FORWARD_P_E,
    }
)

FORWARD_VALUATION = "Forward Valuation"

FORWARD_CATALOG = (
    Ratio(
        "forward_pe",
        FORWARD_VALUATION,
        text.FORWARD_P_E,
        "Price divided by EPS consensus for the indicated horizon",
        "×",
        ("forward_price", "forward_eps"),
        earnings_multiple,
    ),
    Ratio(
        "forward_ev_sales",
        FORWARD_VALUATION,
        text.FORWARD_EV_SALES,
        "Enterprise value divided by revenue consensus for the indicated horizon",
        "×",
        ("enterprise_value", "forward_sales"),
        multiple,
        False,
    ),
    Ratio(
        "peg",
        FORWARD_VALUATION,
        "PEG",
        text.FORWARD_P_E_DIVIDED_BY_ESTIMATED_EPS_GROWTH_IN_PERCENT,
        "×",
        ("forward_pe", "eps_growth_consensus"),
        quotient,
    ),
    divided(
        FORWARD_VALUATION,
        "forward_price_sales",
        "Forward P/S",
        "market_cap",
        "forward_sales",
        bank=False,
        allow_negative_denominator=True,
    ),
    divided(
        FORWARD_VALUATION,
        "forward_earnings_yield",
        "Forward Earnings Yield",
        "forward_eps",
        "forward_price",
        "%",
    ),
)


def month_position(day: date) -> float:
    return day.year * 12 + day.month + day.day / monthrange(day.year, day.month)[1]


def weighted(estimates: list[Fact], snapshot: dict) -> Fact | None:
    if len(estimates) != 2 or estimates[0]["unit"] != estimates[1]["unit"]:
        return None
    current, following = sorted(estimates, key=lambda item: item["end"])
    day = date.fromisoformat(snapshot["date"])
    first, second = (
        month_position(date.fromisoformat(item["end"])) for item in (current, following)
    )
    remaining = first - month_position(day)
    if not 11 <= second - first <= 13 or not 0 <= remaining < 12:
        return None
    weight = remaining / (second - first)
    parts = [
        {**entry, "weight": portion, "source": snapshot["source"], "observed": snapshot["date"]}
        for entry, portion in ((current, weight), (following, 1 - weight))
    ]
    return derived(
        sum(part["value"] * part["weight"] for part in parts),
        parts,
        text.TIME_WEIGHTED_CONSENSUS_FOR_THE_CURRENT_AND_NEXT_FISCAL_YEARS,
    )


def forward_cells(
    valuation: Valuation,
    snapshot: dict,
    *,
    quote_day: str | None = None,
    fiscal_offset: int | None = None,
) -> dict[str, dict]:
    day = quote_day or snapshot["date"]
    values, reason = valuation.inputs(day)

    def estimate(key: str) -> Fact | None:
        entries = sorted(snapshot.get(key, []), key=lambda item: item["end"])
        if fiscal_offset is None:
            return weighted(entries, snapshot)
        if fiscal_offset >= len(entries):
            return None
        return {
            **entries[fiscal_offset],
            "source": snapshot["source"],
            "observed": snapshot["date"],
        }

    eps = estimate("eps")
    shares_price = values.get("share_price")
    close = values.get("yahoo_close")
    if eps and close and (shares_price or not valuation.foreign):
        values["forward_eps"] = eps
        price = close if eps["unit"] == close["unit"] else shares_price
        if price and price["unit"] == eps["unit"]:
            basis = snapshot.get("basis_date", snapshot["date"])
            split = prod(
                item["value"] for item in valuation.market.get("splits", []) if item["time"] > basis
            )
            if price is shares_price:
                # The converted price already uses the share basis of its trading day.
                since_quote = prod(
                    item["value"]
                    for item in valuation.market.get("splits", [])
                    if item["time"] > close["end"]
                )
                split /= since_quote
            values["forward_price"] = (
                price
                if split == 1
                else derived(
                    price["value"] * split,
                    [price, {"value": split, "unit": "×", "source": "Yahoo · Splits"}],
                    text.PRICE_ON_THE_CONSENSUS_SHARE_BASIS,
                )
            )
    if fiscal_offset is None and eps:
        current, following = eps["components"]
        try:
            values["eps_growth_consensus"] = derived(
                growth(following["value"], current["value"]),
                [current, following],
                text.EPS_GROWTH_FROM_THE_CURRENT_FISCAL_YEAR_TO_THE_NEXT,
                "%",
            )
        except NotApplicable:
            pass
    sales = estimate("revenue")
    if (
        sales
        and valuation.fundamentals.currency
        and sales["unit"] != valuation.fundamentals.currency
    ):
        sales = valuation._share_conversion(
            sales, sales["unit"], valuation.fundamentals.currency, day, None
        )
        if sales is None:
            reason = text.REVENUE_CONSENSUS_CURRENCY_DIFFERS_FROM_REPORTING_CURRENCY
    if sales:
        values["forward_sales"] = sales
    cells = {}
    for ratio in FORWARD_CATALOG:
        result = calculate(ratio, values, valuation.bank)
        if result["value"] is None and (not valuation.bank or ratio.bank):
            if reason and (valuation.foreign or "forward_sales" in ratio.inputs):
                result["reason"] = reason
        basis = estimate("revenue") if "forward_sales" in ratio.inputs else eps
        years = [item["end"] for item in basis.get("components", [basis])] if basis else []
        cells[ratio.key] = {
            "end": day,
            "quote_end": close["end"] if close else None,
            "basis_start": years[0] if len(years) > 1 else None,
            "basis_end": years[-1] if years else None,
            "convention": f"Yahoo consensus observed {snapshot['date']}.",
            **result,
        }
        if ratio.key == "forward_pe" and result["value"] is not None:
            values["forward_pe"] = derived(
                result["value"],
                [values["forward_price"], values["forward_eps"]],
                ratio.formula,
                "×",
            )
    return cells


def forward_columns(
    valuation: Valuation, snapshot: dict, today: str, *, ntm: dict | None = None
) -> list[dict]:
    fiscal = sorted({entry["end"] for key in ("eps", "revenue") for entry in snapshot.get(key, [])})
    columns = []
    for offset, key in enumerate(("current_fy", "next_fy")):
        end = fiscal[offset] if offset < len(fiscal) else None
        cells = forward_cells(valuation, snapshot, quote_day=today, fiscal_offset=offset)
        cells["peg"]["reason"] = "PEG uses NTM forward P/E and current-to-next fiscal EPS growth."
        columns.append({"id": key, "end": end, "cells": cells})
    return [
        *columns,
        {
            "id": "ntm",
            "end": None,
            "cells": ntm
            if ntm is not None
            else forward_cells(valuation, snapshot, quote_day=today),
        },
    ]


def forward_series(valuation: Valuation, snapshots: list[dict]) -> dict[str, list[dict]]:
    observations = {}
    for snapshot in snapshots:
        observed = date.fromisoformat(snapshot["date"])
        for offset, entries in snapshot.get("eps_trend", {}).items():
            if entries:
                day = (observed - timedelta(days=int(offset))).isoformat()
                observations[day] = {
                    "eps": entries,
                    "date": day,
                    "source": "Yahoo · EPS Trend",
                    "basis_date": snapshot["date"],
                    "trend": True,
                }
    observations.update({snapshot["date"]: snapshot for snapshot in snapshots})
    cells: dict[str, list[dict]] = {ratio.key: [] for ratio in FORWARD_CATALOG}
    for _, snapshot in sorted(observations.items()):
        for key, cell in forward_cells(valuation, snapshot).items():
            if key not in {"forward_ev_sales", "forward_price_sales"} or not snapshot.get("trend"):
                cells[key].append(cell)
    return cells


async def company_consensus(service: "CompanyService", ticker: str) -> list[dict]:
    try:
        await service.market.load(
            "analysts",
            ticker,
            "Yahoo",
            ANALYST_TTL,
            lambda: service.analysts.analysts(ticker),
            require_forward=True,
        )
    except ProviderError:
        pass
    return await asyncio.to_thread(service.repo.consensus_snapshots, ticker)
