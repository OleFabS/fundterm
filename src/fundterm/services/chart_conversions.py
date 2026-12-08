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
    if not days:
        return None
    year, month = divmod(end.year * 12 + end.month - 1 - months, 12)
    target = date(year, month + 1, min(end.day, monthrange(year, month + 1)[1]))
    index = bisect_left(days, target)
    nearest = min(days[max(0, index - 1) : index + 1], key=lambda day: abs((day - target).days))
    return nearest if abs((nearest - target).days) <= 14 else None


def add_conversions(series: list[dict], basis: dict) -> list[str]:
    denominators_by_metric = {
        (row["metric"], cadence, point["end"], row.get("unit") or ""): point
        for row in series
        if row.get("metric") in {"revenue", "assets"} and row["kind"] == "financial"
        for cadence, points in row["points"].items()
        for point in points
    }
    warnings = []
    for row in series:
        for points in row["points"].values():
            for point in points:
                point["conversions"] = {}
        try:
            failed = _convert_series(row, basis, denominators_by_metric)
        except Exception:
            failed = True
        if failed:
            label = row.get("name") or row.get("metric") or "Unbenannte Reihe"
            warnings.append(f"Umrechnungen für {label} teilweise nicht verfügbar.")
    return warnings


def _convert_series(row: dict, basis: dict, denominators_by_metric: dict) -> bool:
    failed = False

    def convert(
        point: dict,
        other: dict | None,
        unit: str,
        operation: Callable[[float, float], float],
        missing: str,
    ) -> dict:
        nonlocal failed
        try:
            return _conversion(point, other, unit, operation, missing)
        except Exception:
            failed = True
            return {
                "value": None,
                "unit": unit,
                "derived": False,
                "confirmed": None,
                "source": "",
                "reason": "Umrechnung vorübergehend nicht verfügbar.",
                "accessions": [],
            }

    unit = row.get("unit") or ""
    currency = (
        isinstance(unit, str)
        and len(unit) == 3
        and unit.isascii()
        and unit.isalpha()
        and unit.isupper()
    )
    quarters = {
        date.fromisoformat(point["end"]): point for point in row["points"].get("quarter", [])
    }
    quarter_days = sorted(quarters)
    for cadence, points in row["points"].items():
        values = {date.fromisoformat(point["end"]): point for point in points}
        days = sorted(values)
        for day_date, point in values.items():
            try:
                day = point["end"]
                denominators = (basis.get(cadence) or {}).get(day) or {}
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
                    "growth": convert(
                        point,
                        values.get(_prior(days, day_date) or date.min),
                        "%",
                        growth,
                        "Kein Vorjahreswert",
                    ),
                    "quarter_growth": convert(
                        quarter_current,
                        quarter_prior,
                        "%",
                        growth,
                        "Kein Vorquartalswert",
                    ),
                    "asset_share": convert(
                        point,
                        denominators_by_metric.get(("assets", cadence, day, unit))
                        if currency
                        else None,
                        "%",
                        percentage,
                        "Keine Bilanzsumme derselben Periode in dieser Währung",
                    ),
                    "margin": convert(
                        point,
                        sales if currency else None,
                        "%",
                        percentage,
                        "Kein Umsatz derselben Periode in dieser Währung"
                        if currency
                        else "Marge erfordert einen Geldbetrag",
                    ),
                    "per_share": convert(
                        point,
                        shares if currency else None,
                        f"{unit}/shares",
                        quotient,
                        "Keine verwässerte Aktienanzahl derselben Periode"
                        if currency
                        else "Umrechnung je Aktie erfordert einen Geldbetrag",
                    ),
                }
            except Exception:
                failed = True
    return failed
