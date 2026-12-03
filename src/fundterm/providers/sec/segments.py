"""Read dimensional facts from extracted EDGAR XBRL instances."""

import re
from collections import defaultdict
from html import unescape
from io import StringIO
from math import isfinite
from typing import cast
from xml.etree import ElementTree as ET

from fundterm.providers.sec.concepts import CONCEPTS
from fundterm.providers.sec.instances import XBRL, precision, taxonomy, unit_name

DIM = "{http://xbrl.org/2006/xbrldi}"
LINK = "{http://www.xbrl.org/2003/linkbase}"
XLINK = "{http://www.w3.org/1999/xlink}"
AXES = {
    "us-gaap:StatementBusinessSegmentsAxis": "business",
    "srt:ProductOrServiceAxis": "product",
    "srt:StatementGeographicalAxis": "region",
    "ifrs-full:SegmentsAxis": "business",
    "ifrs-full:ProductsAndServicesAxis": "product",
    "ifrs-full:GeographicalAreasAxis": "region",
}
CONSOLIDATION = "srt:ConsolidationItemsAxis"
METRICS = {
    f"{namespace}:{tag}": concept.metric
    for concept in CONCEPTS
    if concept.metric in {"revenue", "operating_income"}
    for namespace, tags in (("us-gaap", concept.gaap), ("ifrs-full", concept.ifrs))
    for tag in tags
}
LEASE_REVENUE_TAGS = {
    "us-gaap:OperatingLeaseLeaseIncome",
    "us-gaap:OperatingLeasesIncomeStatementMinimumLeaseRevenue",
}
SEGMENT_RESULT = re.compile(
    r"EBITDA|EarningsBeforeInterest|OperatingIncome|Profit|Contribution", re.IGNORECASE
)
EBITDA_LABEL = re.compile(
    r"Earnings Before Interest[\W]+Taxes[\W]+Depreciation[\W]*(?:and[\W]+)?Amortization",
    re.IGNORECASE,
)
CURRENCY = re.compile(r"[A-Z]{3}")


def readable_member(member: str) -> str:
    name = member.rsplit(":", 1)[-1].removesuffix("Member")
    name = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])|(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return name.replace("_", " ")


def read_labels(xml: str | None, roles: dict[str, int] | None = None) -> dict[str, str]:
    if not xml:
        return {}
    labels: dict[str, str] = {}
    priorities: dict[str, int] = {}
    roles = roles or {"label": 2, "terseLabel": 1}
    for link in ET.fromstring(xml).iter(LINK + "labelLink"):
        locators = {
            loc.get(XLINK + "label"): loc.get(XLINK + "href", "").rpartition("#")[2]
            for loc in link.findall(LINK + "loc")
        }
        resources: dict[str | None, list[ET.Element]] = defaultdict(list)
        for label in link.findall(LINK + "label"):
            resources[label.get(XLINK + "label")].append(label)
        for arc in link.findall(LINK + "labelArc"):
            member = locators.get(arc.get(XLINK + "from"), "").replace("_", ":", 1)
            for label in resources.get(arc.get(XLINK + "to"), []):
                role = label.get(XLINK + "role", "").rsplit("/", 1)[-1]
                priority = roles.get(role, 0)
                value = "".join(label.itertext()).strip().removesuffix(" [Member]")
                if member and value and priority > priorities.get(member, 0):
                    labels[member] = value.title() if value.isupper() and len(value) > 4 else value
                    priorities[member] = priority
    return labels


def _segment_metric_labels(xml: str | None, labels_xml: str | None) -> dict[str, str]:
    if not xml:
        return {}
    result = {}
    labels_by_role: dict[str, dict[str, str]] = {}
    for link in ET.fromstring(xml).iter(LINK + "presentationLink"):
        locators = {
            loc.get(XLINK + "label"): loc.get(XLINK + "href", "")
            .rpartition("#")[2]
            .replace("_", ":", 1)
            for loc in link.findall(LINK + "loc")
        }
        if not any(AXES.get(concept) == "business" for concept in locators.values()):
            continue
        for arc in link.findall(LINK + "presentationArc"):
            concept = locators.get(arc.get(XLINK + "to"), "")
            if not SEGMENT_RESULT.search(concept):
                continue
            role = arc.get("preferredLabel", "label").rsplit("/", 1)[-1]
            if role not in labels_by_role:
                labels_by_role[role] = read_labels(labels_xml, {"label": 1, role: 2})
            label = labels_by_role[role].get(concept, "")
            if label:
                result[concept] = EBITDA_LABEL.sub("EBITDA", label)
    return result


def read_hierarchy(xml: str | None) -> dict[tuple[str, str], set[str]]:
    parents: dict[tuple[str, str], set[str]] = defaultdict(set)
    if not xml:
        return parents
    for link in ET.fromstring(xml).iter(LINK + "presentationLink"):
        locators = {
            loc.get(XLINK + "label"): loc.get(XLINK + "href", "")
            .rpartition("#")[2]
            .replace("_", ":", 1)
            for loc in link.findall(LINK + "loc")
        }
        children: dict[str, set[str]] = defaultdict(set)
        for arc in link.findall(LINK + "presentationArc"):
            parent = locators.get(arc.get(XLINK + "from"))
            child = locators.get(arc.get(XLINK + "to"))
            if parent and child:
                children[parent].add(child)
        for axis in AXES.keys() & children.keys():
            pending = [axis]
            seen = set()
            while pending:
                parent = pending.pop()
                if parent in seen:
                    continue
                seen.add(parent)
                for child in children[parent]:
                    pending.append(child)
                    if parent.endswith("Member") and not child.endswith(
                        ("Axis", "Domain", "Abstract")
                    ):
                        parents[axis, child].add(parent)
    return parents


def member_label(member: str, axis: str, labels: dict[str, str]) -> str:
    label = labels.get(member, readable_member(member))
    if AXES[axis] == "business" and member.endswith("SegmentMember"):
        label = re.sub(r"(?i) segment$", "", label)
    return (
        re.sub(r"(?i) and ", " & ", label)
        if label.casefold() == "compute and networking"
        else label
    )


def _dimensions(context: ET.Element, aliases: dict[str, str]) -> tuple[dict[str, str], bool] | None:
    axes: dict[str, str] = {}
    operating_segments = False

    def qualify(value: str) -> str:
        prefix, _, local = value.strip().partition(":")
        return f"{aliases.get(prefix, prefix)}:{local}" if local else prefix

    for name in ("segment", "scenario"):
        for container in context.iter(XBRL + name):
            if (container.text or "").strip():
                return None
            for node in container:
                axis = qualify(node.get("dimension", ""))
                member = qualify(node.text or "")
                if node.tag != DIM + "explicitMember" or not member:
                    return None
                if axis == CONSOLIDATION and member.endswith(":OperatingSegmentsMember"):
                    operating_segments = True
                    continue
                if axis == CONSOLIDATION and member.split(":")[-1] in {
                    "CorporateNonSegmentMember",
                    "IntersegmentEliminationMember",
                }:
                    axis = "us-gaap:StatementBusinessSegmentsAxis"
                if axis not in AXES or axis in axes:
                    return None
                axes[axis] = member
    return (
        (axes, operating_segments) if len(axes) <= 2 and (axes or not operating_segments) else None
    )


def _note_metric(text: str) -> str:
    note = " ".join(re.sub(r"<[^>]*>", " ", unescape(text)).split())
    match = re.search(
        r"operating performance measure(?: is |: *)(?:segment )?([^.!?]{1,70})(?=[.!?])",
        note,
        re.IGNORECASE,
    )
    if match is None:
        return ""
    label = re.sub(r"\s*\(loss\)$", "", match[1], flags=re.IGNORECASE)
    return label.title() if label.islower() else label


def parse_segments(
    xml: str,
    filing: dict,
    label_xml: str | None = None,
    presentation_xml: str | None = None,
    *,
    include_totals: bool = False,
    rejected: list[dict] | None = None,
) -> list[dict]:
    parser = ET.iterparse(StringIO(xml), events=("start-ns",))
    prefixes = {}
    for _, value in parser:
        ns_prefix, uri = cast(tuple[str, str], value)
        prefixes[uri] = ns_prefix
    aliases = {
        prefix: taxonomy(uri) or ("srt" if "fasb.org/srt/" in uri else prefix)
        for uri, prefix in prefixes.items()
    }
    labels = read_labels(label_xml)
    hierarchy = read_hierarchy(presentation_xml)
    root = parser.root  # type: ignore[attr-defined]
    metric_labels = _segment_metric_labels(presentation_xml, label_xml)
    note_metric = next(
        (
            name
            for node in root
            if node.tag.endswith("SegmentReportingDisclosureTextBlock")
            if (name := _note_metric(node.text or ""))
        ),
        "",
    )
    rejected_contexts: dict[str | None, tuple[str, str, dict[str, str]]] = {}
    contexts: dict[str | None, tuple[str, str, dict[str, str], bool]] = {}
    for context in root.findall(XBRL + "context"):
        dimensions = _dimensions(context, aliases)
        start = context.findtext(f"{XBRL}period/{XBRL}startDate")
        end = context.findtext(f"{XBRL}period/{XBRL}endDate")
        if dimensions is not None and start and end:
            contexts[context.get("id")] = (start, end, *dimensions)
        elif rejected is not None and end and start:
            allowed_axes = {}
            for node in context.iter():
                prefix, _, local = node.get("dimension", "").partition(":")
                axis = f"{aliases.get(prefix, prefix)}:{local}"
                if axis in AXES:
                    member_prefix, _, member_local = (node.text or "").strip().partition(":")
                    allowed_axes[axis] = (
                        f"{aliases.get(member_prefix, member_prefix)}:{member_local}"
                        if member_local
                        else ""
                    )
            if allowed_axes:
                rejected_contexts[context.get("id")] = start, end, allowed_axes
    units = {unit.get("id"): unit_name(unit) for unit in root.findall(XBRL + "unit")}
    rows = []
    singles: dict[tuple[str, str], set[str]] = defaultdict(set)
    numeric_facts: dict[tuple, ET.Element] = {}
    for node in root:
        context_id = node.get("contextRef")
        if context_id not in contexts and context_id not in rejected_contexts:
            continue
        if rejected is None and node.get("unitRef") not in units:
            continue
        key = node.tag, node.get("contextRef"), node.get("unitRef")
        previous = numeric_facts.get(key)
        if previous is None or precision(node.get("decimals")) > precision(
            previous.get("decimals")
        ):
            numeric_facts[key] = node

    def record_rejection(
        tag: str,
        unit: str | None,
        start: str,
        end: str,
        axes: dict[str, str],
        reason: str,
    ) -> None:
        if rejected is None:
            return
        for axis in sorted(axes):
            metric = METRICS.get(tag)
            if tag in LEASE_REVENUE_TAGS and AXES[axis] == "product":
                metric = "revenue"
            table_label = metric_labels.get(tag, "") if AXES[axis] == "business" else ""
            if "ebitda" in table_label.casefold():
                metric = "adjusted ebitda" if "adjusted" in table_label.casefold() else "ebitda"
            if metric:
                fixed_axis, fixed_member = (
                    next(
                        ((other, value) for other, value in axes.items() if other != axis),
                        (None, None),
                    )
                    if len(axes) == 2
                    else (None, None)
                )
                rejected.append(
                    {
                        "metric": metric,
                        "axis": axis,
                        "fixed_axis": fixed_axis if fixed_member else None,
                        "fixed_label": member_label(fixed_member, fixed_axis, labels)
                        if fixed_member and fixed_axis
                        else None,
                        "unit": unit,
                        "start": start,
                        "end": end,
                        "reason": reason,
                    }
                )

    for node in numeric_facts.values():
        uri, _, local = node.tag.lstrip("{").partition("}")
        prefix = taxonomy(uri) or prefixes.get(uri)
        context_period = contexts.get(node.get("contextRef"))
        unit = units.get(node.get("unitRef"))
        if not prefix:
            continue
        tag = f"{prefix}:{local}"
        if context_period is None:
            invalid = rejected_contexts.get(node.get("contextRef"))
            if invalid is not None:
                record_rejection(tag, unit, *invalid, "unsupported_dimensions")
            continue
        if not unit or node.text is None:
            start, end, axes, _ = context_period
            record_rejection(tag, unit, start, end, axes, "missing_unit_or_value")
            continue
        start, end, axes, operating_segments = context_period
        metric = METRICS.get(tag)
        if tag in LEASE_REVENUE_TAGS and {AXES[axis] for axis in axes} == {"product"}:
            metric = "revenue"
        business = any(AXES[axis] == "business" for axis in axes)
        table_label = metric_labels.get(tag, "") if business else ""
        metric_label = None
        if "ebitda" in table_label.casefold():
            metric = "adjusted ebitda" if "adjusted" in table_label.casefold() else "ebitda"
            metric_label = "Adjusted EBITDA" if metric == "adjusted ebitda" else "EBITDA"
        elif (
            business
            and operating_segments
            and metric == "operating_income"
            and note_metric.casefold() not in {"", "operating income", "income from operations"}
        ):
            metric = note_metric.casefold()
            metric_label = "Adjusted EBITDA" if metric == "adjusted ebitda" else note_metric
        elif metric is None:
            if not CURRENCY.fullmatch(unit) or not SEGMENT_RESULT.search(local):
                continue
            if axes and (
                not operating_segments or set(map(AXES.__getitem__, axes)) != {"business"}
            ):
                if not all(
                    member.endswith(":CorporateNonSegmentMember") for member in axes.values()
                ):
                    continue
            metric_label = EBITDA_LABEL.sub("EBITDA", labels.get(tag, readable_member(tag)))
            metric = (
                ("adjusted ebitda" if "adjusted" in metric_label.casefold() else "ebitda")
                if "ebitda" in metric_label.casefold()
                else tag
            )
        try:
            val: int | float = int(node.text)
        except ValueError:
            try:
                val = float(node.text)
            except ValueError:
                continue
            if not isfinite(val):
                continue
        if node.get("sign") == "-":
            val = -abs(val)
        fact = {
            "tag": tag,
            "metric": metric,
            "metric_label": metric_label,
            "unit": unit,
            "start": start,
            "end": end,
            "val": val,
            "decimals": node.get("decimals"),
            "accn": filing["accessionNumber"],
            "form": filing["form"],
            "filed": filing["filingDate"],
        }
        if not axes and include_totals:
            rows.append(
                {**fact, "axis": None, "member": None, "fixed_axis": None, "fixed_member": None}
            )
        for axis, member in axes.items():
            fixed_axis, fixed_member = next(
                ((other, value) for other, value in axes.items() if other != axis), (None, None)
            )
            if fixed_axis is None:
                singles[metric, axis].add(member)
            rows.append(
                {
                    **fact,
                    "axis": axis,
                    "operating_segments": operating_segments,
                    "member": member,
                    "label": member_label(member, axis, labels),
                    "parents": sorted(hierarchy.get((axis, member), ())),
                    "fixed_axis": fixed_axis,
                    "fixed_member": fixed_member,
                    "fixed_label": member_label(fixed_member, fixed_axis, labels)
                    if fixed_member and fixed_axis
                    else None,
                }
            )
    return [
        row
        for row in rows
        if include_totals
        or row["fixed_axis"] is None
        or len(singles[row["metric"], row["axis"]]) < 2
    ]
