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
    growth,
    quotient,
)
from fundterm.services.valuation import Valuation, earnings_multiple

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

METRIC_NAMES.update(
    {
        "forward_price": text.PRICE_PER_UNIT_OF_EPS_CONSENSUS,
        "forward_eps": text.TIME_WEIGHTED_EPS_CONSENSUS_FOR_THE_NEXT_TWELVE_MONTHS,
        "forward_sales": text.TIME_WEIGHTED_REVENUE_CONSENSUS_FOR_THE_NEXT_TWELVE_MONTHS,
        "eps_growth_consensus": text.CONSENSUS_EPS_GROWTH_FROM_THE_CURRENT_FISCAL_YEAR_TO_THE_NEXT,
        "forward_pe": text.FORWARD_P_E,
    }
)

FORWARD_CATALOG = (
    Ratio(
        "forward_pe",
        "Forward",
        text.FORWARD_P_E,
        text.PRICE_DIVIDED_BY_TIME_WEIGHTED_EPS_CONSENSUS_FOR_THE_NEXT,
        "×",
        ("forward_price", "forward_eps"),
        earnings_multiple,
    ),
    Ratio(
        "forward_ev_sales",
        "Forward",
        text.FORWARD_EV_SALES,
        text.ENTERPRISE_VALUE_DIVIDED_BY_TIME_WEIGHTED_REVENUE_CONSENSUS,
        "×",
        ("enterprise_value", "forward_sales"),
        quotient,
        False,
    ),
    Ratio(
        "peg",
        "Forward",
        "PEG",
        text.FORWARD_P_E_DIVIDED_BY_ESTIMATED_EPS_GROWTH_IN_PERCENT,
        "×",
        ("forward_pe", "eps_growth_consensus"),
        quotient,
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
    valuation: Valuation, snapshot: dict, *, quote_day: str | None = None
) -> dict[str, dict]:
    day = quote_day or snapshot["date"]
    values, reason = valuation.inputs(day)
    eps = weighted(snapshot.get("eps", []), snapshot)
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
    if sales := weighted(snapshot.get("revenue", []), snapshot):
        ev = values.get("enterprise_value")
        if ev and ev["unit"] != sales["unit"]:
            reason = text.REVENUE_CONSENSUS_CURRENCY_DIFFERS_FROM_REPORTING_CURRENCY
        else:
            values["forward_sales"] = sales
    cells = {}
    for ratio in FORWARD_CATALOG:
        result = calculate(ratio, values, valuation.bank)
        if result["value"] is None and (not valuation.bank or ratio.bank):
            if reason and (valuation.foreign or ratio.key == "forward_ev_sales"):
                result["reason"] = reason
        basis = values.get("forward_sales") if ratio.key == "forward_ev_sales" else eps
        years = [item["end"] for item in (basis or {}).get("components", [])]
        cells[ratio.key] = {
            "end": day,
            "basis_start": years[0] if years else None,
            "basis_end": years[-1] if years else None,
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
                    "source": "Yahoo · EPS-Trend",
                    "basis_date": snapshot["date"],
                    "trend": True,
                }
    observations.update({snapshot["date"]: snapshot for snapshot in snapshots})
    cells: dict[str, list[dict]] = {ratio.key: [] for ratio in FORWARD_CATALOG}
    for _, snapshot in sorted(observations.items()):
        for key, cell in forward_cells(valuation, snapshot).items():
            if key != "forward_ev_sales" or not snapshot.get("trend"):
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
