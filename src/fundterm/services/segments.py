"""Build SEC segment histories and reconcile them with consolidated facts."""

import asyncio
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import chain, combinations
from xml.etree.ElementTree import ParseError

from fundterm import text
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.instances import precision
from fundterm.providers.sec.normalize import (
    PERIODIC_FORMS,
    filing_rank,
    fiscal_period,
    normalize,
    period,
)
from fundterm.providers.sec.segments import AXES, RECONCILIATION_MEMBERS, parse_segments
from fundterm.services.company import COMPANY_TTL, REVALIDATE_ERROR_TTL, CompanyService, served
from fundterm.services.financials import trailing_twelve_months

SEGMENTS_VERSION = 12
# These titles and generated row labels also form persisted chart selection IDs.
TITLES = {
    ("revenue", "business"): "Umsatz nach Segment",
    ("revenue", "product"): "Umsatz nach Produkt/Plattform",
    ("revenue", "region"): "Umsatz nach Region",
}


def _incomplete_breakdown_warning(mismatches: list[dict]) -> str | None:
    labels = []
    for value in sorted(mismatches, key=lambda value: (value["end"], value["period"])):
        year = value["fiscal_year"]
        day = datetime.fromisoformat(value["end"])
        end = f"{day:%b} {day.day}, {day.year}"
        if value["period"] == "ltm":
            label = text.LTM_THROUGH.format(end)
        elif value["period"] == "annual":
            label = text.FISCAL_YEAR.format(year) if year else text.FISCAL_YEAR_ENDING.format(end)
        elif year and value.get("fiscal_quarter"):
            label = f"Q{value['fiscal_quarter']} {year}"
        else:
            label = text.QUARTER_ENDING.format(end)
        if label not in labels:
            labels.append(label)
    if not labels:
        return None
    periods = text.AND.join(filter(None, (", ".join(labels[:-1]), labels[-1])))
    return text.INCOMPLETE_SEGMENT_BREAKDOWN.format(periods)


def _segment_fact_rank(fact: dict) -> tuple:
    return filing_rank(fact), fact.get("operating_segments", False)


def _series(facts: list[dict], fiscal_year_end: str, anchors: list[tuple[str, str]]) -> list[dict]:
    # Feed the selected facts through the Financials duration and subtraction rules.
    selected: dict[tuple[str, str, str], dict] = {}
    for fact in facts:
        key = fact["unit"], fact["start"], fact["end"]
        if key not in selected or _segment_fact_rank(fact) >= _segment_fact_rank(selected[key]):
            selected[key] = fact
    units: dict[str, list[dict]] = defaultdict(list)
    for fact in selected.values():
        units[fact["unit"]].append(fact)
    payload = {"facts": {"us-gaap": {"Revenues": {"units": units}}}}
    rows = normalize(payload, fiscal_year_end, include_ytd=True)
    for row in rows:
        year, quarter, end = fiscal_period(row, anchors, fiscal_year_end)
        row.update(fiscal_year=year, fiscal_year_end=end)
        if row["period"] == "quarter":
            row["fiscal_quarter"] = quarter

    rows = [row for row in rows if not (row["derived"] and row["fiscal_quarter"] == 1)]
    ltm = trailing_twelve_months(rows)
    values = [row for row in rows if row["period"] in {"annual", "quarter"}]
    if ltm:
        values.extend(ltm["values"])
    for row in values:
        derivation = row["derivation"]
        periods = derivation["periods"] if derivation else [(row["start"], row["end"])]
        sources = [selected[row["unit"], start, end] for start, end in periods]
        source = sources[-1] if row["period"] == "ltm" else sources[0]
        row.update(
            tag=source["tag"],
            decimals=min((fact.get("decimals") for fact in sources), key=precision),
            namespace=source["tag"].split(":")[0],
            metric=source["metric"],
            axis=source["axis"],
            member=source["member"],
            fixed_axis=source["fixed_axis"],
            fixed_member=source["fixed_member"],
        )
        if derivation:
            derivation["tags"] = [fact["tag"] for fact in sources]
    return values


def _cell(value: dict) -> tuple:
    return value["unit"], value["period"], value["start"], value["end"]


def _precise_enough(parts: list[dict], target: dict) -> bool:
    return all(
        precision(part.get("decimals")) >= precision(target.get("decimals")) for part in parts
    )


def _without_imprecise_q4(values: list[dict], totals: dict[tuple, dict]) -> list[dict]:
    return [
        value
        for value in values
        if not (value["derived"] and value.get("fiscal_quarter") == 4)
        or _precise_enough([value], totals.get(_cell(value), {}))
    ]


def _latest(row: dict) -> tuple:
    if not row["values"]:
        return "", 0
    latest = max(row["values"], key=lambda value: (value["end"], value["period"] == "quarter"))
    return latest["end"], latest["value"]


def _name(label: str) -> str:
    return "".join(char for char in label.casefold().replace("&", "and") if char.isalnum())


def _root(name: str, parents: dict[str, str]) -> str:
    while name in parents:
        name = parents[name]
    return name


def _merge_member_labels(members: dict[str, list[dict]]) -> dict[str, list[dict]]:
    # Taxonomy updates can change a label without changing the QName. Join
    # those names as well as different QNames whose normalized labels agree.
    aliases: dict[str, str] = {}
    seen: dict[str, str] = {}
    for name, facts in members.items():
        for fact in facts:
            previous = seen.setdefault(fact["member"], name)
            if previous != name:
                first, second = _root(previous, aliases), _root(name, aliases)
                if first != second:
                    aliases[second] = first
    merged: dict[str, list[dict]] = defaultdict(list)
    for name, facts in members.items():
        merged[_root(name, aliases)].extend(facts)
    return merged


def _close(value: float, total: float) -> bool:
    return abs(value - total) <= abs(total) * 0.005


def counts_toward_total(row: dict, value: dict) -> bool:
    return value.get("parent", row["parent"]) is None and not value.get(
        "excluded_from_total", row.get("excluded_from_total")
    )


def _promote_children_of_empty_parents(rows: dict[str, dict]) -> None:
    by_member = {row["member"]: row for row in rows.values()}
    periods = {
        member: {_cell(value) for value in row["values"]} for member, row in by_member.items()
    }
    for row in rows.values():
        if row["parent"] is None:
            continue
        for value in row["values"]:
            parent = row["parent"]
            key = _cell(value)
            while parent is not None and key not in periods[parent]:
                parent = by_member[parent]["parent"]
            if parent != row["parent"]:
                value["parent"] = parent


def _without_unproven_quarters(
    rows: dict[str, dict], corporate: list[dict], derived_totals: dict[tuple, float]
) -> None:
    sums: dict[tuple, float] = defaultdict(float)
    derived_cells = set()
    # Rows that count toward the total, by (unit, end) of their annual value
    # and of their derived quarter, for metrics without a consolidated sum.
    annual_rows: dict[tuple, set[str]] = defaultdict(set)
    quarter_rows: dict[tuple, set[str]] = defaultdict(set)
    for name, row in rows.items():
        for value in row["values"]:
            if value["period"] == "annual" and counts_toward_total(row, value):
                annual_rows[value["unit"], value["end"]].add(name)
            if value["period"] == "quarter" and value["derived"]:
                key = _cell(value)
                derived_cells.add(key)
                if counts_toward_total(row, value):
                    sums[key] += value["value"]
                    quarter_rows[key].add(name)

    def proven(key: tuple) -> bool:
        if key not in sums:
            return False
        if derived_totals:
            return key in derived_totals and _close(sums[key], derived_totals[key])
        # Non-GAAP segment results such as Adjusted EBITDA have no consolidated
        # fact. A derived quarter then counts only when exactly the rows of the
        # annual layout derived it, so a layout change cannot mix filings.
        unit, _, _, end = key
        return quarter_rows[key] == annual_rows[unit, end]

    rejected = {key for key in derived_cells if not proven(key)}
    for values in [corporate, *(row["values"] for row in rows.values())]:
        values[:] = [
            value for value in values if not (value["derived"] and _cell(value) in rejected)
        ]


def _filing_values(members: dict[str, list[dict]]) -> dict[str, dict[str, dict[tuple, float]]]:
    filings: dict[str, dict[str, dict[tuple, float]]] = {}
    for name, facts in members.items():
        for fact in sorted(facts, key=_segment_fact_rank):
            values = filings.setdefault(fact["accn"], {}).setdefault(name, {})
            values[fact["unit"], fact["start"], fact["end"]] = fact["val"]
    return filings


def _hierarchy(
    members: dict[str, list[dict]], filings: dict[str, dict[str, dict[tuple, float]]]
) -> dict[str, str]:
    aliases = {fact["member"]: name for name, facts in members.items() for fact in facts}
    countries = {name for member, name in aliases.items() if member.startswith("country:")}
    parents: dict[str, str] = {}

    def add(child: str, parent: str) -> None:
        ancestor = parent
        while ancestor in parents:
            ancestor = parents[ancestor]
        if child != ancestor and child not in parents and parent not in countries:
            parents[child] = parent

    proposed: dict[str, set[str]] = defaultdict(set)
    for name, facts in members.items():
        for fact in sorted(facts, key=filing_rank, reverse=True):
            for member in fact.get("parents", []):
                if member in aliases and aliases[member] != name:
                    proposed[aliases[member]].add(name)

    for parent, children in proposed.items():
        names = {parent, *children}
        evidence = [
            sum(values[child][key] for child in children) == values[parent][key]
            for values in filings.values()
            if names <= values.keys()
            for key in set.intersection(*(set(values[name]) for name in names))
        ]
        if evidence and all(evidence):
            for child in sorted(children):
                add(child, parent)

    # The outer members appear in the same filing as their components.
    # Require the equality in every interval all of them share.
    for values in reversed(list(filings.values())):
        for parent, reference in values.items():
            for cell, total in reference.items():
                if total <= 0:
                    continue
                candidates = [
                    name
                    for name, series in values.items()
                    if name != parent and name not in parents and 0 < series.get(cell, 0) < total
                ]
                matching = _components(candidates, values, cell, total)
                for parts in matching:
                    common = reference.keys() & set.intersection(
                        *(set(values[name]) for name in parts)
                    )
                    if all(
                        sum(values[name][key] for name in parts) == reference[key] for key in common
                    ):
                        for child in parts:
                            add(child, parent)
                        break
    return parents


def _components(
    names: list[str], values: dict[str, dict[tuple, float]], cell: tuple, total: float
) -> Iterator[tuple[str, ...]]:
    for size in range(2, len(names) + 1):
        for parts in combinations(names, size):
            if sum(values[name][cell] for name in parts) == total:
                yield parts


def _period_subtotals(rows: dict[str, dict], total: list[dict], corporate: list[dict]) -> None:
    roots: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for row in rows.values():
        for value in row["values"]:
            if counts_toward_total(row, value):
                roots[_cell(value)][row["member"]] = value
    targets = {_cell(value): value["value"] for value in total}
    adjustments: dict[tuple, float] = defaultdict(float)
    for value in corporate:
        adjustments[_cell(value)] += value["value"]

    for key, values in roots.items():
        if not 3 <= len(values) <= 14:
            continue
        amount = sum(value["value"] for value in values.values())
        target = targets.get(key)
        if target is not None and _close(amount, target):
            continue
        relations = []
        for parent, value in values.items():
            subtotal = value["value"]
            if not subtotal:
                continue
            same_filing = [
                member
                for member, part in values.items()
                if member != parent and part["value"] and part["accessions"] == value["accessions"]
            ]
            # A matching sum can be coincidental. Prefer a relationship that
            # explains the company total or a reported reconciliation.
            if target is not None:
                before = amount - target
                after = before - subtotal
                if min(abs(after), abs(after + adjustments[key])) >= min(
                    abs(before), abs(before + adjustments[key])
                ):
                    continue
            elif len(same_filing) != len(values) - 1:
                continue
            matching = [
                members
                for size in range(2, len(same_filing) + 1)
                for members in combinations(same_filing, size)
                if sum(values[member]["value"] for member in members) == subtotal
            ]
            if len(matching) == 1 and (target is not None or len(matching[0]) == len(values) - 1):
                relations.append((parent, matching[0]))
        for parent, children in relations:
            group = {parent, *children}
            if any(
                group.intersection({other, *parts}) for other, parts in relations if parent != other
            ):
                continue
            for child in children:
                values[child]["parent"] = parent


def _partitions(
    members: dict[str, list[dict]],
    filings: dict[str, dict[str, dict[tuple, float]]],
    totals: list[dict],
    parents: dict[str, str],
) -> tuple[set[str], bool]:
    top = set(members) - parents.keys()
    countries = {
        name for name in top if any(f["member"].startswith("country:") for f in members[name])
    }
    oversized = False
    land: set[str] = set()
    observations = []
    for fact in sorted(totals, key=filing_rank, reverse=True):
        values = filings.get(fact["accn"], {})
        cell = fact["unit"], fact["start"], fact["end"]
        available = {
            name: values[name][cell] for name in sorted(top & values.keys()) if cell in values[name]
        }
        if len(available) > 14:
            oversized = True
            continue
        observations.append((available, fact["val"]))
        if not land:
            land = _partition(available, fact["val"], countries)
    if not land or oversized:
        return set(), oversized

    if countries:
        land.update(countries)
        # Earlier filings sometimes used one residual country line, such
        # as Non-US, instead of naming a second country.
        for available, total in observations:
            explicit = available.keys() & countries
            if len(explicit) != 1:
                continue
            country_total = sum(available[name] for name in explicit)
            land.update(
                name
                for name, value in available.items()
                if name not in explicit
                and any(
                    f["member"].split(":")[-1] in {"NonUsMember", "AllOtherCountriesMember"}
                    or "countries" in f["label"].casefold()
                    for f in members[name]
                )
                and _close(country_total + value, total)
            )
    return land, False


def _partition(values: dict[str, float], total: float, countries: set[str]) -> set[str]:
    if len(values) < 4 or not _close(sum(values.values()), total * 2):
        return set()
    for size in range(2, len(values) - 1):
        for names in combinations(values, size):
            land = set(names)
            regions = values.keys() - land
            if countries and (not land & countries or regions & countries):
                continue
            if _close(sum(values[name] for name in land), total) and _close(
                sum(values[name] for name in regions), total
            ):
                return land
    return set()


def _without_residuals(rows: dict[str, dict], total: list[dict]) -> dict[str, dict]:
    cells: dict[tuple, dict[str, float]] = defaultdict(dict)
    for name, row in rows.items():
        for value in row["values"]:
            if counts_toward_total(row, value) and value["period"] != "ltm" and value["value"]:
                cells[_cell(value)][name] = value["value"]
    used: set[str] = set()
    for target in total:
        values = cells.get(_cell(target), {})
        if not 2 <= len(values) <= 14:
            continue
        for size in range(2, len(values) + 1):
            for names in combinations(values, size):
                if sum(values[name] for name in names) == target["value"]:
                    used.update(names)
    if not used:
        return rows
    removed = {
        row["member"] for name, row in rows.items() if not row["parent"] and name not in used
    }
    return {
        name: row
        for name, row in rows.items()
        if row["member"] not in removed and row["parent"] not in removed
    }


def _row_values(rows: list[dict]) -> dict[tuple, dict[str, float]]:
    cells: dict[tuple, dict[str, float]] = defaultdict(dict)
    for row in rows:
        for value in row["values"]:
            cells[_cell(value)][_name(row["label"])] = value["value"]
    return cells


def _latest_layout(members: dict[str, list[dict]], totals: list[dict]) -> dict[str, list[dict]]:
    layouts: dict[tuple, dict[tuple, dict[str, dict]]] = defaultdict(lambda: defaultdict(dict))
    for name, series in members.items():
        for fact in series:
            key = fact["unit"], fact["start"], fact["end"]
            layouts[key][filing_rank(fact)][name] = fact
    consolidated = {}
    for fact in sorted(totals, key=filing_rank):
        consolidated[fact["unit"], fact["start"], fact["end"]] = fact["val"]

    latest = {}
    for key, filings in layouts.items():
        newest = max(filings)
        current = filings[newest]
        total = consolidated.get(key)
        if total is not None:
            reported = current
            if any(fact.get("expanded_consolidation") for fact in current.values()):
                reported = {
                    name: fact
                    for name, fact in current.items()
                    if fact["member"].split(":")[-1] not in RECONCILIATION_MEMBERS
                }
            # A newly readable comparative can replace a named component with a
            # consolidated adjustment. Keep the complete reported breakdown.
            adjustment_only = bool(reported and reported != current)
            if adjustment_only or not _close(sum(fact["val"] for fact in current.values()), total):
                for rank in sorted(filings, reverse=True):
                    earlier = filings[rank]
                    if (
                        reported.keys() < earlier.keys()
                        and all(
                            fact["val"] == earlier[name]["val"] for name, fact in reported.items()
                        )
                        and (
                            not adjustment_only
                            or not any(
                                fact["member"].split(":")[-1] in RECONCILIATION_MEMBERS
                                for fact in earlier.values()
                            )
                        )
                        and _close(sum(fact["val"] for fact in earlier.values()), total)
                    ):
                        newest = rank
                        break
        latest[key] = newest

    return {
        name: selected
        for name, series in members.items()
        if (
            selected := [
                fact
                for fact in series
                if filing_rank(fact) == latest[fact["unit"], fact["start"], fact["end"]]
            ]
        )
    }


def _remove_superseded_layouts(rows: dict[str, dict], total: list[dict]) -> None:
    # Comparative restatements can replace an entire layout while leaving
    # older facts in the history. Keep older layouts in periods where the
    # newer filing has no complete partition.
    latest: dict[tuple, list[tuple[str, dict]]] = defaultdict(list)
    for name, row in rows.items():
        if row["parent"] is None:
            for value in row["values"]:
                latest[_cell(value)].append((name, value))
    superseded: dict[str, set[tuple]] = defaultdict(set)
    for total_value in total:
        key = _cell(total_value)
        same_period = latest.get(key, [])
        if len(same_period) < 3 or _close(
            sum(value["value"] for _, value in same_period), total_value["value"]
        ):
            continue
        filed = max(value["filed"] or "" for _, value in same_period)
        recent = [(name, value) for name, value in same_period if value["filed"] == filed]
        if len(recent) < 2 or not _close(
            sum(value["value"] for _, value in recent), total_value["value"]
        ):
            continue
        recent_names = {name for name, _ in recent}
        for name, _ in same_period:
            if name not in recent_names:
                superseded[name].add(key)
    # An annual restatement can also invalidate a quarter derived from
    # a different breakdown of the prior nine months.
    annual_changes = {
        (unit, start, end)
        for keys in superseded.values()
        for unit, period_kind, start, end in keys
        if period_kind == "annual"
    }
    for name, row in list(rows.items()):
        keys = superseded.get(name, set())
        if row["parent"] is None:
            row["values"] = [
                value
                for value in row["values"]
                if _cell(value) not in keys
                and not any(
                    (value["unit"], start, end) in annual_changes
                    for start, end in (value["derivation"] or {}).get("periods", [])
                )
            ]
        if not row["values"] and not any(
            child["parent"] == row["member"] for child in rows.values()
        ):
            del rows[name]


def _complete(
    cells: dict[tuple, list[dict]], reference: dict, covered: set[str] | None = None
) -> bool:
    key = _cell(reference)
    current = cells.get(key, [])
    if not current:
        return False
    if covered is None:
        covered = {value["row"] for value in current}
    years = {"annual": 1, "quarter": 4}
    cadence = years.get(reference["period"])
    year = reference["fiscal_year"]
    if reference["period"] == "ltm":
        # A rolling period has no adjacent LTM column. Its constituent
        # fiscal year and current quarter tell us which rows are expected.
        expected = {
            value["row"]
            for other in cells.values()
            for value in other
            if value["unit"] == reference["unit"]
            and (
                (value["period"] == "quarter" and value["end"] == reference["end"])
                or (
                    value["period"] == "annual"
                    and reference["start"] <= value["end"] <= reference["end"]
                )
            )
        }
        return expected <= {value["row"] for value in current}
    if not cadence or year is None:
        return True

    def index(value: dict) -> int:
        return value["fiscal_year"] * cadence + (value.get("fiscal_quarter") or 0)

    neighbors = set()
    for other in cells.values():
        comparison = other[0]
        if (
            reference["period"] == "quarter"
            and comparison["unit"] == reference["unit"]
            and comparison["period"] in {"quarter", "annual"}
            and comparison["fiscal_year"] == year
        ):
            other_names = {value["row"] for value in other}
            if covered < other_names:
                return False
        for value in other:
            if (
                value["unit"] == reference["unit"]
                and value["period"] == reference["period"]
                and value["fiscal_year"] is not None
                and abs(index(value) - index(reference)) == 1
            ):
                neighbors.add(value["row"])
    return neighbors <= covered


def _validate_hierarchy(rows: dict[str, dict], total: list[dict]) -> list[dict]:
    children: dict[str, list[dict]] = defaultdict(list)
    cells = {
        row["member"]: {_cell(value): value for value in row["values"]} for row in rows.values()
    }
    for row in rows.values():
        if row["parent"]:
            children[row["parent"]].append(row)
    totals = {_cell(value): value["value"] for value in total}
    mismatches = []
    for parent, group in children.items():
        parent_cells = cells[parent]
        common = set(parent_cells).intersection(*(cells[row["member"]] for row in group))
        invalid = []
        for key in sorted(common):
            target = parent_cells[key]
            summed = sum(cells[row["member"]][key]["value"] for row in group)
            if summed != target["value"]:
                invalid.append((key, target, summed - target["value"]))
        for key, target, difference in invalid:
            roots_total = sum(
                cells[row["member"]].get(key, {}).get("value", 0)
                for row in rows.values()
                if row["parent"] is None
            )
            if key in totals and _close(roots_total, totals[key]):
                for row in group:
                    row["values"] = [value for value in row["values"] if _cell(value) != key]
            else:
                mismatches.append({**target, "difference": difference})
    return mismatches


def _reported_layout_from_another_filing(parts: list[dict], total: dict) -> bool:
    if len(parts) < 2 or total["derived"] or total["period"] == "ltm":
        return False
    sources = parts[0]["accessions"]
    return (
        len(sources) == 1
        and sources != total["accessions"]
        and all(part["accessions"] == sources and not part["derived"] for part in parts)
    )


def _reconcile(
    rows: dict[str, dict],
    total: list[dict],
    corporate: list[dict],
    result: bool,
    segment_revenue: bool = False,
) -> tuple[list[dict], list[dict], list[dict]]:
    cells: dict[tuple, list[dict]] = defaultdict(list)
    covered: dict[tuple, set[str]] = defaultdict(set)
    members = {row["member"]: name for name, row in rows.items()}
    for name, row in rows.items():
        for value in row["values"]:
            key = _cell(value)
            covered[key].add(name)
            if counts_toward_total(row, value):
                cells[key].append({**value, "row": name})
                if row["parent"] in members:
                    covered[key].add(members[row["parent"]])
    reported: dict[tuple, list[dict]] = defaultdict(list)
    for value in corporate:
        reported[_cell(value)].append(value)
    accepted = []
    derived = []
    mismatches = []
    for value in total:
        key = _cell(value)
        parts = cells.get(key, [])
        if not parts:
            continue
        summed = sum(part["value"] for part in parts)
        target = value["value"]
        adjustments = reported[key]
        adjustment_total = sum(part["value"] for part in adjustments)
        reported_bridge = bool(adjustments) and _close(summed + adjustment_total, target)
        if not (
            _complete(cells, value, covered[key])
            or (result and (reported_bridge or _reported_layout_from_another_filing(parts, value)))
        ):
            continue
        elimination = sum(
            part["value"]
            for part in adjustments
            if (part["member"] or "").split(":")[-1] == "IntersegmentEliminationMember"
        )
        reversed_total = adjustment_total - 2 * elimination
        if (
            segment_revenue
            and not _close(summed + adjustment_total, target)
            and _close(summed + reversed_total, target)
        ):
            adjustment_total = reversed_total
        if adjustments and (
            segment_revenue or (result and _close(summed + adjustment_total, target))
        ):
            adjustment = adjustments[0]
            if len(adjustments) > 1 or adjustment["value"] != adjustment_total:
                adjustment = {
                    **adjustment,
                    "value": adjustment_total,
                    "accessions": list(
                        dict.fromkeys(
                            accession for part in adjustments for accession in part["accessions"]
                        )
                    ),
                }
            accepted.append(adjustment)
            summed += adjustment_total
        if summed != target and (result or (segment_revenue and not adjustments)):
            derived.append(
                {
                    **value,
                    "value": target - summed,
                    "member": None,
                    "derived": True,
                    "accessions": list(
                        dict.fromkeys(
                            value["accessions"]
                            + [accession for part in parts for accession in part["accessions"]]
                        )
                    ),
                    "derivation": {
                        "operation": "subtract",
                        "formula": "Konzernwert − Segmentsumme",
                        "periods": [],
                        "tags": [],
                    },
                }
            )
            summed = target
        if not _close(summed, target):
            mismatches.append({**value, "difference": summed - target})
    return accepted, derived, mismatches


def _geographic_parent(child: dict, parent: dict) -> bool:
    child_code = child["member"].removeprefix("country:")
    name = _name(parent["label"])
    if parent["member"].split(":")[-1] == "NonUsMember":
        return child["member"] != "country:US" and _name(child["label"]) != "nonus"
    countries = {
        "US": ("usandcanada", "unitedstatesandcanada", "northamerica", "americas"),
        "CA": ("usandcanada", "unitedstatesandcanada", "northamerica", "americas"),
        "CN": ("asia", "china"),
        "JP": ("asia", "japan"),
    }
    return child["member"].startswith("country:") and any(
        name.startswith(term) for term in countries.get(child_code, ())
    )


def _mark_subsets(
    rows: dict[str, dict], total: list[dict], members: dict[str, list[dict]], geographic: bool
) -> None:
    by_period: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for name, row in rows.items():
        for value in row["values"]:
            if counts_toward_total(row, value):
                by_period[_cell(value)][name] = value

    for target in total:
        key = _cell(target)
        values = by_period[key]
        if len(values) < 3 or len(values) > 14:
            continue
        amount = target["value"]
        summed = sum(value["value"] for value in values.values())
        if _close(summed, amount):
            continue
        parents: dict[str, list[str]] = {}
        for name, value in values.items():
            reported = {
                parent
                for fact in members[name]
                if fact["accn"] in value["accessions"]
                and (fact["start"], fact["end"]) == (value["start"], value["end"])
                for parent in fact.get("parents", [])
            }
            parents[name] = [
                other
                for other, parent in values.items()
                if other != name
                and 0 < value["value"] < parent["value"]
                and (
                    rows[other]["member"] in reported
                    or (geographic and _geographic_parent(rows[name], rows[other]))
                )
            ]
        preferred: list[tuple[tuple[str, ...], dict[str, list[str]]]] = []
        best = -1
        positive = [name for name, value in values.items() if value["value"] > 0]
        for size in range(1, min(len(positive), len(values) - 2) + 1):
            if size > 1 and not geographic:
                break
            for excluded in combinations(positive, size):
                if not _close(summed - sum(values[name]["value"] for name in excluded), amount):
                    continue
                choices = {
                    name: [parent for parent in parents[name] if parent not in excluded]
                    for name in excluded
                }
                score = sum(bool(options) for options in choices.values())
                if score != size and (
                    size > 1
                    or values[excluded[0]]["value"]
                    >= max(value["value"] for name, value in values.items() if name not in excluded)
                ):
                    continue
                if score > best:
                    preferred.clear()
                    best = score
                if score == best:
                    preferred.append((excluded, choices))
        if len(preferred) != 1:
            continue
        excluded, choices = preferred[0]
        for name in excluded:
            options = choices[name]
            values[name].update(
                excluded_from_total=True,
                parent=rows[options[0]]["member"] if len(options) == 1 else None,
            )

    for row in rows.values():
        values = row["values"]
        if values and all(value.get("excluded_from_total") for value in values):
            row["excluded_from_total"] = True
            row_parents = {value["parent"] for value in values}
            if len(row_parents) == 1 and None not in row_parents:
                row["parent"] = row_parents.pop()
            else:
                row["label"] += " (davon)"


def _without_incomplete_ltm(rows: dict[str, dict], total: list[dict]) -> list[dict]:
    latest_quarter = max(
        (
            value["end"]
            for row in rows.values()
            for value in row["values"]
            if value["period"] == "quarter"
        ),
        default=None,
    )
    if latest_quarter is None:
        return total

    def incomplete(row: dict) -> bool:
        quarter_units = {
            value["unit"]
            for value in row["values"]
            if value["period"] == "quarter" and value["end"] == latest_quarter
        }
        ltm_units = {
            value["unit"]
            for value in row["values"]
            if value["period"] == "ltm" and value["end"] == latest_quarter
        }
        return not quarter_units <= ltm_units

    if not any(incomplete(row) for row in rows.values()):
        return total
    for row in rows.values():
        row["values"] = [value for value in row["values"] if value["period"] != "ltm"]
    return [value for value in total if value["period"] != "ltm"]


def _ordered_rows(rows: dict[str, dict]) -> list[dict]:
    by_parent: dict[str | None, list[dict]] = defaultdict(list)
    for row in rows.values():
        by_parent[row["parent"]].append(row)

    def visit(parent: str | None) -> Iterator[dict]:
        group = sorted(by_parent[parent], key=lambda row: row["label"])
        for row in sorted(
            group, key=lambda row: (not row.get("excluded_from_total"), _latest(row)), reverse=True
        ):
            yield row
            yield from visit(row["member"])

    return list(visit(None))


def _complete_geography(groups: dict, totals: list[dict]) -> None:
    geographic_words = {
        "africa",
        "america",
        "americas",
        "asia",
        "australia",
        "canada",
        "china",
        "emea",
        "europe",
        "india",
        "japan",
        "pacific",
        "states",
        "uk",
    }
    by_cell = {
        (fact["unit"], fact["start"], fact["end"]): fact["val"]
        for fact in sorted(totals, key=filing_rank)
    }
    regional = [
        members
        for (metric, axis, _, fixed), members in groups.items()
        if metric == "revenue" and AXES[axis] == "region" and not fixed
    ]
    segments = [
        members
        for (metric, axis, _, fixed), members in groups.items()
        if metric == "revenue" and AXES[axis] == "business" and not fixed
    ]
    for members in regional:
        countries = defaultdict(list)
        existing = set()
        for series in members.values():
            for fact in series:
                key = fact["unit"], fact["start"], fact["end"]
                if fact["member"].startswith("country:"):
                    countries[key].append(fact)
                else:
                    existing.add(key)
        for layout in segments:
            cells: dict[tuple, dict[str, dict[str, dict]]] = defaultdict(dict)
            for name, series in layout.items():
                for fact in series:
                    key = fact["unit"], fact["start"], fact["end"]
                    if key not in countries or key in existing or fact["val"] <= 0:
                        continue
                    words = set(re.findall(r"[a-z]+", fact["label"].casefold()))
                    if words & geographic_words:
                        candidates = cells[key].setdefault(fact["accn"], {})
                        previous = candidates.get(name)
                        if previous is None or precision(fact.get("decimals")) > precision(
                            previous.get("decimals")
                        ):
                            candidates[name] = fact
            for key, filings in cells.items():
                for parts in filings.values():
                    if len(parts) < 2 or key in existing:
                        continue
                    if not _close(sum(part["val"] for part in parts.values()), by_cell.get(key, 0)):
                        continue
                    if not any(
                        country["accn"] == next(iter(parts.values()))["accn"]
                        for country in countries[key]
                    ):
                        continue
                    for name, fact in parts.items():
                        members.setdefault(name, []).append(
                            {**fact, "axis": countries[key][0]["axis"]}
                        )
                    existing.add(key)
                    break


def _complete_fixed_product_rows(groups: dict) -> None:
    for (metric, axis, fixed_axis, fixed), members in groups.items():
        if not fixed or metric != "revenue" or AXES[axis] != "product":
            continue
        direct = list(
            chain.from_iterable(groups.get((metric, fixed_axis, None, None), {}).values())
        )
        peers = [
            fact
            for (other_metric, other_axis, other_fixed_axis, other_fixed), other in groups.items()
            if (other_metric, other_axis, other_fixed_axis) == (metric, axis, fixed_axis)
            and other_fixed
            and other_fixed != fixed
            for fact in chain.from_iterable(other.values())
            if fact["member"] == fact["fixed_member"]
        ]
        if not peers:
            continue
        parts: dict[tuple, dict[str, dict]] = defaultdict(dict)
        for fact in sorted(chain.from_iterable(members.values()), key=_segment_fact_rank):
            parts[fact["fixed_member"], fact["accn"], fact["unit"], fact["start"], fact["end"]][
                _name(fact["label"])
            ] = fact
        additions: dict[str, list[dict]] = defaultdict(list)
        for target in direct:
            key = target["accn"], target["unit"], target["start"], target["end"]
            reported = parts.get((target["member"], *key), {})
            if not reported:
                continue
            subtotal = sum(part["val"] for part in reported.values())
            if _close(subtotal, target["val"]):
                continue
            candidates = [
                peer
                for peer in peers
                if (peer["accn"], peer["unit"], peer["start"], peer["end"]) == key
                and _name(peer["label"]) not in reported
                and _close(subtotal + peer["val"], target["val"])
            ]
            if len(candidates) == 1:
                peer = candidates[0]
                additions[_name(peer["label"])].append(peer)
        for name, additions_for_row in additions.items():
            members.setdefault(name, []).extend(additions_for_row)


def build_segments(
    facts: list[dict], fiscal_year_end: str = "", *, rejected: list[dict] | None = None
) -> list[dict]:
    rejected_by_group: dict[tuple, Counter[tuple[tuple, str, bool]]] = defaultdict(Counter)
    rejection_examples: dict[tuple, dict] = {}
    reported_precision: dict[tuple, float] = {}
    if rejected:
        for fact in facts:
            if fact["axis"] is None or fact["fixed_axis"] is not None:
                continue
            reported_key = (
                fact["metric"],
                fact["axis"],
                fact["unit"],
                fact["start"],
                fact["end"],
                _name(fact["label"]),
                fact["val"],
            )
            reported_precision[reported_key] = max(
                reported_precision.get(reported_key, float("-inf")), precision(fact.get("decimals"))
            )
    for fact in rejected or ():
        key = fact["unit"], period(fact), fact["start"], fact["end"]
        fixed_label = fact["fixed_label"]
        group = (
            fact["metric"],
            fact["axis"],
            fact["fixed_axis"],
            (_name(fixed_label) if fixed_label else None),
        )
        equivalent = (
            fact["metric"],
            fact["axis"],
            fact["unit"],
            fact["start"],
            fact["end"],
            _name(fact["member_label"]),
            fact["value"],
        )
        reason = fact["reason"]
        explained = fact["explained"]
        if not explained and equivalent in reported_precision:
            if reported_precision[equivalent] >= precision(fact["decimals"]):
                reason = "equivalent_reported_fact"
                explained = True
        rejection = key, reason, explained
        rejected_by_group[group][rejection] += 1
        rejection_examples.setdefault((group, rejection), fact["example"])
    totals: dict[str, list[dict]] = defaultdict(list)
    groups: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for fact in facts:
        metric, axis = fact["metric"].casefold(), fact["axis"]
        if axis is None:
            totals[metric].append(fact)
        else:
            fixed = _name(fact["fixed_label"]) if fact["fixed_member"] else None
            groups[metric, axis, fact["fixed_axis"], fixed][_name(fact["label"])].append(fact)
    _complete_geography(groups, totals["revenue"])
    fixed_scopes = {
        key: {fact["fixed_member"] for fact in chain.from_iterable(members.values())}
        for key, members in groups.items()
        if key[-1]
    }
    _complete_fixed_product_rows(groups)
    anchors = sorted(
        {
            (fact["start"], fact["end"])
            for fact in facts
            if fact["axis"] is None and period(fact) == "annual"
        }
        or {(fact["start"], fact["end"]) for fact in facts if period(fact) == "annual"},
        reverse=True,
    )
    blocks = []
    singles = set()
    business: dict[str, list[dict]] = defaultdict(list)
    for (metric, axis, fixed_axis, fixed), members in sorted(
        groups.items(), key=lambda item: (item[0][2] is not None, AXES[item[0][1]] != "business")
    ):
        if fixed and (metric, axis) in singles:
            continue
        raw_members = _merge_member_labels(members)
        members = (
            _latest_layout(raw_members, totals[metric] if AXES[axis] == "business" else [])
            if AXES[axis] != "region"
            else raw_members
        )
        scope = fixed_scopes.get((metric, axis, fixed_axis, fixed))
        newest = max(
            (
                fact
                for fact in chain.from_iterable(members.values())
                if not scope or fact["fixed_member"] in scope
            ),
            key=filing_rank,
        )
        title = TITLES.get((metric, AXES[axis]))
        result = metric != "revenue" and AXES[axis] == "business"
        if title is None:
            if not result:
                continue
            name = newest["metric_label"] or "Betriebsergebnis"
            title = f"{name} nach Segment"
        raw_total = totals[metric]
        consolidated = _series(raw_total, fiscal_year_end, anchors)
        derived_totals = {
            _cell(value): value["value"]
            for value in _series(
                [fact for fact in raw_total if period(fact) != "quarter"],
                fiscal_year_end,
                anchors,
            )
            if value["period"] == "quarter" and value["derived"]
        }
        consolidated_cells = {_cell(value): value for value in consolidated}
        total_by_cell = {cell: value["value"] for cell, value in consolidated_cells.items()}
        total = consolidated
        total_member = None
        total_label = "Konzern gesamt"
        if fixed:
            fixed_groups = groups.get((metric, fixed_axis, None, None), {})
            fixed_members = scope or set()
            fixed_facts = [
                fact
                for series in fixed_groups.values()
                for fact in series
                if fact["member"] in fixed_members
            ]
            fixed_total = _without_imprecise_q4(
                _series(fixed_facts, fiscal_year_end, anchors), consolidated_cells
            )
            by_member = {
                name: {_cell(value): value for value in _series(series, fiscal_year_end, anchors)}
                for name, series in fixed_groups.items()
                if name != fixed
                and all(
                    fact["member"] not in fixed_members
                    and fact["member"].split(":")[-1] not in RECONCILIATION_MEMBERS
                    for fact in series
                )
            }
            product_members = set(by_member)
            for (other_metric, other_axis, _, other_fixed), other in groups.items():
                if other_metric != metric or other_fixed or AXES[other_axis] != "business":
                    continue
                matching = {name for name in other if name.endswith(fixed)}
                if not matching:
                    continue
                remaining = other.keys() - matching
                for name in sorted(remaining):
                    aliases = [member for member in product_members if name.endswith(member)]
                    if len(aliases) > 1 or (not aliases and product_members):
                        continue
                    series = _series(
                        [
                            fact
                            for fact in other[name]
                            if fact["member"].split(":")[-1] not in RECONCILIATION_MEMBERS
                        ],
                        fiscal_year_end,
                        anchors,
                    )
                    if not series or all(
                        total_by_cell.get(_cell(part)) == part["value"] for part in series
                    ):
                        continue
                    cells = by_member.setdefault(aliases[0] if aliases else name, {})
                    for part in series:
                        key = _cell(part)
                        previous = cells.get(key)
                        if previous is None or precision(part.get("decimals")) > precision(
                            previous.get("decimals")
                        ):
                            cells[key] = part
            combined = {_cell(value): value for value in fixed_total}
            for value in consolidated:
                key = _cell(value)
                if (
                    key in combined
                    or not by_member
                    or any(key not in cells for cells in by_member.values())
                ):
                    continue
                parts_by_member = {name: cells[key] for name, cells in by_member.items()}
                parts = list(parts_by_member.values())
                if not _precise_enough(parts, value):
                    continue
                combined[key] = {
                    **value,
                    "value": value["value"] - sum(part["value"] for part in parts),
                    "derived": True,
                    "member": newest["fixed_member"],
                    "accessions": list(
                        dict.fromkeys(
                            value["accessions"]
                            + [acc for part in parts for acc in part["accessions"]]
                        )
                    ),
                    "derivation": {
                        "operation": "subtract",
                        "formula": text.CONSOLIDATED_REVENUE_MINUS_OTHER_MEMBERS,
                        "periods": [],
                        "tags": [value["tag"], *(part["tag"] for part in parts)],
                    },
                }
            total = list(combined.values())
            total_member = newest["fixed_member"]
            total_label = f"{newest['fixed_label']} gesamt"
            title += f" · {newest['fixed_label']}"
        rows = {}
        corporate = []
        for name, series in members.items():
            values = _without_imprecise_q4(
                _series(series, fiscal_year_end, anchors), consolidated_cells
            )
            if not any(value["value"] for value in values) or all(
                total_by_cell.get(_cell(value)) == value["value"] for value in values
            ):
                continue
            latest = max(series, key=filing_rank)
            row = {
                "member": latest["member"],
                "label": latest["label"],
                "values": values,
                "parent": None,
            }
            if latest["member"].split(":")[-1] in {
                "CorporateNonSegmentMember",
                "IntersegmentEliminationMember",
            }:
                corporate.extend(values)
            else:
                rows[name] = row
        active_members = {name: members[name] for name in rows}
        filings = _filing_values(active_members)
        parents = _hierarchy(active_members, filings) if metric == "revenue" else {}
        for child, parent in parents.items():
            rows[child]["parent"] = rows[parent]["member"]
        _promote_children_of_empty_parents(rows)
        land, oversized = (
            _partitions(active_members, filings, raw_total, parents)
            if not fixed
            else (set(), False)
        )
        partitions = [(title, rows)]
        if land:
            partitions = [
                (
                    title,
                    {name: row for name, row in rows.items() if _root(name, parents) not in land},
                ),
                (
                    "Umsatz nach Land"
                    if AXES[axis] == "region"
                    else f"{title} · zweite Aufteilung",
                    {name: row for name, row in rows.items() if _root(name, parents) in land},
                ),
            ]
        for block_title, partition in partitions:
            if AXES[axis] == "region" and not fixed:
                _remove_superseded_layouts(partition, total)
            if metric == "revenue" and AXES[axis] == "product":
                partition = _without_residuals(partition, total)
                segment_cells = _row_values(business[metric])
                product_cells = _row_values(list(partition.values()))
                duplicate = {
                    key for key, values in product_cells.items() if values == segment_cells.get(key)
                }
                partition = {
                    name: {**row, "values": values}
                    for name, row in partition.items()
                    if (
                        values := [
                            value for value in row["values"] if _cell(value) not in duplicate
                        ]
                    )
                }
                total = [value for value in total if _cell(value) not in duplicate]
            if not fixed and AXES[axis] == "business":
                business[metric].extend(partition.values())
            hierarchy_mismatches = _validate_hierarchy(partition, total)
            if metric == "revenue":
                _mark_subsets(partition, total, active_members, AXES[axis] == "region")
            _period_subtotals(partition, total, corporate)
            partition_corporate = corporate.copy()
            _without_unproven_quarters(partition, partition_corporate, derived_totals)
            total = _without_incomplete_ltm(partition, total)
            accepted, bridge, mismatches = _reconcile(
                partition,
                total,
                corporate,
                result,
                metric == "revenue" and AXES[axis] == "business",
            )
            periods = Counter(_cell(value) for row in partition.values() for value in row["values"])
            if accepted and corporate:
                periods.update(map(_cell, accepted))
            if max(periods.values(), default=0) < 2:
                continue
            if not fixed:
                singles.add((metric, axis))
            if accepted or bridge:
                partition["bridge"] = {
                    "member": "reconciliation",
                    "label": "Überleitung",
                    "parent": None,
                    "values": sorted([*accepted, *bridge], key=_cell),
                }
            visible_periods = {
                _cell(value) for row in partition.values() for value in row["values"]
            }
            visible_total = [value for value in total if _cell(value) in visible_periods]
            rejection_group = metric, axis, fixed_axis, fixed
            rejected_counts = rejected_by_group[rejection_group]
            rejected_facts = [
                {
                    "unit": key[0],
                    "period": key[1],
                    "start": key[2],
                    "end": key[3],
                    "reason": reason,
                    "count": count,
                    "explained": explained,
                    "example": rejection_examples[rejection_group, (key, reason, explained)],
                }
                for (key, reason, explained), count in sorted(
                    rejected_counts.items(), key=lambda item: str(item[0])
                )
            ]
            bridge_cells = {_cell(value) for value in bridge}
            rejected_bridge = any(
                key in bridge_cells for key, _, explained in rejected_counts if not explained
            )
            breakdown_warning = _incomplete_breakdown_warning([*mismatches, *hierarchy_mismatches])
            warnings = [
                text.SEGMENT_LIMIT_EXCEEDED if oversized else None,
                text.SEGMENTS_EXCLUDED if result and rejected_bridge else None,
                breakdown_warning,
            ]
            blocks.append(
                {
                    "tag": newest["tag"],
                    "axis": axis,
                    "fixed_axis": fixed_axis,
                    "fixed_member": newest["fixed_member"],
                    "title": block_title,
                    "rows": _ordered_rows(partition),
                    "total": {
                        "member": total_member,
                        "label": total_label,
                        "values": visible_total,
                    },
                    "warning": " ".join(warning for warning in warnings if warning) or None,
                    "mismatches": [*mismatches, *hierarchy_mismatches],
                    "rejected_facts": rejected_facts,
                }
            )
    order = (*TITLES.values(), "Umsatz nach Land", "Betriebsergebnis nach Segment")
    return sorted(
        blocks,
        key=lambda block: (
            next(
                (i for i, title in enumerate(order) if block["title"].startswith(title)), len(order)
            ),
            block["title"],
        ),
    )


async def _compute_segments(
    company: CompanyService, ticker: str, cik: str, now: float, audit: dict | None
) -> tuple[dict, bool]:
    issuer = await company.company(ticker)
    today = datetime.fromtimestamp(now, UTC).date()
    cutoff = today.replace(
        year=today.year - 10,
        day=min(today.day, 28) if today.month == 2 and today.day == 29 else today.day,
    )
    facts = []
    rejected: list[dict] = []
    seen = set()
    for filing in issuer["filings"]:
        accn = filing["accessionNumber"]
        if (
            filing.get("form", "").removesuffix("/A") not in PERIODIC_FORMS
            or filing.get("isXBRL") != 1
            or (filing.get("reportDate") or filing["filingDate"]) < cutoff.isoformat()
            or accn in seen
        ):
            continue
        seen.add(accn)
        try:
            xml, labels, presentation = await company._instance_documents(
                cik, filing, labels=True, presentation=True
            )
        except SecError as error:
            if audit is None:
                raise
            audit.setdefault("failed_filings", []).append(
                {"accession": accn, "status": error.status}
            )
            continue
        if audit is not None:
            if not xml:
                audit.setdefault("failed_filings", []).append({"accession": accn})
            elif "StatementBusinessSegmentsAxis" in xml:
                audit["tagged_segment_axis"] = True
        if xml:
            facts.extend(
                await asyncio.to_thread(
                    parse_segments,
                    xml,
                    filing,
                    labels,
                    presentation,
                    include_totals=True,
                    rejected=rejected,
                )
            )
    if audit is not None:
        fiscal_end = issuer.get("fiscal_year_end") or ""
        consolidated = defaultdict(list)
        for fact in facts:
            if fact["axis"] is None:
                consolidated[fact["metric"]].append(fact)
        anchors = sorted(
            {
                (fact["start"], fact["end"])
                for series in consolidated.values()
                for fact in series
                if period(fact) == "annual"
            },
            reverse=True,
        )
        audit["consolidated"] = {
            metric: _series(series, fiscal_end, anchors) for metric, series in consolidated.items()
        }
    blocks = await asyncio.to_thread(
        build_segments,
        facts,
        issuer.get("fiscal_year_end") or "",
        rejected=rejected,
    )
    return {"version": SEGMENTS_VERSION, "blocks": blocks, "source": "SEC"}, bool(issuer["stale"])


async def company_segments(
    company: CompanyService, ticker: str, *, audit: dict | None = None
) -> dict:
    match = await company.exact_match(ticker)
    cik = match["cik"]
    key = f"segments:{cik}"

    if audit is None:
        now = company.clock()
        cached = await asyncio.to_thread(
            company.repo.get, "segments", cik, ttl=COMPANY_TTL, now=now
        )
        if cached is not None and cached.value.get("version") != SEGMENTS_VERSION:
            cached = None
        if cached is not None and cached.fresh:
            return served(cached, stale=False, refreshing=False)
        if cached is not None and cached.fetched_at > 0:
            if company.flight.is_running(key):
                return served(cached, stale=True, refreshing=True)
            if now < company._error_until.get(key, 0.0):
                return served(cached, stale=True, refreshing=False)

            async def revalidate() -> None:
                await company.flight.wait(f"company:{cik}")
                try:
                    result, _ = await _compute_segments(company, ticker, cik, company.clock(), None)
                except (SecError, ParseError):
                    company._error_until[key] = company.clock() + REVALIDATE_ERROR_TTL
                    return
                company._error_until.pop(key, None)
                await asyncio.to_thread(
                    company.repo.put, "segments", cik, result, "SEC", now=company.clock()
                )

            company.flight.start_background(key, revalidate)
            return served(cached, stale=True, refreshing=True)

    async def load() -> dict:
        now = company.clock()
        cached = await asyncio.to_thread(
            company.repo.get, "segments", cik, ttl=COMPANY_TTL, now=now
        )
        if cached is not None and cached.value.get("version") != SEGMENTS_VERSION:
            cached = None
        if cached is not None and cached.fresh:
            return served(cached, stale=False, refreshing=False)
        try:
            result, issuer_stale = await _compute_segments(company, ticker, cik, now, audit)
        except (SecError, ParseError) as error:
            company._error_until[key] = company.clock() + REVALIDATE_ERROR_TTL
            if cached is not None:
                return served(cached, stale=True, refreshing=False)
            if isinstance(error, ParseError):
                raise SecError(text.INVALID_XBRL_FILE_FROM_THE_SEC) from error
            raise
        company._error_until.pop(key, None)
        saved_at = company.clock()
        if audit is not None:
            return {**result, "fetched_at": saved_at, "stale": issuer_stale, "refreshing": False}
        await asyncio.to_thread(company.repo.put, "segments", cik, result, "SEC", now=saved_at)
        return {**result, "fetched_at": saved_at, "stale": issuer_stale, "refreshing": False}

    return await company.flight.run(key, load)
