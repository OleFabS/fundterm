"""Adapt reported series to the chart API without calculating the source figures."""

import json
from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from math import isfinite

from fundterm import text
from fundterm.kpi.documents import quarter_end_of
from fundterm.services.chart_conversions import add_conversions
from fundterm.services.financials import ltm_share_rows
from fundterm.services.segments import counts_toward_total
from fundterm.services.statement_templates import statement_templates
from fundterm.services.valuation import VALUATIONS

CADENCES = ("annual", "quarter", "ltm")


def point(row: dict, *, source: str = "SEC", **details: object) -> dict:
    end = date.fromisoformat(row["end"]).isoformat()
    value = row["value"]
    if value is not None and (not isinstance(value, (int, float)) or not isfinite(value)):
        raise ValueError(text.INVALID_SERIES_VALUE)
    return {
        "end": end,
        "calendar_quarter": quarter_end_of(end),
        "value": value,
        "derived": row.get("derived", False),
        "confirmed": None,
        "source": row.get("source") or source,
        "reason": row.get("reason"),
        "accessions": row.get("accessions", []),
        **details,
    }


@contextmanager
def _optional_values(warnings: list[str], section: str) -> Iterator[None]:
    try:
        yield
    except Exception:
        warning = text.SECTION_PARTIALLY_UNAVAILABLE.format(section)
        if warning not in warnings:
            warnings.append(warning)


def _add(series: dict, cadence: str, row: dict, converted: dict) -> None:
    cells = series["points"][cadence]
    previous = cells.get(row["end"])
    rank = (not converted["derived"], row.get("filed") or "")
    if previous is None or rank > previous[0]:
        cells[row["end"]] = rank, converted


def _identity(*parts: str) -> str:
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def _kpi_end(
    row: dict, fiscal: dict[str, str], filings: dict[str, str], known: dict[str, str]
) -> tuple[str, bool]:
    period = row["period"]
    if "-Q" not in period:
        return period, False
    if end := row.get("period_end") or filings.get(row["document"]) or fiscal.get(period):
        return end, False
    if end := known.get(period):
        return end, True
    year, quarter = period.split("-Q")
    month = int(quarter) * 3
    return date(int(year), month, monthrange(int(year), month)[1]).isoformat(), True


def _add_estimate_points(catalog: dict[str, dict], estimates: dict) -> None:
    source = estimates.get("source") or "Yahoo · earningsTrend"
    observed = estimates.get("date")
    mappings = (
        ("annual", "revenue", "revenue", False),
        ("annual", "eps", "eps_diluted", True),
        ("quarter", "quarterly_revenue", "revenue", False),
        ("quarter", "quarterly_eps", "eps_diluted", True),
    )
    for cadence, field, metric, per_share in mappings:
        entries = sorted(
            (entry for entry in (estimates.get(field) or []) if entry.get("end")),
            key=lambda entry: entry["end"],
        )
        for entry in entries:
            raw_end = entry.get("end")
            raw_unit = entry.get("unit")
            value = entry.get("value")
            if not raw_end or not raw_unit or value is None:
                continue
            unit = f"{raw_unit}/shares" if per_share else raw_unit
            row = catalog.get(f"financial:{metric}:{unit}")
            if row is None:
                continue
            try:
                end_date = date.fromisoformat(raw_end)
            except ValueError:
                continue
            reported_dates = [
                date.fromisoformat(day)
                for day, (_, item) in row["points"][cadence].items()
                if not item.get("estimate")
            ]
            if reported_dates and (
                end_date <= max(reported_dates)
                or any(abs((end_date - existing).days) <= 14 for existing in reported_dates)
            ):
                continue
            details: dict[str, object] = {"estimate": True}
            if entry.get("analysts") is not None:
                details["analysts"] = entry["analysts"]
            if entry.get("low") is not None:
                details["estimate_low"] = entry["low"]
            if entry.get("high") is not None:
                details["estimate_high"] = entry["high"]
            if observed:
                details["observed"] = observed
            _add(
                row,
                cadence,
                {"end": end_date.isoformat()},
                point(
                    {"end": end_date.isoformat(), "value": value, "source": source},
                    source=source,
                    **details,
                ),
            )


def build_catalog(
    issuer: dict,
    financials: dict,
    segments: dict,
    kpis: list[dict],
    ratios: dict,
    *,
    basis: dict | None = None,
    kpi_entries: list[dict] | None = None,
    estimates: dict | None = None,
) -> dict:
    catalog: dict[str, dict] = {}
    warnings: list[str] = []

    def series(key: str, kind: str, name: str, unit: str, **details: object) -> dict:
        return catalog.setdefault(
            key,
            {
                "id": key,
                "kind": kind,
                "name": name,
                "unit": unit,
                "points": {cadence: {} for cadence in CADENCES},
                **details,
            },
        )

    financial_rows = financials["values"]
    templates = statement_templates(issuer.get("sic"))
    template_rows = {
        row.metric: (statement, order, row)
        for statement, template in templates.items()
        for order, row in enumerate(template)
    }
    fiscal: dict[str, str] = {}
    known: dict[str, str] = {}
    ltm = financials.get("ltm") or {}
    ltm_values = ltm.get("values", [])
    ltm_end = ltm.get("end")
    if not ltm_end:
        annual_end = max(
            (row["end"] for row in financial_rows if row["period"] == "annual"), default=""
        )
        quarter_end = max(
            (row["end"] for row in financial_rows if row["period"] == "quarter"), default=""
        )
        if annual_end and quarter_end > annual_end:
            ltm_end = quarter_end
    if ltm_end:
        existing = {(row["metric"], row["unit"], row["end"]) for row in ltm_values}
        ltm_values = [
            *ltm_values,
            *(
                row
                for row in ltm_share_rows(
                    financial_rows, ltm_end, (basis or {}).get("ltm", {}).get(ltm_end, {})
                )
                if (row["metric"], row["unit"], row["end"]) not in existing
            ),
        ]
    for value in [*financial_rows, *ltm_values]:
        metric, unit, period = value["metric"], value["unit"], value["period"]
        if period == "quarter":
            known[quarter_end_of(value["end"])] = value["end"]
            if value.get("fiscal_year") and value.get("fiscal_quarter"):
                fiscal[f"{value['fiscal_year']}-Q{value['fiscal_quarter']}"] = value["end"]
        statement, order, template_row = template_rows.get(metric, (None, None, None))
        row = series(
            f"financial:{metric}:{unit}",
            "financial",
            template_row.name if template_row else metric,
            unit,
            metric=metric,
            statement=value.get("statement") or statement,
            order=order,
            total=template_row.total if template_row else False,
            parent=f"financial:{template_row.parent}:{unit}"
            if template_row and template_row.parent
            else None,
        )
        if period == "instant":
            if not financials.get("foreign_issuer"):
                _add(
                    row,
                    "quarter",
                    value,
                    point(
                        value,
                        tag=value.get("tag"),
                        namespace=value.get("namespace"),
                        derivation=value.get("derivation"),
                    ),
                )
            if value["end"] == value.get("fiscal_year_end"):
                _add(
                    row,
                    "annual",
                    value,
                    point(
                        value,
                        tag=value.get("tag"),
                        namespace=value.get("namespace"),
                        derivation=value.get("derivation"),
                    ),
                )
        elif period in CADENCES:
            _add(
                row,
                period,
                value,
                point(
                    value,
                    tag=value.get("tag"),
                    namespace=value.get("namespace"),
                    derivation=value.get("derivation"),
                    **({"inputs": value["inputs"]} if value.get("inputs") else {}),
                ),
            )

    if estimates:
        with _optional_values(warnings, text.RATIOS):
            _add_estimate_points(catalog, estimates)

    for row in catalog.values():
        parent = row["parent"]
        while parent and parent not in catalog:
            _, metric, unit = parent.split(":", 2)
            ancestor = template_rows[metric][2].parent
            parent = f"financial:{ancestor}:{unit}" if ancestor else None
        row["parent"] = parent

    blocks = segments.get("blocks") or []
    counts = Counter(block.get("title") for block in blocks if isinstance(block, dict))
    for block in blocks:
        with _optional_values(warnings, text.SEGMENTS):
            group = block["title"]
            group_key = _identity(
                *(
                    block.get(field) or ""
                    for field in ("tag", "axis", "fixed_axis", "fixed_member", "title")
                )
            )
            for item in [*block["rows"], block["total"]]:
                total = item is block["total"]
                for value in item["values"]:
                    with _optional_values(warnings, text.SEGMENTS):
                        unit = value.get("unit") or ""
                        parts = ["segment", group, item["label"], unit, "total" if total else "row"]
                        if counts[group] > 1:
                            parts.append(group_key)
                        key = _identity(*parts)
                        row = series(
                            key,
                            "segment",
                            text.segment_label(item["label"]),
                            unit,
                            group=text.segment_label(group),
                            group_key=group_key,
                            total=total,
                        )
                        _add(
                            row,
                            value["period"],
                            value,
                            point(
                                value,
                                axis=value.get("axis"),
                                member=value.get("member"),
                                fixed_axis=value.get("fixed_axis"),
                                fixed_member=value.get("fixed_member"),
                                stack_component=not total and counts_toward_total(item, value),
                            ),
                        )

    filings = {
        filing["accessionNumber"]: filing["reportDate"]
        for filing in issuer.get("filings", [])
        if filing.get("reportDate")
        and filing.get("form", "").removesuffix("/A") in {"10-K", "10-Q", "20-F", "40-F"}
    }
    units_by_kpi: dict[str, set[str]] = defaultdict(set)
    for value in kpis:
        if isinstance(value, dict) and value.get("name") and value.get("unit"):
            units_by_kpi[value["name"]].add(value["unit"])
    for entry in kpi_entries or []:
        with _optional_values(warnings, "KPIs"):
            name, unit = entry["name"], entry.get("unit") or ""
            if not units_by_kpi[name] or unit in units_by_kpi[name]:
                series(_identity("kpi", name, unit), "kpi", name, unit)
            if unit and not units_by_kpi[name]:
                units_by_kpi[name].add(unit)

    for value in kpis:
        with _optional_values(warnings, "KPIs"):
            name, unit = value["name"], value.get("unit") or ""
            if not unit and len(units_by_kpi[name]) == 1:
                unit = next(iter(units_by_kpi[name]))
            end, estimated = _kpi_end(value, fiscal, filings, known)
            row = series(_identity("kpi", name, unit), "kpi", name, unit)
            status = value["status"]
            amount = value["value"]
            raw_percent = (
                value.get("prompt_version") == "kpi-extract-3" and status == "unbestaetigt"
            )
            if unit == "%" and amount is not None and not raw_percent:
                amount *= 100
            _add(
                row,
                "quarter",
                {"end": end},
                point(
                    {**value, "end": end, "value": amount},
                    confirmed={"bestaetigt": True, "unbestaetigt": False}.get(status),
                    status=status,
                    document=value.get("document"),
                    document_url=value.get("document_url"),
                    quote=value.get("quote"),
                    estimated_end=estimated,
                    reported_period=value["period"],
                ),
            )

    for cadence, rows in ratios.items():
        for item in rows:
            with _optional_values(warnings, text.RATIOS):
                row = series(
                    f"ratio:{item['key']}",
                    "ratio",
                    item["name"],
                    item.get("unit") or "",
                    metric=item["key"],
                    section=item.get("group"),
                    formula=item.get("formula"),
                    observation=item.get("observation", False),
                    daily=item["key"] in VALUATIONS,
                )
                values = [("period", value) for value in item.get("cells") or []]
                if item.get("current"):
                    values.append(("current", item["current"]))
                values.extend((key, value) for key, value in item.get("consensus", {}).items())
                for kind, value in values:
                    with _optional_values(warnings, text.RATIOS):
                        inputs = value.get("inputs", [])
                        sources = dict.fromkeys(
                            part["source"] for part in inputs if part.get("source")
                        )
                        accessions = list(
                            dict.fromkeys(
                                acc for part in inputs for acc in part.get("accessions", []) if acc
                            )
                        )
                        converted = point(
                            value,
                            source=" + ".join(sources),
                            inputs=inputs,
                            basis_start=value.get("basis_start"),
                            basis_end=value.get("basis_end"),
                            convention=value.get("convention"),
                            quote_end=value.get("quote_end"),
                            accessions=accessions,
                        )
                        if kind == "current":
                            row["current"] = {**converted, "conversions": {}}
                        elif kind == "period":
                            _add(row, cadence, value, converted)
                        else:
                            row.setdefault("consensus", {})[kind] = {
                                **converted,
                                "conversions": {},
                                "fiscal_end": value["fiscal_end"],
                            }

    if estimates:
        with _optional_values(warnings, text.RATIOS):
            _add_estimate_points(catalog, estimates)

    for row in catalog.values():
        row["points"] = {
            cadence: [item[1] for _, item in sorted(cells.items())]
            for cadence, cells in row["points"].items()
        }
    warnings.extend(add_conversions(list(catalog.values()), basis or {}))
    statement_order = {key: i for i, key in enumerate(templates)}
    ordered = sorted(
        catalog.values(),
        key=lambda row: (
            0 if row["kind"] == "financial" else 1,
            statement_order.get(row.get("statement") or "", len(statement_order)),
            row.get("order") if row.get("order") is not None else -1,
        ),
    )
    return {
        "ticker": issuer["ticker"],
        "name": issuer.get("name"),
        "fiscal_year_end": issuer.get("fiscal_year_end"),
        "series": ordered,
        "warnings": list(dict.fromkeys(warnings)),
        "financial_notes": {
            key: financials[key]
            for key in ("stale", "fetched_at", "quarterly_note", "quarterly_stale", "hint")
            if key in financials
        },
    }
