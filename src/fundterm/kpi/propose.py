"""Proposing a KPI list for one company.

The starting point is an industry template; the model then adapts it to what the
company actually reports in its newest earnings document, because a template
that names "Subscribers" for a company that reports "Memberships" produces
quotes the evidence check can never confirm.
"""

from pydantic import BaseModel, Field

from fundterm.kpi.documents import (
    Unsupported,
    choose_document,
    earnings_filings,
    fetch_document,
)
from fundterm.kpi.templates import template_for
from fundterm.llm.base import LlmError, LlmProvider
from fundterm.providers.sec.client import SecClient

PROMPT_VERSION = "kpi-propose-1"


class Entry(BaseModel):
    name: str
    unit: str = ""


class Proposal(BaseModel):
    entries: list[Entry] = Field(default_factory=list)


INSTRUCTIONS = """\
Du wählst die Kennzahlen aus, die ein Unternehmen in seinen Quartalsberichten \
selbst nennt.

- Nimm die Vorlage als Ausgangspunkt.
- Übernimm eine Kennzahl nur, wenn der Bericht sie tatsächlich ausweist.
- Benenne sie genau so, wie sie im Bericht steht, damit ein Zitat gefunden wird.
- Ergänze auffällige Kennzahlen, die die Vorlage nicht enthält, höchstens zwei.
- Gib zu jeder Kennzahl die Einheit an ("USD", "Anzahl", "%").
"""


async def propose(
    provider: LlmProvider, sec: SecClient, cik: str, name: str, filings: list[dict]
) -> list[Entry]:
    template = template_for(name, name)
    base = [Entry(name=item, unit=unit) for item, unit in template]
    newest = earnings_filings(filings, limit=1)
    if not newest:
        return base
    filing = newest[0]
    try:
        documents = await sec.filing_documents(cik, filing.accession)
    except Exception:
        # A missing index must not block the user from editing the template.
        return base
    source = choose_document(filing, documents)
    if isinstance(source, Unsupported):
        return base
    try:
        document = await fetch_document(sec, source)
        answer = await provider.complete(
            instructions=(
                f"{INSTRUCTIONS}\n\nVorlage:\n"
                + "\n".join(f"- {item.name} ({item.unit})" for item in base)
            ),
            text=document.text[:20_000],
            schema=Proposal,
        )
    except LlmError:
        return base
    return [entry for entry in answer.entries if entry.name.strip()] or base
