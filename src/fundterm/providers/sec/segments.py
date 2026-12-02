"""Read dimensional facts from extracted EDGAR XBRL instances."""

import re
from collections import defaultdict
from io import StringIO
from math import isfinite
from typing import cast
from xml.etree import ElementTree as ET

from fundterm.providers.sec.concepts import CONCEPTS
from fundterm.providers.sec.instances import XBRL, taxonomy, unit_name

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
SEGMENT_RESULT = re.compile(
    r"^(?:Segment)?(?:Adjusted)?(?:EBITDA(?:Loss|Margin)?|"
    r"Segment(?:Operating)?(?:Profit(?:Loss)?|Income(?:Loss)?|Contribution)|"
    r"Contribution(?:Profit|Margin))$",
    re.IGNORECASE,
)


def readable_member(member: str) -> str:
    name = member.rsplit(":", 1)[-1].removesuffix("Member")
    name = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])|(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return name.replace("_", " ")


def read_labels(xml: str | None) -> dict[str, str]:
    if not xml:
        return {}
    labels: dict[str, str] = {}
    priorities: dict[str, int] = {}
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
                priority = {"terseLabel": 2, "label": 1}.get(role, 0)
                value = "".join(label.itertext()).strip().removesuffix(" [Member]")
                if member and value and priority > priorities.get(member, 0):
                    labels[member] = value
                    priorities[member] = priority
    return labels


def _dimensions(context: ET.Element, aliases: dict[str, str]) -> dict[str, str] | None:
    axes: dict[str, str] = {}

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
                    continue
                if axis == CONSOLIDATION and member.endswith(":CorporateNonSegmentMember"):
                    axis = "us-gaap:StatementBusinessSegmentsAxis"
                if axis not in AXES or axis in axes:
                    return None
                axes[axis] = member
    return axes if len(axes) <= 2 else None


def parse_segments(
    xml: str, filing: dict, label_xml: str | None = None, *, include_totals: bool = False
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
    root = parser.root  # type: ignore[attr-defined]
    contexts = {}
    for context in root.findall(XBRL + "context"):
        axes = _dimensions(context, aliases)
        start = context.findtext(f"{XBRL}period/{XBRL}startDate")
        end = context.findtext(f"{XBRL}period/{XBRL}endDate")
        if axes is not None and start and end:
            contexts[context.get("id")] = (start, end, axes)
    units = {unit.get("id"): unit_name(unit) for unit in root.findall(XBRL + "unit")}
    rows = []
    singles: dict[tuple[str, str], set[str]] = defaultdict(set)
    for node in root:
        uri, _, local = node.tag.lstrip("{").partition("}")
        prefix = taxonomy(uri) or prefixes.get(uri)
        context_period = contexts.get(node.get("contextRef"))
        unit = units.get(node.get("unitRef"))
        if not prefix or not context_period or not unit or node.text is None:
            continue
        tag = f"{prefix}:{local}"
        start, end, axes = context_period
        metric = METRICS.get(tag)
        if metric is None:
            if not SEGMENT_RESULT.fullmatch(local):
                continue
            if axes and "business" not in {AXES[axis] for axis in axes}:
                continue
            metric = "segment_metric"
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
            "unit": unit,
            "start": start,
            "end": end,
            "val": val,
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
                singles[tag, axis].add(member)
            rows.append(
                {
                    **fact,
                    "axis": axis,
                    "member": member,
                    "label": labels.get(member, readable_member(member)),
                    "fixed_axis": fixed_axis,
                    "fixed_member": fixed_member,
                    "fixed_label": labels.get(fixed_member, readable_member(fixed_member))
                    if fixed_member
                    else None,
                }
            )
    return [
        row
        for row in rows
        if row["fixed_axis"] is None or len(singles[row["tag"], row["axis"]]) < 2
    ]
