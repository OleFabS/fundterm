"""Build SEC segment histories and reconcile them with consolidated facts."""

import asyncio
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import chain, combinations
from xml.etree.ElementTree import ParseError

from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.instances import precision
from fundterm.providers.sec.normalize import (
    PERIODIC_FORMS,
    filing_rank,
    fiscal_period,
    normalize,
    period,
)
from fundterm.providers.sec.segments import AXES, parse_segments
from fundterm.services.company import COMPANY_TTL, CompanyService, served
from fundterm.services.financials import trailing_twelve_months

SEGMENTS_VERSION = 7
TITLES = {
    ("revenue", "business"): "Umsatz nach Segment",
    ("revenue", "product"): "Umsatz nach Produkt/Plattform",
    ("revenue", "region"): "Umsatz nach Region",
}
WARNING = "Die Summe der Zeilen weicht um mehr als 0,5 % vom Konzernwert ab."


def _segment_fact_rank(fact: dict) -> tuple:
    return filing_rank(fact), fact.get("operating_segments", False)


def _series(
    facts: list[dict],
    fiscal_year_end: str,
    anchors: list[tuple[str, str]],
    layouts: dict[tuple, frozenset] | None = None,
) -> list[dict]:
    # Feed the selected facts through the Financials duration and subtraction rules.
    selected: dict[tuple[str, str, str], dict] = {}
    for fact in facts:
        key = fact["unit"], fact["start"], fact["end"]
        previous = selected.get(key)
        if previous is None or (_segment_fact_rank(fact), precision(fact.get("decimals"))) >= (
            _segment_fact_rank(previous),
            precision(previous.get("decimals")),
        ):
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
    output = []
    for row in values:
        derivation = row["derivation"]
        periods = derivation["periods"] if derivation else [(row["start"], row["end"])]
        sources = [selected[row["unit"], start, end] for start, end in periods]
        if (
            layouts is not None
            and row["derived"]
            and row["period"] == "quarter"
            and len({fact["accn"] for fact in sources}) > 1
        ):
            memberships = {
                layouts.get((fact["accn"], fact["unit"], fact["start"], fact["end"]))
                for fact in sources
            }
            if len(memberships) != 1 or None in memberships:
                continue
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
        output.append(row)
    return output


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
    parents: dict[str, str] = {}

    def add(child: str, parent: str) -> None:
        ancestor = parent
        while ancestor in parents:
            ancestor = parents[ancestor]
        if child != ancestor and child not in parents:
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
        if not children.intersection(parents) and evidence and all(evidence):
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
                if name not in explicit and _close(country_total + value, total)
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
        if row["parent"] is None:
            for value in row["values"]:
                if value["period"] != "ltm" and value["value"]:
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


def _reconcile(
    rows: dict[str, dict],
    total: list[dict],
    corporate: list[dict],
    result: bool,
    segment_revenue: bool = False,
) -> tuple[list[dict], list[dict], list[dict]]:
    cells: dict[tuple, list[dict]] = defaultdict(list)
    for name, row in rows.items():
        if row["parent"] is None and not row.get("excluded_from_total"):
            for value in row["values"]:
                cells[_cell(value)].append({**value, "row": name})
    reported: dict[tuple, list[dict]] = defaultdict(list)
    for value in corporate:
        reported[_cell(value)].append(value)
    accepted = []
    derived = []
    mismatches = []
    for value in total:
        key = _cell(value)
        if key not in cells:
            continue
        parts = cells[key]
        summed = sum(part["value"] for part in parts)
        target = value["value"]
        adjustments = reported[key]
        adjustment_total = sum(part["value"] for part in adjustments)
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
        accepted_adjustments = adjustments and _close(summed + adjustment_total, target)
        if accepted_adjustments:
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
        if summed != target and (result or (segment_revenue and not accepted_adjustments)):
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


def _mark_subsets(rows: dict[str, dict], total: list[dict], members: dict[str, list[dict]]) -> None:
    roots = {name: row for name, row in rows.items() if row["parent"] is None}
    values = {
        name: {_cell(value): value["value"] for value in row["values"]}
        for name, row in roots.items()
    }
    for name, row in roots.items():
        evidence = []
        for target in total:
            key = _cell(target)
            if key[1] == "ltm" or key not in values[name]:
                continue
            others = [
                series[key] for other, series in values.items() if other != name and key in series
            ]
            if others:
                amount = values[name][key]
                evidence.append(0 < amount < max(others) and _close(sum(others), target["value"]))
        if not evidence or not all(evidence):
            continue
        reported_parents = [parent for fact in members[name] for parent in fact.get("parents", [])]
        parent = next(
            (
                other["member"]
                for key, other in roots.items()
                if key != name and other["member"] in reported_parents
            ),
            None,
        )
        row["excluded_from_total"] = True
        if parent:
            row["parent"] = parent
        else:
            row["label"] += " (davon)"
        break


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

    seen = set()

    def visit(parent: str | None) -> Iterator[dict]:
        group = sorted(by_parent[parent], key=lambda row: row["label"])
        for row in sorted(
            group, key=lambda row: (not row.get("excluded_from_total"), _latest(row)), reverse=True
        ):
            if row["member"] not in seen:
                seen.add(row["member"])
                yield row
                yield from visit(row["member"])

    ordered = list(visit(None))
    ordered.extend(row for row in rows.values() if row["member"] not in seen)
    return ordered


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


def _filing_blocks(
    facts: list[dict], fiscal_year_end: str, anchors: list[tuple[str, str]]
) -> list[dict]:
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
    blocks = []
    singles = set()
    business: dict[str, list[dict]] = defaultdict(list)
    for (metric, axis, fixed_axis, fixed), members in sorted(
        groups.items(), key=lambda item: (item[0][2] is not None, AXES[item[0][1]] != "business")
    ):
        if fixed and (metric, axis) in singles:
            continue
        members = _merge_member_labels(members)
        newest = max(chain.from_iterable(members.values()), key=filing_rank)
        title = TITLES.get((metric, AXES[axis]))
        result = metric != "revenue" and AXES[axis] == "business"
        if title is None:
            if not result:
                continue
            name = newest["metric_label"] or "Betriebsergebnis"
            title = f"{name} nach Segment"
        raw_total = totals[metric]
        consolidated = _series(raw_total, fiscal_year_end, anchors)
        consolidated_cells = {_cell(value): value for value in consolidated}
        total_by_cell = {cell: value["value"] for cell, value in consolidated_cells.items()}
        total = consolidated
        total_member = None
        total_label = "Konzern gesamt"
        fixed_total_facts: list[dict] = []
        if fixed:
            fixed_groups = groups.get((metric, fixed_axis, None, None), {})
            fixed_facts = [
                fact
                for series in fixed_groups.values()
                for fact in series
                if _name(fact["label"]) == fixed or fact["member"] == newest["fixed_member"]
            ]
            fixed_total = _without_imprecise_q4(
                _series(fixed_facts, fiscal_year_end, anchors), consolidated_cells
            )
            by_member = {
                name: {_cell(value): value for value in _series(series, fiscal_year_end, anchors)}
                for name, series in fixed_groups.items()
                if name != fixed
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
                    series = _series(other[name], fiscal_year_end, anchors)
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
                        "formula": "Konzernumsatz − übrige Member",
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
            if not any(fact["val"] for fact in series) or (
                values
                and all(total_by_cell.get(_cell(value)) == value["value"] for value in values)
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
            block_total = total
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
                block_total = [value for value in total if _cell(value) not in duplicate]
            if not fixed and AXES[axis] == "business":
                business[metric].extend(partition.values())
            if metric == "revenue":
                _mark_subsets(partition, block_total, active_members)
            accepted, bridge, mismatches = _reconcile(
                partition,
                block_total,
                corporate,
                result,
                metric == "revenue" and AXES[axis] == "business",
            )
            periods = Counter(_cell(value) for row in partition.values() for value in row["values"])
            if accepted and corporate:
                periods.update(_cell(value) for value in accepted if value["value"])
            if not partition or (fixed and len(partition) < 2):
                continue
            if (
                not fixed
                and any(
                    other[0] == metric and other[1] == axis and other[2] is not None
                    for other in groups
                )
                and max(periods.values(), default=0) < 2
            ):
                continue
            if not fixed and max(periods.values(), default=0) >= 2:
                singles.add((metric, axis))
            if any(value["value"] for value in chain(accepted, bridge)):
                partition["bridge"] = {
                    "member": "reconciliation",
                    "label": "Überleitung",
                    "parent": None,
                    "values": sorted([*accepted, *bridge], key=_cell),
                }
            visible_periods = {
                _cell(value) for row in partition.values() for value in row["values"]
            }
            visible_total = [value for value in block_total if _cell(value) in visible_periods]
            blocks.append(
                {
                    "tag": newest["tag"],
                    "metric": metric,
                    "axis": axis,
                    "fixed_axis": fixed_axis,
                    "fixed_member": newest["fixed_member"],
                    "title": block_title,
                    "rows": _ordered_rows(partition),
                    "raw_rows": {
                        name: active_members[name] for name in partition if name in active_members
                    },
                    "raw_total": fixed_total_facts if fixed else raw_total,
                    "total": {
                        "member": total_member,
                        "label": total_label,
                        "values": visible_total,
                    },
                    "warning": "Mehr als 14 Member; Aufteilungen wurden nicht geprüft."
                    if oversized
                    else WARNING
                    if mismatches
                    else None,
                    "mismatches": mismatches,
                }
            )
    return blocks


def _merge_filings(
    history: list[dict], fiscal_year_end: str, anchors: list[tuple[str, str]]
) -> dict | None:
    owners = {
        _cell(value): index
        for index, block in enumerate(history)
        for row in block["rows"]
        for value in row["values"]
        if value["period"] != "ltm"
    }
    rows: dict[str, dict] = {}
    totals: list[dict] = []
    mismatches: list[dict] = []
    warning = None
    for index, block in enumerate(history):
        selected = {key for key, owner in owners.items() if owner == index}
        if not selected:
            continue
        totals.extend(value for value in block["total"]["values"] if _cell(value) in selected)
        mismatches.extend(value for value in block["mismatches"] if _cell(value) in selected)
        if block["warning"] and block["warning"] != WARNING:
            warning = block["warning"]
        for row in block["rows"]:
            values = [
                {
                    **value,
                    "parent": row["parent"],
                    "excluded_from_total": row.get("excluded_from_total", False),
                }
                for value in row["values"]
                if _cell(value) in selected
            ]
            if not values:
                continue
            name = _name(row["label"].removesuffix(" (davon)"))
            previous = rows.get(name, {})
            rows[name] = {**row, "values": [*previous.get("values", []), *values]}
    layouts = {}
    raw_owners = {}
    for block in history:
        members_by_duration = defaultdict(set)
        for series in block["raw_rows"].values():
            for fact in series:
                duration = fact["unit"], fact["start"], fact["end"]
                members_by_duration[(fact["accn"], *duration)].add(fact["member"])
                raw_owners[duration] = fact["accn"]
        layouts.update({key: frozenset(names) for key, names in members_by_duration.items()})
    raw_rows: dict[str, list[dict]] = defaultdict(list)
    raw_totals: list[dict] = []
    for block in history:
        for name, series in block["raw_rows"].items():
            raw_rows[name].extend(
                fact
                for fact in series
                if raw_owners[fact["unit"], fact["start"], fact["end"]] == fact["accn"]
            )
        raw_totals.extend(
            fact
            for fact in block["raw_total"]
            if raw_owners.get((fact["unit"], fact["start"], fact["end"])) == fact["accn"]
        )
    additional_totals = {
        _cell(value): value
        for value in _series(raw_totals, fiscal_year_end, anchors, layouts)
        if value["derived"] and _cell(value) not in owners
    }
    relationships = {
        (fact["accn"], name): (row["parent"], row.get("excluded_from_total", False))
        for block in history
        for row in block["rows"]
        if (name := _name(row["label"].removesuffix(" (davon)"))) in block["raw_rows"]
        for fact in block["raw_rows"][name][:1]
    }
    for name, series in raw_rows.items():
        name = _name(name)
        if name not in rows:
            continue
        row = rows[name]
        for value in _without_imprecise_q4(
            _series(series, fiscal_year_end, anchors, layouts), additional_totals
        ):
            if value["derived"] and _cell(value) not in owners:
                parent, excluded = relationships.get((value["accessions"][0], name), (None, False))
                row["values"].append({**value, "parent": parent, "excluded_from_total": excluded})
    visible = {_cell(value) for row in rows.values() for value in row["values"]}
    totals.extend(value for key, value in additional_totals.items() if key in visible)
    rows = {
        name: row for name, row in rows.items() if any(value["value"] for value in row["values"])
    }
    aliases = {
        value["member"]: row["member"]
        for row in rows.values()
        if row["member"] != "reconciliation"
        for value in row["values"]
        if value["member"] is not None
    }
    for row in rows.values():
        for value in row["values"]:
            value["parent"] = aliases.get(value["parent"])
        parents = {value["parent"] for value in row["values"]}
        row["parent"] = next(iter(parents)) if len(parents) == 1 else None
        row["excluded_from_total"] = all(value["excluded_from_total"] for value in row["values"])
        if not row["excluded_from_total"]:
            row["label"] = row["label"].removesuffix(" (davon)")
    totals = _without_incomplete_ltm(rows, totals)
    visible = {_cell(value) for row in rows.values() for value in row["values"]}
    totals = [value for value in totals if _cell(value) in visible]
    latest = history[-1]
    return {
        **{
            key: value
            for key, value in latest.items()
            if key not in {"raw_rows", "raw_total", "metric"}
        },
        "rows": _ordered_rows(rows),
        "total": {**latest["total"], "values": totals},
        "mismatches": mismatches,
        "warning": warning or (WARNING if mismatches else None),
    }


def build_segments(facts: list[dict], fiscal_year_end: str = "") -> list[dict]:
    anchors = sorted(
        {
            (fact["start"], fact["end"])
            for fact in facts
            if fact["axis"] is None and period(fact) == "annual"
        }
        or {(fact["start"], fact["end"]) for fact in facts if period(fact) == "annual"},
        reverse=True,
    )
    filings = defaultdict(list)
    for fact in facts:
        filings[fact["accn"]].append(fact)

    histories: dict[tuple, list[dict]] = defaultdict(list)
    for filing in sorted(
        filings.values(), key=lambda filing: (filing[0]["filed"] or "", filing[0]["accn"])
    ):
        for block in _filing_blocks(filing, fiscal_year_end, anchors):
            key = block["metric"], block["axis"], block["fixed_axis"], block["title"]
            histories[key].append(block)

    blocks = [
        merged
        for history in histories.values()
        if (merged := _merge_filings(history, fiscal_year_end, anchors)) is not None
    ]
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


async def company_segments(
    company: CompanyService, ticker: str, *, audit: dict | None = None
) -> dict:
    match = await company.exact_match(ticker)
    cik = match["cik"]

    async def load() -> dict:
        now = company.clock()
        cached = await asyncio.to_thread(
            company.repo.get, "segments", cik, ttl=COMPANY_TTL, now=now
        )
        if cached is not None and cached.value.get("version") != SEGMENTS_VERSION:
            cached = None
        if cached is not None and cached.fresh:
            return served(cached, stale=False)
        try:
            issuer = await company.company(ticker)
            today = datetime.fromtimestamp(now, UTC).date()
            cutoff = today.replace(
                year=today.year - 10,
                day=min(today.day, 28) if today.month == 2 and today.day == 29 else today.day,
            )
            facts = []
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
                            parse_segments, xml, filing, labels, presentation, include_totals=True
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
                    metric: _series(series, fiscal_end, anchors)
                    for metric, series in consolidated.items()
                }
            blocks = await asyncio.to_thread(
                build_segments, facts, issuer.get("fiscal_year_end") or ""
            )
        except (SecError, ParseError) as error:
            if cached is not None:
                return served(cached, stale=True)
            if isinstance(error, ParseError):
                raise SecError("Ungültige XBRL-Datei von SEC.") from error
            raise
        result = {"version": SEGMENTS_VERSION, "blocks": blocks, "source": "SEC"}
        now = company.clock()
        if audit is not None:
            return {**result, "fetched_at": now, "stale": issuer["stale"]}
        await asyncio.to_thread(company.repo.put, "segments", cik, result, "SEC", now=now)
        return {**result, "fetched_at": now, "stale": issuer["stale"]}

    return await company.flight.run(f"segments:{cik}", load)
