"""Conversions over chart points and same-period reported inputs."""

from bisect import bisect_left
from calendar import monthrange
from collections.abc import Callable
from datetime import date
from math import isfinite

from fundterm.services.ratios import NotApplicable, growth, percentage, quotient


def _conversion(
    point: dict,
    other: dict | None,
    unit: str,
    operation: Callable[[float, float], float],
    missing: str,
) -> dict:
    other = other or {}
    confirmed = [item["confirmed"] for item in (point, other) if item.get("confirmed") is not None]
    sources = {
        source
        for item in (point, other)
        for source in (item.get("source") or "").split(" + ")
        if source
    }
    value = None
    reason = None
    if point["value"] is None:
        reason = point["reason"] or "Kein Wert für diese Periode"
    elif other.get("value") is None:
        reason = missing
    else:
        try:
            value = operation(point["value"], other["value"])
            if not isfinite(value):
                raise NotApplicable("Ergebnis ist nicht endlich")
        except NotApplicable as error:
            reason, value = str(error), None
    return {
        "value": value,
        "unit": unit,
        "derived": point["derived"] or other.get("derived", False),
        "confirmed": all(confirmed) if confirmed else None,
        "source": " + ".join(sorted(sources)),
        "reason": reason,
        "accessions": list(dict.fromkeys([*point["accessions"], *other.get("accessions", [])])),
    }


def _prior(days: list[date], end: date, months: int = 12) -> date | None:
    year, month = divmod(end.year * 12 + end.month - 1 - months, 12)
    target = date(year, month + 1, min(end.day, monthrange(year, month + 1)[1]))
    index = bisect_left(days, target)
    nearest = min(days[max(0, index - 1) : index + 1], key=lambda day: abs((day - target).days))
    return nearest if abs((nearest - target).days) <= 14 else None


def add_conversions(series: list[dict], basis: dict) -> None:
    denominators_by_metric = {
        (row["metric"], cadence, point["end"], row["unit"]): point
        for row in series
        if row.get("metric") in {"revenue", "assets"} and row["kind"] == "financial"
        for cadence, points in row["points"].items()
        for point in points
    }
    for row in series:
        unit = row["unit"]
        currency = len(unit) == 3 and unit.isascii() and unit.isalpha() and unit.isupper()
        quarters = {
            date.fromisoformat(point["end"]): point for point in row["points"].get("quarter", [])
        }
        quarter_days = sorted(quarters)
        for cadence, points in row["points"].items():
            values = {date.fromisoformat(point["end"]): point for point in points}
            days = sorted(values)
            for day_date, point in values.items():
                day = point["end"]
                denominators = basis.get(cadence, {}).get(day, {})
                sales = denominators_by_metric.get(("revenue", cadence, day, unit))
                if sales is None and (fact := denominators.get("revenue")) and fact["unit"] == unit:
                    sales = fact
                shares = denominators.get("diluted_shares")
                quarter_current = quarters.get(day_date, {**point, "value": None})
                quarter_prior = quarters.get(_prior(quarter_days, day_date, 3) or date.min)
                if cadence == "ltm":
                    quarter_current = point
                    quarter_prior = values.get(_prior(days, day_date, 3) or date.min)
                point["conversions"] = {
                    "growth": _conversion(
                        point,
                        values.get(_prior(days, day_date) or date.min),
                        "%",
                        growth,
                        "Kein Vorjahreswert",
                    ),
                    "quarter_growth": _conversion(
                        quarter_current,
                        quarter_prior,
                        "%",
                        growth,
                        "Kein Vorquartalswert",
                    ),
                    "asset_share": _conversion(
                        point,
                        denominators_by_metric.get(("assets", cadence, day, unit))
                        if currency
                        else None,
                        "%",
                        percentage,
                        "Keine Bilanzsumme derselben Periode in dieser Währung",
                    ),
                    "margin": _conversion(
                        point,
                        sales if currency else None,
                        "%",
                        percentage,
                        "Kein Umsatz derselben Periode in dieser Währung"
                        if currency
                        else "Marge erfordert einen Geldbetrag",
                    ),
                    "per_share": _conversion(
                        point,
                        shares if currency else None,
                        f"{unit}/shares",
                        quotient,
                        "Keine verwässerte Aktienanzahl derselben Periode"
                        if currency
                        else "Umrechnung je Aktie erfordert einen Geldbetrag",
                    ),
                }
