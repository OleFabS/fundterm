"""Normalize SEC durations; filing fiscal labels describe filings, not comparative facts."""

from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from math import isclose
from typing import Any

from fundterm.providers.sec.concepts import CONCEPTS, Concept

PERIODIC_FORMS = {"10-K", "10-Q", "20-F", "40-F"}


def filing_rank(fact: dict) -> tuple[bool, str, str]:
    form = fact.get("form", "").removesuffix("/A")
    return form in PERIODIC_FORMS, fact.get("filed", ""), fact.get("accn", "")


def duration(row: dict) -> int:
    if not row.get("start"):
        return 0
    return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days + 1


def period(row: dict) -> str | None:
    start = row.get("start")
    return period_for_dates(start, row["end"]) if start else "instant"


@lru_cache(maxsize=16384)
def period_for_dates(start: str, end: str) -> str | None:
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if days == 0:
        return "instant"
    if 70 <= days <= 110:
        return "quarter"
    if 160 <= days <= 200:
        return "half"
    if 250 <= days <= 290:
        return "nine_months"
    if 350 <= days <= 380:
        return "annual"
    return None


def quarter_of(days: int) -> int:
    return min(4, max(1, round(days / 91)))


def nominal_fiscal_year(end: date, fiscal_year_end: str = "") -> int | None:
    """Use the nominal closing year when the dates are within a week."""
    if not fiscal_year_end:
        return end.year
    if (
        len(fiscal_year_end) != 4
        or not fiscal_year_end.isascii()
        or not fiscal_year_end.isdecimal()
    ):
        return None
    month, day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:])
    try:
        date(2000, month, day)  # Validate MMDD in a leap year.
    except ValueError:
        return None
    for year in (end.year - 1, end.year, end.year + 1):
        try:
            close = date(year, month, day)
        except ValueError:
            continue
        if abs((end - close).days) <= 7:
            return year
    return end.year


def fiscal_period(
    row: dict, anchors: list[tuple[str, str]], fiscal_year_end: str = ""
) -> tuple[int | None, int | None, str | None]:
    end = date.fromisoformat(row["end"])
    candidates = [
        (start, finish)
        for start, finish in anchors
        if start <= row["end"] <= finish and (not row.get("start") or start <= row["start"])
    ]
    if candidates:
        start, finish = candidates[0]
        quarter = quarter_of((end - date.fromisoformat(start)).days + 1)
        close = date.fromisoformat(finish)
        return nominal_fiscal_year(close, fiscal_year_end), quarter, finish
    previous = [
        (start, finish)
        for start, finish in anchors
        if 0 < (end - date.fromisoformat(finish)).days <= 380
    ]
    if previous:
        _, finish = max(previous, key=lambda anchor: anchor[1])
        elapsed = (end - date.fromisoformat(finish)).days
        close = date.fromisoformat(finish)
        year = nominal_fiscal_year(close, fiscal_year_end)
        return year + 1 if year is not None else None, quarter_of(elapsed), None
    return None, None, None


def _normalize_filing_signs(
    facts: list[dict], unique: dict[tuple[str | None, str], dict]
) -> dict[tuple[str | None, str], Any]:
    """Align older filings whose sign convention was inverted in later comparative filings."""
    adjusted = {key: fact["val"] for key, fact in unique.items()}
    by_accn: dict[str, dict[tuple[str | None, str], dict]] = {}
    for fact in facts:
        accn = fact.get("accn")
        key = (fact.get("start"), fact["end"])
        if not accn or key not in unique:
            continue
        accn_facts = by_accn.setdefault(accn, {})
        old = accn_facts.get(key)
        if old is None or filing_rank(fact) > filing_rank(old):
            accn_facts[key] = fact
    if len(by_accn) < 2:
        return adjusted
    ordered = sorted(
        by_accn.items(),
        key=lambda item: max(filing_rank(fact) for fact in item[1].values()),
        reverse=True,
    )
    for accn, accn_facts in ordered:
        overlaps = []
        for key, fact in accn_facts.items():
            winner = unique[key]
            if filing_rank(winner) <= filing_rank(fact):
                continue
            v_old = fact.get("val")
            v_ref = adjusted[key]
            if v_old and v_ref:
                overlaps.append((v_old, v_ref))
        if (
            overlaps
            and all(v_old * v_ref < 0 for v_old, v_ref in overlaps)
            and any(isclose(v_old, -v_ref, rel_tol=1e-6) for v_old, v_ref in overlaps)
        ):
            for key in accn_facts:
                if unique[key].get("accn") == accn and adjusted[key]:
                    adjusted[key] = -adjusted[key]
    return adjusted


def _drop_implausible_eps(output: dict[tuple, dict]) -> None:
    """Drop EPS facts that are orders-of-magnitude outliers against the paired basic/diluted EPS."""
    pairs: dict[tuple, dict[str, tuple]] = {}
    for key in list(output):
        metric, unit, start, end, period_kind = key
        if metric in {"eps_basic", "eps_diluted"}:
            pairs.setdefault((unit, start, end, period_kind), {})[metric] = key
    for pair in pairs.values():
        basic_key = pair.get("eps_basic")
        diluted_key = pair.get("eps_diluted")
        if basic_key is None or diluted_key is None:
            continue
        vb = output[basic_key]["value"]
        vd = output[diluted_key]["value"]
        if vb is None or vd is None:
            continue
        if abs(vd) > max(10 * abs(vb), 10.0) or (vb < -0.01 and vd > 1.0):
            output.pop(diluted_key, None)
        elif abs(vb) > max(10 * abs(vd), 10.0):
            output.pop(basic_key, None)


def _is_midyear_10q_ttm(fact: dict, kind: str, fiscal_year_end: str) -> bool:
    """Reject 12-month trailing disclosures inside a 10-Q that do not end at fiscal year end."""
    if kind != "annual" or not fiscal_year_end:
        return False
    if fact.get("form", "").removesuffix("/A") != "10-Q":
        return False
    if (
        len(fiscal_year_end) != 4
        or not fiscal_year_end.isascii()
        or not fiscal_year_end.isdecimal()
    ):
        return False
    month, day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:])
    try:
        date(2000, month, day)
        end = date.fromisoformat(fact["end"])
    except ValueError:
        return False
    for year in (end.year - 1, end.year, end.year + 1):
        try:
            close = date(year, month, day)
        except ValueError:
            continue
        if abs((end - close).days) <= 14:
            return False
    return True


def normalize(
    payload: dict,
    fiscal_year_end: str = "",
    *,
    include_ytd: bool = False,
    concepts: tuple[Concept, ...] = CONCEPTS,
) -> list[dict[str, Any]]:
    all_facts = payload.get("facts", {})
    anchor_counts: Counter[tuple[str, str]] = Counter()
    selected: list[dict] = []
    for concept in concepts:
        by_period: dict[tuple, dict] = {}
        for namespace, tags in (("us-gaap", concept.gaap), ("ifrs-full", concept.ifrs)):
            for priority, tag in enumerate(tags):
                units = all_facts.get(namespace, {}).get(tag, {}).get("units", {})
                for unit, facts in units.items():
                    unique: dict[tuple[str | None, str], dict] = {}
                    for fact in facts:
                        fact_period = period(fact)
                        if fact_period is None:
                            continue
                        if _is_midyear_10q_ttm(fact, fact_period, fiscal_year_end):
                            continue
                        if concept.kind == "instant" and fact.get("start"):
                            continue
                        if concept.kind != "instant" and not fact.get("start"):
                            continue
                        key = (fact.get("start"), fact["end"])
                        old = unique.get(key)
                        if old is None or filing_rank(fact) > filing_rank(old):
                            unique[key] = fact
                    adjusted = (
                        _normalize_filing_signs(facts, unique) if concept.kind == "flow" else None
                    )
                    for key, fact in unique.items():
                        period_key = (unit, fact.get("start"), fact["end"])
                        rank = (priority, 0 if namespace == "us-gaap" else 1)
                        if period_key in by_period and by_period[period_key]["rank"] <= rank:
                            continue
                        by_period[period_key] = {
                            "metric": concept.metric,
                            "statement": concept.statement,
                            "kind": concept.kind,
                            "namespace": namespace,
                            "tag": tag,
                            "unit": unit,
                            "start": fact.get("start"),
                            "end": fact["end"],
                            "value": adjusted[key] if adjusted is not None else fact["val"],
                            "filed": fact.get("filed"),
                            "accessions": [fact.get("accn", "")],
                            "source": "SEC",
                            "derived": False,
                            "derivation": None,
                            "period": period(fact),
                            "rank": rank,
                        }
        for row in by_period.values():
            if row["period"] == "annual":
                anchor_counts[(row["start"], row["end"])] += 1
        selected.extend(by_period.values())

    anchors = sorted(anchor_counts, key=lambda anchor: (-anchor_counts[anchor], anchor[1]))
    output: dict[tuple, dict] = {}
    fiscal_dates: dict[tuple, tuple[int | None, int | None, str | None]] = {}

    def add(row: dict) -> None:
        key = (row["metric"], row["unit"], row["start"], row["end"], row["period"])
        row = {k: v for k, v in row.items() if k not in {"rank", "kind"}}
        span = (row["start"], row["end"])
        if span not in fiscal_dates:
            fiscal_dates[span] = fiscal_period(row, anchors, fiscal_year_end)
        year, quarter, year_end = fiscal_dates[span]
        row.update(
            fiscal_year=year,
            fiscal_quarter=quarter if row["period"] in {"quarter", "instant"} else None,
            fiscal_year_end=year_end,
        )
        if row["derived"] and quarter == 1:
            return
        if key not in output or not row["derived"]:
            output[key] = row

    series: dict[tuple, list[dict]] = {}
    for candidate in selected:
        series_key = (
            candidate["metric"],
            candidate["unit"],
            candidate["start"],
            candidate["period"],
        )
        series.setdefault(series_key, []).append(candidate)

    for row in selected:
        if row["period"] in {"instant", "quarter", "annual"} or (
            include_ytd and row["period"] in {"half", "nine_months"}
        ):
            add(row)
        if row["kind"] != "flow" or row["period"] not in {"half", "nine_months", "annual"}:
            continue
        prior_type = {"half": "quarter", "nine_months": "half", "annual": "nine_months"}[
            row["period"]
        ]
        previous = [
            candidate
            for candidate in series.get((row["metric"], row["unit"], row["start"], prior_type), [])
            if candidate["namespace"] == row["namespace"]
            and candidate["tag"] == row["tag"]
            and row["accessions"][0]
            and 70
            <= (date.fromisoformat(row["end"]) - date.fromisoformat(candidate["end"])).days
            <= 110
        ]
        if not previous:
            continue
        prefix = max(previous, key=lambda candidate: candidate["end"])
        quarter = {
            **row,
            "start": (date.fromisoformat(prefix["end"]) + timedelta(days=1)).isoformat(),
            "value": row["value"] - prefix["value"],
            "period": "quarter",
            "derived": True,
            "derivation": {
                "operation": "subtract",
                "periods": [[row["start"], row["end"]], [prefix["start"], prefix["end"]]],
                "tags": [row["tag"], prefix["tag"]],
            },
            "accessions": list(dict.fromkeys(row["accessions"] + prefix["accessions"])),
        }
        add(quarter)
    _drop_implausible_eps(output)
    return sorted(
        output.values(), key=lambda row: (row["end"], row["metric"], row["period"], row["unit"])
    )
