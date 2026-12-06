"""Forward ratios are evaluated only at observed consensus dates."""

import asyncio
from calendar import monthrange
from datetime import date, timedelta
from math import prod
from typing import TYPE_CHECKING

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
        "forward_price": "Kurs je Einheit des EPS-Konsens",
        "forward_eps": "Zeitgewichteter EPS-Konsens für die nächsten zwölf Monate",
        "forward_sales": "Zeitgewichteter Umsatzkonsens für die nächsten zwölf Monate",
        "eps_growth_consensus": "EPS-Konsenswachstum vom laufenden zum nächsten Geschäftsjahr",
        "forward_pe": "Forward-KGV",
    }
)

FORWARD_CATALOG = (
    Ratio(
        "forward_pe",
        "Forward",
        "Forward-KGV",
        "Kurs geteilt durch den zeitgewichteten EPS-Konsens der nächsten zwölf Monate",
        "×",
        ("forward_price", "forward_eps"),
        earnings_multiple,
    ),
    Ratio(
        "forward_ev_sales",
        "Forward",
        "Forward-EV/Umsatz",
        "Enterprise Value geteilt durch den zeitgewichteten Umsatzkonsens "
        "der nächsten zwölf Monate",
        "×",
        ("enterprise_value", "forward_sales"),
        quotient,
        False,
    ),
    Ratio(
        "peg",
        "Forward",
        "PEG",
        "Forward-KGV geteilt durch das geschätzte EPS-Wachstum in Prozent",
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
        "Konsens laufendes und folgendes Geschäftsjahr, zeitgewichtet",
    )


def forward_cells(valuation: Valuation, snapshot: dict) -> dict[str, dict]:
    day = snapshot["date"]
    values, reason = valuation.inputs(day)
    eps = weighted(snapshot.get("eps", []), snapshot)
    shares_price = values.get("share_price")
    close = values.get("yahoo_close")
    if eps and close and (shares_price or not valuation.foreign):
        values["forward_eps"] = eps
        price = close if eps["unit"] == close["unit"] else shares_price
        if price and price["unit"] == eps["unit"]:
            basis = snapshot.get("basis_date", day)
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
                    "Kurs auf Aktienbasis des Konsens",
                )
            )
        current, following = eps["components"]
        try:
            values["eps_growth_consensus"] = derived(
                growth(following["value"], current["value"]),
                [current, following],
                "EPS-Wachstum laufendes zu folgendem Geschäftsjahr",
                "%",
            )
        except NotApplicable:
            pass
    if sales := weighted(snapshot.get("revenue", []), snapshot):
        ev = values.get("enterprise_value")
        if ev and ev["unit"] != sales["unit"]:
            reason = "Währung des Umsatzkonsens passt nicht zur Berichtswährung"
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
