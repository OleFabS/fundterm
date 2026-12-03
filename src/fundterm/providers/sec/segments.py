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
from fundterm.providers.sec.normalize import period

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
CONSOLIDATION = {"srt:ConsolidationItemsAxis", "us-gaap:ConsolidationItemsAxis"}
RECONCILIATION_MEMBERS = {"CorporateNonSegmentMember", "IntersegmentEliminationMember"}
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


def _dimensions(
    context: ET.Element, aliases: dict[str, str]
) -> tuple[dict[str, str], bool, bool] | None:
    axes: dict[str, str] = {}
    consolidation_member = None
    consolidation_axis = None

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
                if axis in CONSOLIDATION:
                    consolidation_member = member
                    consolidation_axis = axis
                    continue
                if axis not in AXES or axis in axes:
                    return None
                axes[axis] = member
    operating_segments = (consolidation_member or "").endswith(":OperatingSegmentsMember")
    expanded = consolidation_axis == "us-gaap:ConsolidationItemsAxis" or bool(
        axes and consolidation_member and not operating_segments
    )
    if not axes and consolidation_member:
        if consolidation_member.split(":")[-1] not in RECONCILIATION_MEMBERS:
            return None
        axes["us-gaap:StatementBusinessSegmentsAxis"] = consolidation_member
    return (axes, operating_segments, expanded) if len(axes) <= 2 else None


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


def _fact_value(node: ET.Element) -> int | float | None:
    if node.text is None:
        return None
    try:
        value: int | float = int(node.text)
    except ValueError:
        try:
            value = float(node.text)
        except ValueError:
            return None
        if not isfinite(value):
            return None
    return -abs(value) if node.get("sign") == "-" else value


def _table_amount(text: str) -> int | None:
    text = text.strip().replace("$", "").replace(",", "").replace(" ", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    return int(text) if re.fullmatch(r"-?\d+", text) else None


def read_geographic_adjustments(root: ET.Element, facts: list[dict]) -> list[dict]:
    """Recover a separate adjustment row explicitly printed in a geographic revenue table."""
    periods: dict[tuple[str, str, str], dict[str, dict]] = defaultdict(dict)
    for fact in facts:
        if fact["metric"] != "revenue" or fact["fixed_axis"] is not None:
            continue
        member = fact["member"]
        if member is None or member == "country:US" or member.split(":")[-1] == "NonUsMember":
            periods[fact["unit"], fact["start"], fact["end"]][member or "total"] = fact

    adjustments = {}
    for note in root:
        if not note.tag.endswith(
            ("SegmentReportingDisclosureTextBlock", "DisaggregationOfRevenueTableTextBlock")
        ):
            continue
        try:
            content = ET.fromstring("<note>" + (note.text or "") + "</note>")
        except ET.ParseError:
            continue
        for table in content.iter("table"):
            cells = [
                [" ".join(" ".join(cell.itertext()).split()) for cell in row]
                for row in table.iter("tr")
            ]
            rows = [[cell for cell in row if cell] for row in cells]
            rows = [row for row in rows if len(row) >= 2]
            if len(rows) < 5:
                continue
            heading, *_, non_us, us, adjustment, total = rows
            if (
                not re.search(r"\byears? ended\b", heading[0], re.IGNORECASE)
                or not re.fullmatch(r"total non.?u\.?s\.? revenues?", non_us[0], re.IGNORECASE)
                or us[0].casefold() != "united states"
                or total[0].casefold() != "total revenues"
                or not re.search(
                    r"\b(adjustments?|credits?|concessions?|eliminations?)\b",
                    adjustment[0],
                    re.IGNORECASE,
                )
            ):
                continue
            label = re.sub(r"\s*\(\d+\)$", "", adjustment[0])
            for year, foreign, domestic, change, combined in zip(
                heading[1:], non_us[1:], us[1:], adjustment[1:], total[1:], strict=False
            ):
                if not re.fullmatch(r"\d{4}", year):
                    continue
                total_amount = _table_amount(combined)
                adjustment_amount = _table_amount(change)
                for key, values in periods.items():
                    target, domestic_fact = values.get("total"), values.get("country:US")
                    foreign_fact = next(
                        (
                            fact
                            for member, fact in values.items()
                            if member.endswith(":NonUsMember")
                        ),
                        None,
                    )
                    if not (
                        target
                        and domestic_fact
                        and foreign_fact
                        and total_amount
                        and adjustment_amount
                        and key[2][:4] == year
                        and period(target) == "annual"
                    ):
                        continue
                    scale = next(
                        (
                            factor
                            for factor in (1, 1000, 1000000, 1000000000)
                            if total_amount * factor == target["val"]
                        ),
                        None,
                    )
                    if scale is None:
                        continue
                    amount = adjustment_amount * scale
                    if (
                        (_table_amount(foreign) or 0) * scale != foreign_fact["val"]
                        or (_table_amount(domestic) or 0) * scale != domestic_fact["val"]
                        or foreign_fact["val"] + domestic_fact["val"] + amount != target["val"]
                    ):
                        continue
                    member = "geography:UnallocatedAdjustment"
                    adjustments[key] = {
                        **target,
                        "axis": domestic_fact["axis"],
                        "member": member,
                        "label": label,
                        "tag": f"us-gaap:{note.tag.rsplit('}', 1)[-1]}",
                        "val": amount,
                        "decimals": str(0 if scale == 1 else -(len(str(scale)) - 1)),
                    }
    return list(adjustments.values())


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
    rejected_contexts: dict[str | None, tuple[str, str, dict[str, str], bool, str]] = {}
    contexts: dict[str | None, tuple[str, str, dict[str, str], bool, bool]] = {}
    for context in root.findall(XBRL + "context"):
        dimensions = _dimensions(context, aliases)
        start = context.findtext(f"{XBRL}period/{XBRL}startDate")
        end = context.findtext(f"{XBRL}period/{XBRL}endDate")
        if not end:
            continue
        if dimensions is not None and start:
            contexts[context.get("id")] = (start, end, *dimensions)
        elif rejected is not None:
            members = {}
            for node in context.iter():
                prefix, _, local = node.get("dimension", "").partition(":")
                if local:
                    axis = f"{aliases.get(prefix, prefix)}:{local}"
                    member_prefix, _, member_local = (node.text or "").strip().partition(":")
                    members[axis] = (
                        f"{aliases.get(member_prefix, member_prefix)}:{member_local}"
                        if member_local
                        else ""
                    )
            axes = {axis: member for axis, member in members.items() if axis in AXES}
            extra = members.keys() - axes.keys()
            consolidation = next((members[axis] for axis in sorted(CONSOLIDATION & extra)), "")
            operating = consolidation.endswith(":OperatingSegmentsMember")
            if axes:
                if extra and extra <= CONSOLIDATION:
                    reason = {
                        "OperatingSegmentsMember": "operating_segments_axis",
                        "CorporateNonSegmentMember": "corporate_consolidation_axis",
                        "IntersegmentEliminationMember": "elimination_consolidation_axis",
                    }.get(consolidation.split(":")[-1], "consolidation_axis")
                elif extra:
                    reason = "unsupported_axis"
                else:
                    reason = "invalid_segment_context"
            elif operating and len(members) == 1:
                reason = "operating_segments_total"
                axes = {"us-gaap:StatementBusinessSegmentsAxis": ""}
            else:
                continue
            rejected_contexts[context.get("id")] = start or "", end, axes, operating, reason
    units = {unit.get("id"): unit_name(unit) for unit in root.findall(XBRL + "unit")}
    rows = []
    singles: dict[tuple[str, str], set[str]] = defaultdict(set)

    def identify_metric(
        tag: str, unit: str | None, axes: dict[str, str], operating_segments: bool
    ) -> tuple[str | None, str | None]:
        local = tag.split(":", 1)[1]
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
            if not unit or not CURRENCY.fullmatch(unit) or not SEGMENT_RESULT.search(local):
                return None, None
            if axes and (
                not operating_segments or set(map(AXES.__getitem__, axes)) != {"business"}
            ):
                if not all(
                    member.endswith(":CorporateNonSegmentMember") for member in axes.values()
                ):
                    return None, None
            metric_label = EBITDA_LABEL.sub("EBITDA", labels.get(tag, readable_member(tag)))
            metric = (
                ("adjusted ebitda" if "adjusted" in metric_label.casefold() else "ebitda")
                if "ebitda" in metric_label.casefold()
                else tag
            )
        return metric, metric_label

    def record_rejection(
        node: ET.Element,
        start: str,
        end: str,
        axes: dict[str, str],
        operating_segments: bool,
        reason: str,
    ) -> None:
        if rejected is None or not axes:
            return
        uri, _, local = node.tag.lstrip("{").partition("}")
        prefix = taxonomy(uri) or prefixes.get(uri)
        if not prefix:
            return
        tag = f"{prefix}:{local}"
        unit = units.get(node.get("unitRef"))
        metric, _ = identify_metric(tag, unit, axes, operating_segments)
        if not metric:
            return
        kind = period({"start": start, "end": end})
        reason = {
            "half": "half_year",
            "nine_months": "nine_months",
            "instant": "instant",
            None: "unsupported_duration",
        }.get(kind, reason)
        if len(axes) > 1 and kind in {"annual", "quarter"}:
            reason = "multiple_allowed_axes"
        explained = reason in {
            "unsupported_axis",
            "multiple_allowed_axes",
            "operating_segments_total",
            "less_precise_or_duplicate",
            "half_year",
            "nine_months",
            "instant",
            "unsupported_duration",
            "nil_value",
        }
        for axis in axes:
            rejected.append(
                {
                    "metric": metric,
                    "axis": axis,
                    "fixed_axis": None,
                    "fixed_label": None,
                    "unit": unit,
                    "start": start,
                    "end": end,
                    "reason": reason,
                    "explained": explained,
                    "member_label": member_label(axes[axis], axis, labels),
                    "value": _fact_value(node),
                    "decimals": node.get("decimals"),
                    "example": {
                        "accession": filing["accessionNumber"],
                        "tag": tag,
                        "member": axes[axis],
                        "context": node.get("contextRef"),
                    },
                }
            )

    numeric_facts: dict[tuple, ET.Element] = {}
    for node in root:
        context_id = node.get("contextRef")
        if context_id not in contexts and context_id not in rejected_contexts:
            continue
        if rejected is None and node.get("unitRef") not in units:
            continue
        key = node.tag, context_id, node.get("unitRef")
        previous = numeric_facts.get(key)
        duplicate: ET.Element | None = node
        if previous is None or precision(node.get("decimals")) > precision(
            previous.get("decimals")
        ):
            numeric_facts[key] = node
            duplicate = previous
        if rejected is not None and duplicate is not None and context_id in contexts:
            record_rejection(duplicate, *contexts[context_id][:-1], "less_precise_or_duplicate")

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
                record_rejection(node, *invalid)
            continue
        start, end, axes, operating_segments, expanded = context_period
        metric, metric_label = identify_metric(tag, unit, axes, operating_segments)
        if metric is None:
            continue
        if not unit or node.text is None:
            reason = "missing_unit" if not unit else "missing_value"
            if node.get("{http://www.w3.org/2001/XMLSchema-instance}nil") in {"true", "1"}:
                reason = "nil_value"
            record_rejection(node, *context_period[:-1], reason)
            continue
        val = _fact_value(node)
        if val is None:
            record_rejection(node, *context_period[:-1], "invalid_value")
            continue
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
                    "expanded_consolidation": expanded,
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
    if include_totals:
        rows.extend(read_geographic_adjustments(root, rows))
    return [
        row
        for row in rows
        if include_totals
        or row["fixed_axis"] is None
        or len(singles[row["metric"], row["axis"]]) < 2
    ]
