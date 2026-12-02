"""Suggest operational KPIs from the newest available earnings document."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from fundterm.kpi.documents import (
    PERIODIC_FORMS,
    Unsupported,
    choose_document,
    classify_6k,
    earnings_filings,
    fetch_document,
)
from fundterm.kpi.templates import template_for
from fundterm.llm.base import LlmError, LlmProvider
from fundterm.providers.sec.client import SecClient, SecError

PROMPT_VERSION = "kpi-propose-4"
KNOWN_SEGMENT_REVENUE = {
    "1065280": {
        "ucan",
        "emea",
        "latam",
        "apac",
        "united states and canada",
        "latin america",
        "asia pacific",
    },
    "1045810": {
        "data center",
        "gaming",
        "hyperscale",
        "edge computing",
        "graphics",
        "compute and networking",
    },
    "1543151": {"mobility", "delivery", "freight", "emea", "latam", "apac", "us and can"},
}
XBRL_METRIC = re.compile(
    r"\b(?:net )?(?:revenues?|sales|umsatz|operating (?:income|profit|loss))\b"
)
CHANGE_METRIC = re.compile(r"\b(?:growth|change|margin|wachstum)\b")
DERIVED_METRIC = re.compile(
    r"\b(?:margins?|free cash flow|fcf|revenue growth)\b"
    r"|\b(?:y\s*[/.-]\s*y|yoy|year[ -]over[ -]year)\s+(?:%\s*)?growth\b"
    r"|\bgrowth\s*\(?\s*(?:y\s*[/.-]\s*y|yoy|year[ -]over[ -]year)\b",
    re.IGNORECASE,
)
ADJUSTED_GROWTH = re.compile(
    r"\b(?:f\s*/?\s*x[ -]+neutral|constant[ -]currency|organic)\b", re.IGNORECASE
)
SEGMENT_OR_REGION = re.compile(
    r"\b(?:segments?|regions?|regional|geographic|ucan|emea|latam|apac|"
    r"united states|u\.s\.|canada|europe|middle east|africa|"
    r"(?:north|south|latin) america|asia(?:[ -]pacific)?|"
    r"international|domestic|americas|greater china|china|japan)\b",
    re.IGNORECASE,
)
MONTHLY_SALES = re.compile(
    r"\breports (?:fiscal )?(?:monthly|january|february|march|april|may|june|"
    r"july|august|september|october|november|december) sales\b",
    re.IGNORECASE,
)
INSTRUCTIONS = """\
Erfasse alle berichteten operativen Ist-Kennzahlen des einzelnen Berichtsquartals.
- Gehe jede Zeile der KPI-Tabellen sowie die Kennzahlen im Text durch.
  Verwende die Branchenvorlage als Orientierung. Es gibt keine Höchstzahl.
- Nimm z. B. MAPCs, Trips, Gross Bookings (auch je Segment), Take Rate,
  währungsbereinigte Wachstumsraten und ausgewiesene Non-GAAP-Kennzahlen auf.
- Schließe Guidance, TTM-, reine YTD- oder Jahreswerte und eingestellte Kennzahlen aus.
- Schließe GAAP-Posten aus dem Financials-Tab und daraus berechenbare Kennzahlen aus.
- Schließe Werte aus, die der Tab Segmente & KPIs bereits aus XBRL liefert.
  Ein währungsbereinigtes Wachstum ist eine eigene Kennzahl.
- Verwende die Namen des Berichts. Kennzeichne Segmente, Regionen und Wachstumsraten
  ausdrücklich. Verwende USD, EUR, Anzahl, %, bps ohne Skalierung."""


class Entry(BaseModel):
    name: str
    unit: str = ""


class Proposal(BaseModel):
    entries: list[Entry] = Field(default_factory=list)


class ProposalResult(Proposal):
    source: Literal["template", "model"]
    reason: str


UNIT_ALIASES = {
    "$": "USD",
    "usd": "USD",
    "us$": "USD",
    "€": "EUR",
    "eur": "EUR",
    "anzahl": "Anzahl",
    "count": "Anzahl",
    "units": "Anzahl",
    "%": "%",
    "percent": "%",
    "percentage": "%",
    "bps": "bps",
    "basis point": "bps",
    "basis points": "bps",
}
CURRENCY_SCALE = re.compile(
    r"\(?\b(?:thousands?|millions?|billions?|trillions?|tausend|millionen|milliarden|billionen)"
    r"\b\)?",
    re.IGNORECASE,
)


def normalize_unit(unit: str) -> str | None:
    folded = unit.strip().casefold()
    return UNIT_ALIASES.get(folded) or UNIT_ALIASES.get(CURRENCY_SCALE.sub("", folded).strip())


async def propose(
    provider: LlmProvider,
    sec: SecClient,
    cik: str,
    name: str,
    filings: list[dict],
    *,
    sic_description: str | None = None,
    xbrl_segments: list[dict] | None = None,
) -> ProposalResult:
    base = [Entry(name=item, unit=unit) for item, unit in template_for(sic_description, name)]
    excluded: list[str] = []
    xbrl_excluded: list[str] = []

    def terms(value: str) -> str:
        return " " + " ".join(re.findall(r"\w+", value.casefold().replace("&", " and "))) + " "

    known = [
        (terms(label), "revenue", "Umsatz")
        for label in sorted(KNOWN_SEGMENT_REVENUE.get(str(int(cik)), set()))
    ]
    coverage = known + [
        (terms(row["label"]), row["metric"], row["tag"])
        for row in (xbrl_segments or [])
        if row.get("label") and row["label"].strip()
    ]

    def already_in_xbrl(entry: Entry) -> bool:
        name = terms(entry.name)
        if CHANGE_METRIC.search(name) or ADJUSTED_GROWTH.search(entry.name):
            return False
        for label, metric, tag in coverage:
            if label not in name:
                continue
            if metric == "revenue" and re.search(r"\b(?:revenues?|sales|umsatz)\b", name):
                return True
            if metric == "operating_income" and XBRL_METRIC.search(name) and " operating " in name:
                return True
            if metric == "segment_metric":
                raw_tag = tag.split(":")[-1]
                tag_words = terms(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw_tag))
                if tag_words in name:
                    return True
        return False

    def eligible(entry: Entry) -> bool:
        if already_in_xbrl(entry):
            xbrl_excluded.append(entry.name.strip())
            return False
        metric = DERIVED_METRIC.search(entry.name)
        if not metric or SEGMENT_OR_REGION.search(entry.name):
            return True
        if "growth" in metric[0].casefold() and ADJUSTED_GROWTH.search(entry.name):
            return True
        excluded.append(entry.name.strip())
        return False

    base = [entry for entry in base if eligible(entry)]

    def with_exclusions(reason: str) -> str:
        if excluded:
            reason += " Aus GAAP-Posten im Financials-Tab ableitbar: " + ", ".join(excluded) + "."
        if xbrl_excluded:
            reason += " Aus XBRL verfügbar: " + ", ".join(dict.fromkeys(xbrl_excluded)) + "."
        return reason

    def fallback(reason: str) -> ProposalResult:
        return ProposalResult(entries=base, source="template", reason=with_exclusions(reason))

    candidates = earnings_filings(filings, limit=len(filings))
    # A quarterly release is usually more focused than the periodic filing
    # that follows it. Compare periodic filings by the end of the covered period.
    candidates.sort(
        key=lambda filing: (
            filing.report_date or filing.filed
            if filing.base_form in PERIODIC_FORMS
            else filing.filed
        ),
        reverse=True,
    )
    for filing in candidates:
        try:
            documents = await sec.filing_documents(cik, filing.accession)
            source = choose_document(filing, documents)
            if isinstance(source, Unsupported):
                return fallback(source.reason)
            document = await fetch_document(sec, source)
        except SecError as error:
            return fallback(f"SEC-Dokument nicht verfügbar ({error})")
        if filing.base_form == "6-K" and classify_6k(document.text) == "not_results":
            continue
        if filing.base_form == "8-K" and MONTHLY_SALES.search(document.text[:500]):
            continue
        if not document.text.strip():
            return fallback("Der Ergebnisbericht enthält keinen auswertbaren Text.")
        try:
            answer = await provider.complete(
                instructions=(
                    f"{INSTRUCTIONS}\n\nBranchenvorlage:\n"
                    + "\n".join(f"- {entry.name} ({entry.unit})" for entry in base)
                    + "\n\nBereits aus XBRL verfügbar:\n"
                    + "\n".join(
                        f"- {label.strip()} ({tag})" for label, _, tag in sorted(set(coverage))
                    )
                ),
                text=document.text,
                schema=Proposal,
            )
        except LlmError:
            return fallback("Das Sprachmodell konnte den Ergebnisbericht nicht auswerten.")
        entries = [
            Entry(name=entry.name.strip(), unit=unit)
            for entry in answer.entries
            if entry.name.strip()
            and eligible(entry)
            and (unit := normalize_unit(entry.unit)) is not None
        ]
        if not entries:
            return fallback("Das Sprachmodell hat keine operativen Kennzahlen vorgeschlagen.")
        return ProposalResult(
            entries=entries,
            source="model",
            reason=with_exclusions(
                f"Aus dem Ergebnisbericht ({filing.form}, {filing.filed}) ausgewählt."
            ),
        )
    return fallback("Kein Ergebnisbericht gefunden.")
