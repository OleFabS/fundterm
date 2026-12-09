from collections.abc import Iterator
from datetime import date, timedelta

from fundterm import text
from fundterm.providers.sec.concepts import BANK_CONCEPTS, CONCEPTS, SUPPORT_CONCEPTS
from fundterm.providers.sec.normalize import duration, fiscal_period, normalize
from fundterm.services.statement_templates import bank_issuer, statement_templates
from fundterm.services.statement_values import complete_statement_rows

FLOW_METRICS = {concept.metric for concept in CONCEPTS if concept.kind == "flow"}
YTD_MONTHS = {"quarter": 3, "half": 6, "nine_months": 9}


def trailing_twelve_months(rows: list[dict]) -> dict | None:
    annual = [row for row in rows if row["period"] == "annual"]
    if not annual:
        return None
    latest = max(annual, key=lambda row: row["end"])
    year_start = (date.fromisoformat(latest["end"]) + timedelta(days=1)).isoformat()
    subsequent = [row for row in rows if row["end"] > latest["end"]]
    if not subsequent:
        return None
    end = max(row["end"] for row in subsequent)
    current = {
        (row["metric"], row["unit"]): row
        for row in subsequent
        if row["end"] == end
        and row["start"] == year_start
        and row["period"] in YTD_MONTHS
        and row["metric"] in FLOW_METRICS
        and not row["derived"]
    }
    prior = {
        (row["metric"], row["unit"], row["start"], row["period"]): row
        for row in rows
        if row["period"] in YTD_MONTHS and not row["derived"]
    }
    values = [
        {
            **row,
            "period": "ltm",
            "fiscal_quarter": None,
            "derived": True,
            "derivation": {
                "operation": "ltm",
                "formula": text.VALUE_AT_PERIOD_END.format(end),
                "periods": [[row["end"], row["end"]]],
                "tags": [row["tag"]],
            },
        }
        for row in subsequent
        if row["end"] == end and row["period"] == "instant"
    ]
    for full in annual:
        if full["end"] != latest["end"] or full["metric"] not in FLOW_METRICS:
            continue
        key = (full["metric"], full["unit"])
        ytd = current.get(key)
        if ytd is None:
            continue
        previous = prior.get((*key, full["start"], ytd["period"]))
        if previous is None or abs(duration(ytd) - duration(previous)) > 7:
            continue
        months = YTD_MONTHS[ytd["period"]]
        year = full["fiscal_year"] or date.fromisoformat(full["end"]).year
        inputs = (full, ytd, previous)
        values.append(
            {
                **ytd,
                "period": "ltm",
                "fiscal_quarter": None,
                "start": (date.fromisoformat(previous["end"]) + timedelta(days=1)).isoformat(),
                "value": full["value"] + ytd["value"] - previous["value"],
                "derived": True,
                "accessions": list(
                    dict.fromkeys(acc for row in inputs for acc in row["accessions"])
                ),
                "derivation": {
                    "operation": "ltm",
                    "formula": text.LTM_BRIDGE.format(year, months, year + 1, months, year),
                    "periods": [[row["start"], row["end"]] for row in inputs],
                    "tags": [row["tag"] for row in inputs],
                },
            }
        )
    return {"end": end, "values": values}


LTM_PER_SHARE = {"eps_basic", "eps_diluted", "dividend_per_share"}
LTM_SHARE_COUNTS = {"basic_shares", "diluted_shares"}


def _source_accessions(fact: dict) -> Iterator[str]:
    yield from (accession for accession in fact.get("accessions", []) if accession)
    for component in fact.get("components", []):
        yield from _source_accessions(component)


def ltm_share_rows(rows: list[dict], end: str, basis: dict[str, dict]) -> list[dict]:
    """Build share metrics at the statement LTM date using discrete reported quarters."""
    series: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        metric = row["metric"]
        if metric in LTM_PER_SHARE | LTM_SHARE_COUNTS and row["end"] <= end:
            series.setdefault((metric, row["unit"]), []).append(row)
    result = []
    for (metric, unit), history in series.items():
        fact = basis.get(metric) if metric in LTM_PER_SHARE else None
        if fact and fact["unit"] == unit:
            components = fact.get("components") or [fact]
            result.append(
                {
                    **max(history, key=lambda row: row["end"]),
                    "end": end,
                    "period": "ltm",
                    "fiscal_quarter": None,
                    "start": fact.get("start"),
                    "value": fact["value"],
                    "reason": None,
                    "derived": True,
                    "source": fact["source"],
                    "accessions": list(dict.fromkeys(_source_accessions(fact))),
                    "derivation": {
                        "operation": "ltm",
                        "formula": fact.get("formula") or text.REPORTED_FISCAL_YEAR_VALUE,
                    },
                    "inputs": components,
                }
            )
            continue
        by_end: dict[str, dict] = {}
        for quarter in sorted(
            history, key=lambda row: (not row.get("derived"), row.get("filed") or "")
        ):
            if quarter["period"] == "quarter" and quarter["value"] is not None:
                by_end[quarter["end"]] = quarter
        inputs = [by_end[day] for day in sorted(by_end)[-4:]]
        count = metric in LTM_SHARE_COUNTS
        if count:
            inputs = inputs[-1:]
        valid = len(inputs) == (1 if count else 4) and inputs[-1]["end"] == end
        valid = valid and all(
            70 <= (date.fromisoformat(right["end"]) - date.fromisoformat(left["end"])).days <= 110
            for left, right in zip(inputs, inputs[1:], strict=False)
        )
        template = inputs[-1] if inputs else max(history, key=lambda row: row["end"])
        reason = (
            text.LATEST_QUARTERLY_SHARE_COUNT_UNAVAILABLE
            if count
            else text.FOUR_CONSECUTIVE_QUARTERLY_VALUES_ARE_REQUIRED
        )
        result.append(
            {
                **template,
                "end": end,
                "period": "ltm",
                "start": inputs[0].get("start") if valid else None,
                "fiscal_quarter": None,
                "value": sum(row["value"] for row in inputs) if valid else None,
                "reason": None if valid else reason,
                "derived": valid,
                "accessions": list(
                    dict.fromkeys(acc for row in inputs for acc in row.get("accessions", []))
                )
                if valid
                else [],
                "derivation": {
                    "operation": "ltm",
                    "formula": text.LATEST_QUARTERLY_SHARE_COUNT
                    if count
                    else text.SUM_OF_THE_LAST_FOUR_QUARTERS,
                    "periods": [[row.get("start") or row["end"], row["end"]] for row in inputs],
                    "tags": [row["tag"] for row in inputs if row.get("tag")],
                }
                if valid
                else None,
            }
        )
    return result


def financials(
    payload: dict, foreign: bool, fiscal_year_end: str = "", *, sic: str | None = None
) -> dict:
    templates = statement_templates(sic)
    concepts = (
        (*CONCEPTS, *SUPPORT_CONCEPTS, *BANK_CONCEPTS)
        if bank_issuer(sic)
        else (*CONCEPTS, *SUPPORT_CONCEPTS)
    )
    rows = normalize(payload, fiscal_year_end, concepts=concepts, include_ytd=True)
    ltm = trailing_twelve_months(rows)
    rows = [row for row in rows if row["period"] not in {"half", "nine_months"}]
    if foreign:
        annual_ends = {row["end"] for row in rows if row["period"] == "annual"}
        rows = [
            row
            for row in rows
            if row["period"] == "annual"
            or (row["period"] == "instant" and row["end"] in annual_ends)
        ]
    visible = {row.metric for template in templates.values() for row in template}
    rows = [row for row in complete_statement_rows(rows, templates) if row["metric"] in visible]
    if ltm:
        ltm["values"] = [
            row
            for row in complete_statement_rows(ltm["values"], templates)
            if row["metric"] in visible
        ]
    return {
        "values": rows,
        "ltm": ltm,
        "source": "SEC",
        "foreign_issuer": foreign,
        "quarterly_note": text.NO_QUARTERLY_DATA if foreign else None,
        "hint": None if rows else text.NO_USABLE_XBRL_FINANCIAL_DATA_FROM_THE_SEC,
    }


def with_quarterly(
    sec: dict, yahoo: dict, fiscal_year_end: str = "", *, sic: str | None = None
) -> dict:
    anchors = sorted(
        {
            (row["start"], row["end"])
            for row in sec["values"]
            if row["period"] == "annual" and row.get("start")
        }
    )
    quarterly = []
    for row in yahoo["values"]:
        year, quarter, year_end = fiscal_period(row, anchors, fiscal_year_end)
        quarterly.append(
            {
                **row,
                "fiscal_year": year,
                "fiscal_quarter": quarter,
                "fiscal_year_end": year_end,
            }
        )
    quarterly = complete_statement_rows(quarterly, statement_templates(sic))
    return {
        **sec,
        "values": sorted(
            [*sec["values"], *quarterly],
            key=lambda row: (row["end"], row["metric"], row["period"], row["unit"]),
        ),
        "hint": None if quarterly else sec["hint"],
        "quarterly_note": None if quarterly else text.NO_QUARTERLY_VALUES_FROM_YAHOO,
        "quarterly_stale": yahoo["stale"],
    }
