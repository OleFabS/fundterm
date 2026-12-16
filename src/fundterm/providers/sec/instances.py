"""Convert extracted EDGAR XBRL instances into companyfacts."""

from math import isfinite
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from fundterm.providers.sec.normalize import PERIODIC_FORMS

XBRL = "{http://www.xbrl.org/2003/instance}"
EXPLICIT_MEMBER = "{http://xbrl.org/2006/xbrldi}explicitMember"
COVER_SHARES = "EntityCommonStockSharesOutstanding"


def missing_filings(payload: dict, filings: list[dict]) -> list[dict]:
    accessions = {
        fact.get("accn")
        for namespace, tags in payload.get("facts", {}).items()
        if namespace in {"us-gaap", "ifrs-full"}
        for concept in tags.values()
        for facts in concept.get("units", {}).values()
        for fact in facts
    }
    return [
        row
        for row in filings
        if row.get("isXBRL") == 1
        and row["accessionNumber"] not in accessions
        and (
            row.get("form") in PERIODIC_FORMS
            or row.get("form") == "6-K"
            and row.get("reportDate")
            and row["reportDate"] < row["filingDate"]
        )
    ]


def instance_name(index: dict, primary: str, form: str) -> str | None:
    stem, dot, extension = primary.rpartition(".")
    if not dot or "/" in primary or "\\" in primary:
        return None
    documents = {
        item["name"]
        for item in index.get("directory", {}).get("item", [])
        if "/" not in item["name"] and "\\" not in item["name"]
    }
    names = {name for name in documents if name.endswith("_htm.xml")}
    expected = f"{stem}_{extension}.xml"
    if expected in names:
        return expected
    # Some 6-K cover reports embed the only XBRL financials in an exhibit.
    if form == "6-K" and len(names) == 1:
        return next(iter(names))
    if form.removesuffix("/A") in {"10-K", "10-Q", "20-F", "40-F"}:
        standalone = {
            name
            for name in documents
            if name.endswith(".xml") and name.removesuffix(".xml") + ".xsd" in documents
        }
        if len(standalone) == 1:
            return standalone.pop()
    return None


def taxonomy(uri: str) -> str:
    parsed = urlsplit(uri)
    if parsed.hostname == "fasb.org" and parsed.path.startswith("/us-gaap/"):
        return "us-gaap"
    if parsed.hostname == "xbrl.sec.gov" and parsed.path.startswith("/dei/"):
        return "dei"
    if parsed.hostname == "xbrl.ifrs.org" and parsed.path.endswith("/ifrs-full"):
        return "ifrs-full"
    return ""


def precision(decimals: str | None) -> float:
    return float(decimals) if decimals is not None else -float("inf")


def unit_name(unit: ET.Element) -> str:
    def measures(node: ET.Element) -> str:
        return "*".join(
            value.strip().rsplit(":", 1)[-1]
            for value in (measure.text or "" for measure in node.iter(XBRL + "measure"))
        )

    divide = unit.find(XBRL + "divide")
    if divide is None:
        return measures(unit)
    return "/".join(measures(node) for node in divide)


def parse_instance(xml: str, filing: dict) -> dict:
    root = ET.fromstring(xml)
    contexts = {}
    for context in root.findall(XBRL + "context"):
        dimensioned = any(
            len(node) or (node.text or "").strip()
            for name in ("segment", "scenario")
            for node in context.iter(XBRL + name)
        )
        members = list(context.iter(EXPLICIT_MEMBER))
        stock_class = None
        if dimensioned:
            if len(members) != 1 or members[0].get("dimension", "").split(":")[-1] not in {
                "StatementClassOfStockAxis",
                "ClassesOfShareCapitalAxis",
            }:
                continue
            stock_class = members[0].text
            if not stock_class:
                continue
        end = (
            context.findtext(f"{XBRL}period/{XBRL}endDate")
            or context.findtext(f"{XBRL}period/{XBRL}instant")
            or ""
        ).strip() or None
        if end:
            start = (context.findtext(f"{XBRL}period/{XBRL}startDate") or "").strip() or None
            contexts[context.get("id")] = {
                "start": start,
                "end": end,
                **({"stock_class": stock_class} if stock_class else {}),
            }
    units = {unit.get("id"): unit_name(unit) for unit in root.findall(XBRL + "unit")}
    result: dict = {}
    for node in root:
        uri, _, tag = node.tag.lstrip("{").partition("}")
        ns = taxonomy(uri)
        context_period = contexts.get(node.get("contextRef"))
        unit = units.get(node.get("unitRef"))
        if not ns or not context_period or not unit or node.text is None:
            continue
        if context_period.get("stock_class") and (ns, tag) != ("dei", COVER_SHARES):
            continue
        # The extracted instance already contains scaled values.
        value: int | float
        try:
            value = int(node.text)
        except ValueError:
            try:
                value = float(node.text)
            except ValueError:
                continue
            if not isfinite(value):
                continue
        if node.get("sign") == "-":
            value = -abs(value)
        result.setdefault(ns, {}).setdefault(tag, {"units": {}})["units"].setdefault(
            unit, []
        ).append(
            {
                **context_period,
                "val": value,
                "accn": filing["accessionNumber"],
                "form": filing["form"],
                "filed": filing["filingDate"],
                **(
                    {"report_end": filing["reportDate"]}
                    if (ns, tag) == ("dei", COVER_SHARES) and filing.get("reportDate")
                    else {}
                ),
            }
        )
    return result


def merge_instance(payload: dict, instance: dict) -> None:
    for ns, taxonomy_facts in instance.items():
        concepts = payload.setdefault("facts", {}).setdefault(ns, {})
        for tag, concept in taxonomy_facts.items():
            units = concepts.setdefault(tag, {"units": {}})["units"]
            for unit, incoming in concept["units"].items():
                by_period: dict[tuple, dict] = {}
                for fact in (*units.get(unit, []), *incoming):
                    key: tuple = (fact.get("start"), fact["end"])
                    if (ns, tag) == ("dei", COVER_SHARES):
                        key += (fact.get("accn"), fact.get("stock_class"))
                    existing = by_period.get(key)
                    if existing is None or fact["filed"] > existing["filed"]:
                        by_period[key] = fact
                units[unit] = list(by_period.values())
