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

MAX_ENTRIES = 8
MONTHLY_SALES = re.compile(
    r"\breports (?:fiscal )?(?:monthly|january|february|march|april|may|june|"
    r"july|august|september|october|november|december) sales\b",
    re.IGNORECASE,
)
INSTRUCTIONS = f"""\
Wähle die operativen Kennzahlen, die das Unternehmen selbst hervorhebt.
- Verwende die Branchenvorlage als Orientierung. Du darfst sie vollständig ersetzen.
- Nenne bis zu {MAX_ENTRIES} Kennzahlen, die der vorliegende Bericht tatsächlich ausweist.
- Lass allgemeine GAAP-Posten wie Gesamtumsatz, Nettogewinn und verwässertes EPS weg,
  wenn sie bereits über XBRL im Financials-Tab stehen. Nimm sie nur auf, wenn der
  Nutzer sie ausdrücklich wünscht.
- Benenne jede Kennzahl so, wie sie im Bericht steht, und gib ihre Einheit an.
"""


class Entry(BaseModel):
    name: str
    unit: str = ""


class Proposal(BaseModel):
    entries: list[Entry] = Field(default_factory=list)


class ProposalResult(Proposal):
    source: Literal["template", "model"]
    reason: str


async def propose(
    provider: LlmProvider,
    sec: SecClient,
    cik: str,
    name: str,
    filings: list[dict],
    *,
    sic_description: str | None = None,
) -> ProposalResult:
    base = [Entry(name=item, unit=unit) for item, unit in template_for(sic_description, name)]

    def fallback(reason: str) -> ProposalResult:
        return ProposalResult(entries=base, source="template", reason=reason)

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
                ),
                text=document.text[:20_000],
                schema=Proposal,
            )
        except LlmError:
            return fallback("Das Sprachmodell konnte den Ergebnisbericht nicht auswerten.")
        entries = [entry for entry in answer.entries if entry.name.strip()][:MAX_ENTRIES]
        if not entries:
            return fallback("Das Sprachmodell hat keine operativen Kennzahlen vorgeschlagen.")
        return ProposalResult(
            entries=entries,
            source="model",
            reason=f"Aus dem Ergebnisbericht ({filing.form}, {filing.filed}) ausgewählt.",
        )
    return fallback("Kein Ergebnisbericht gefunden.")
