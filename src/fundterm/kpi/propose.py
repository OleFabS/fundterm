"""Suggest operational KPIs from the newest available earnings document."""

import asyncio
import re
from typing import TYPE_CHECKING, Literal
from xml.etree.ElementTree import ParseError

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
from fundterm.providers.sec.segments import parse_segments, read_labels, readable_member

if TYPE_CHECKING:
    from fundterm.services.company import CompanyService

PROMPT_VERSION = "kpi-propose-7"
MAX_KPI_ENTRIES = 150
SEGMENT_FILING_LIMIT = 4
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
GAAP_GROWTH_BASE = re.compile(
    r"\b(?:revenues?|sales|umsatz|net (?:income|loss)|operating (?:income|profit|loss)"
    r"|earnings per share|eps)\b",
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
- Schreibe die Zeile und den Abschnitt wörtlich ab. Setze einen ausgewiesenen Abschnitt,
  ein Segment oder eine Region vor die Kennzahl: „Abschnitt: Zeile“. Steht die Region in
  der Zeile und die Kennzahl darüber, setze die Region vor die Kennzahl. Belasse
  Abkürzungen wie im Beleg. Übernimm „Total“ nur aus der Zeile für den Gesamtwert.
  Der Name enthält nur die Kennzahl, keine Periode, kein Datum,
  keinen Wert, keine Näherung (z. B. „approx.“) und keine Anmerkung
  (z. B. „duplicate check“). Die Periode kommt aus der Extraktion.
- Unterscheide Betrag, Anzahl, Quote oder Wachstumsrate im Namen und wähle dazu
  die passende Einheit. Nenne bei Wachstum die ausgewiesene Vergleichsbasis
  wie Vorjahresvergleich (YoY) oder Vorquartalsvergleich (QoQ) und die
  ausgewiesene Währungsbasis wie USD oder FX-neutral.
  Verwende dafür das Format „Abschnitt: Zeile (YoY, FX-neutral)“ oder ohne Abschnitt
  „Zeile (YoY, FX-neutral)“. Ergänze USD nur, wenn der Bericht die Rate ausdrücklich so bezeichnet.
  Ergänze „growth“, wenn die Zeile unter einer ausgewiesenen Wachstumstabelle steht
  und der Zeilenname allein auch einen Betrag oder eine Anzahl bezeichnen könnte.
- Nenne bei Anteilen, Raten und relativen Vergleichen den Nenner und die
  verglichenen Gruppen, sofern berichtet. Übernimm den genauen Umfang aus
  dem Bericht, etwa Gesamtbestand oder Teilbestand, sowie Bezugsgrößen
  wie „pro Nutzer“.
- Verwende USD, EUR, Anzahl, %, bps ohne Skalierung."""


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

MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?"
    r"|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
YEAR = r"(?:19|20)\d{2}"
PERIOD = (
    rf"(?:Q[1-4]|H[12]|FY)\s*['’]?\s*(?:{YEAR}|\d{{2}})?"
    rf"|{YEAR}\s*[- ]?\s*(?:Q[1-4]|H[12])|{YEAR}"
    rf"|{YEAR}[-/]\d{{1,2}}[-/]\d{{1,2}}"
    rf"|\d{{1,2}}[./-]\d{{1,2}}[./-](?:{YEAR}|\d{{2}})"
    rf"|(?:\d{{1,2}}\s+)?{MONTH}\.?\s+{YEAR}"
    rf"|{MONTH}\.?\s+\d{{1,2}},?\s+{YEAR}"
    rf"|\d{{1,2}}\s+{MONTH}\.?\s*['’]\d{{2}}"
)
NUMBER = r"[+-]?\d+(?:[.,]\d+)*"
SCALE = r"(?:[kmbt]|bn|mn|thousand|million|billion|trillion)"
QUANTITY = rf"(?:[$€£]\s*{NUMBER}(?:\s*{SCALE})?|{NUMBER}\s*(?:%|bps|{SCALE}|USD|EUR))"
VALUE = rf"(?:{QUANTITY}|{NUMBER})(?:\s+per\s+(?:day|week|month|quarter|year))?"
APPROXIMATION = r"(?:approx\.?|approximately|around|about|~|≈)\s*"
NOTE = r"(?:duplicate\s+check|check\s+(?:for\s+)?duplicates?)"
DATED = rf"(?:(?:as\s+of|for|at)\s+)?(?:{PERIOD})"
NAME_DETAIL = rf"{DATED}|(?:{APPROXIMATION})?{VALUE}|{NOTE}"
PARENTHESIS = re.compile(r"\s*\(([^()]*)\)")
DETAIL = re.compile(NAME_DETAIL, re.IGNORECASE)
DETAIL_SUFFIX = re.compile(
    rf"(?:\s*[,;:=–—]\s*|\s+-\s+)(?:{NAME_DETAIL})$"
    rf"|\s+(?:{DATED}|{APPROXIMATION}{VALUE}|{NOTE}|{QUANTITY})$",
    re.IGNORECASE,
)


def _clean_name(name: str) -> str:
    def clean_parenthesis(match: re.Match[str]) -> str:
        # Keep qualifiers such as abbreviations, regions and growth types.
        parts = re.split(r"(\s*;\s*|,\s+(?![\s\d]))", match[1])
        retained: list[str] = []
        for index in range(0, len(parts), 2):
            part = parts[index]
            if DETAIL.fullmatch(part.strip()):
                continue
            if retained:
                retained.append(parts[index - 1])
            retained.append(part)
        if not retained:
            return ""
        prefix = match[0][: match.start(1) - match.start()]
        return prefix + "".join(retained) + ")"

    name = PARENTHESIS.sub(clean_parenthesis, name).strip()
    while (cleaned := DETAIL_SUFFIX.sub("", name).rstrip()) != name:
        name = cleaned
    return name


def normalize_unit(unit: str) -> str | None:
    folded = unit.strip().casefold()
    return UNIT_ALIASES.get(folded) or UNIT_ALIASES.get(CURRENCY_SCALE.sub("", folded).strip())


def _segment_labels(
    xml: str, filing: dict, labels: str | None, presentation: str | None
) -> set[tuple[str, str, str]]:
    facts = parse_segments(xml, filing, labels, presentation)
    alternate_labels = [read_labels(labels, {role: 1}) for role in ("terseLabel", "verboseLabel")]
    coverage: set[tuple[str, str, str]] = set()
    for fact in facts:
        member = fact["member"]
        names = {fact["label"], readable_member(member)}
        for lookup in alternate_labels:
            if label := lookup.get(member):
                names.add(label)
                if alias := re.fullmatch(r'(.+?)\s+\(["“]?([\w&]+)["”]?\)', label):
                    names.update(alias.groups())
        coverage.update((label, fact["metric"], fact["tag"]) for label in names if label.strip())
    return coverage


async def segment_coverage(
    company: "CompanyService", cik: str, filings: list[dict]
) -> set[tuple[str, str, str]]:
    """Collect labels for metrics actually present in recent periodic XBRL filings."""
    periodic = [
        filing
        for filing in filings
        if filing.get("form", "").removesuffix("/A") in PERIODIC_FORMS and filing.get("isXBRL") == 1
    ]
    periodic.sort(key=lambda filing: filing.get("reportDate") or filing["filingDate"], reverse=True)
    by_accession: dict[str, dict] = {}
    for filing in periodic:
        by_accession.setdefault(filing["accessionNumber"], filing)
    coverage: set[tuple[str, str, str]] = set()
    for filing in list(by_accession.values())[:SEGMENT_FILING_LIMIT]:
        try:
            xml, labels, presentation = await company._instance_documents(
                cik, filing, labels=True, presentation=True
            )
            if xml:
                coverage.update(
                    await asyncio.to_thread(_segment_labels, xml, filing, labels, presentation)
                )
        except (SecError, ParseError):
            continue
    return coverage


async def propose(
    provider: LlmProvider,
    sec: SecClient,
    cik: str,
    name: str,
    filings: list[dict],
    *,
    sic_description: str | None = None,
    xbrl_segments: set[tuple[str, str, str]] | None = None,
) -> ProposalResult:
    base = [Entry(name=item, unit=unit) for item, unit in template_for(sic_description, name)]
    excluded: list[str] = []
    xbrl_excluded: list[str] = []

    def terms(value: str) -> str:
        return " " + " ".join(re.findall(r"\w+", value.casefold().replace("&", " and "))) + " "

    coverage = [
        (label, terms(label), metric, tag)
        for label, metric, tag in sorted(xbrl_segments or ())
        if terms(label).strip() and metric in {"revenue", "operating_income", "segment_metric"}
    ]

    def already_in_xbrl(entry: Entry) -> bool:
        name = terms(entry.name)
        if CHANGE_METRIC.search(name) or ADJUSTED_GROWTH.search(entry.name):
            return False
        for _, member, metric, tag in coverage:
            if member not in name:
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
        if "growth" in metric[0].casefold() and (
            ADJUSTED_GROWTH.search(entry.name) or not GAAP_GROWTH_BASE.search(entry.name)
        ):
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
                        f"- {label.strip()} ({tag})"
                        for label, tag in sorted({(label, tag) for label, _, _, tag in coverage})
                    )
                ),
                text=document.text,
                schema=Proposal,
            )
        except LlmError:
            return fallback("Das Sprachmodell konnte den Ergebnisbericht nicht auswerten.")
        entries_by_name: dict[str, Entry] = {}
        for entry in answer.entries:
            clean_name = _clean_name(entry.name)
            unit = normalize_unit(entry.unit)
            if not clean_name or unit is None:
                continue
            cleaned = Entry(name=clean_name, unit=unit)
            if eligible(cleaned):
                key = " ".join(clean_name.casefold().split())
                entries_by_name.setdefault(key, cleaned)
        entries = list(entries_by_name.values())
        if not entries:
            return fallback("Das Sprachmodell hat keine operativen Kennzahlen vorgeschlagen.")
        reason = with_exclusions(
            f"Aus dem Ergebnisbericht ({filing.form}, {filing.filed}) ausgewählt."
        )
        if len(entries) > MAX_KPI_ENTRIES:
            reason += (
                f" Der Vorschlag wurde von {len(entries)} auf {MAX_KPI_ENTRIES} Kennzahlen gekürzt."
            )
        return ProposalResult(entries=entries[:MAX_KPI_ENTRIES], source="model", reason=reason)
    return fallback("Kein Ergebnisbericht gefunden.")
