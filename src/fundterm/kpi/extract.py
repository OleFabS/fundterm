"""Asking the model for one value plus where it found it, per KPI.

The contract with the model is narrow on purpose: for each KPI it returns either
a figure with its row and column or a verbatim prose quote, or "not reported".
The evidence check (verify.py) locates the evidence in the document and decides
whether the answer stands.
"""

from collections.abc import Callable

from pydantic import BaseModel

from fundterm.kpi.text import Document
from fundterm.llm.base import LlmProvider

PROMPT_VERSION = "kpi-extract-9"
# Each request stays small: local models degrade on long documents, and a
# failed request must not lose the whole quarter.
CHUNK_CHARACTERS = 12_000


class KpiValue(BaseModel):
    """One KPI as the model reports it."""

    name: str
    found: bool
    value: float | None = None
    unit: str = ""
    period: str = ""
    column: str = ""
    row: str = ""
    quote: str = ""

    # A provider failure, not "not reported": the cell is stored as failed and
    # can be retried, so a model outage never looks like an absent figure.
    error: str = ""

    @property
    def base_value(self) -> float | None:
        if self.value is not None and self.unit == "%":
            return self.value / 100
        return self.value


class Extraction(BaseModel):
    """The answer for one chunk.

    The request carries one KPI at a time, so a small model cannot confuse two
    rows of the same table; the response shape therefore stays flat, which is
    what local servers handle reliably.
    """

    found: bool
    # A string, not a number: a nullable numeric field is collapsed into the
    # neighbouring field by small models, which then lose the value entirely.
    # Models emit either form, so a number is accepted and read as text.
    value: str | int | float = ""
    unit: str = ""
    column: str = ""
    row: str = ""
    quote: str = ""


INSTRUCTIONS = """\
Du liest einen Quartalsbericht eines börsennotierten Unternehmens und trägst für \
jede angefragte Kennzahl eine Zahl ein.

Regeln:
- Nenne nur Zahlen, die wörtlich im Text stehen. Rechne nicht und schätze nicht.
- Trage in `value` die Zahl als einzelne Zahl ohne Einheit und ohne Komma ein, \
zum Beispiel 738192000000.
- Trage in `row` die Zeilenbezeichnung ein, exakt wie sie im Text steht, zum \
Beispiel "Copper concentrate shipments".
- Bei einem Regions- oder Segmentblock verwende in `row` "Abschnitt: Zeile", \
  zum Beispiel "Asia: Revenue". Übernimm Abschnitt und Zeile aus derselben Tabelle. \
  Für währungsbereinigtes Wachstum verwende die ausdrücklich bereinigte Zeile.
- Ohne passende Tabellenzeile lass `row` und `column` leer und kopiere in `quote` einen kurzen, \
  wörtlichen Satzausschnitt mit Kennzahl und Zahl aus dem Bericht.
- Prozentwerte gib als Prozentpunkte an: "62.7319%" wird zu value 62.7319 und unit "%".
- Gib die Zahl so an, wie sie in voller Höhe lautet: "738,192" unter der \
Überschrift "in millions" wird zu 738192000000.
- Stehen in der Zeile mehrere Jahre, nenne in `column` den Spaltenkopf der \
verwendeten Quartalsspalte, exakt wie er in der Kopfzeile steht (z. B. "Q2'19").
- Bei mehrfachen Jahresspalten nach Regionen verwende für Gesamtwerte nur die Gesamtspalte. \
  Nenne ihren gedruckten Namen und das Jahr als \
  "Worldwide | 2019". Bei einer passenden Tabelleneinheit, zum Beispiel
  7,382.619 koebd sind 7382619 Barrel Öläquivalent pro Tag.
- Verwende ausschließlich Istwerte des angefragten Quartals.
- Steht die Kennzahl nicht im Text, setze `found` auf false und lass die übrigen \
Felder leer. Erfinde nichts.

Antworte nur mit einem JSON-Objekt mit den Feldern found, value, unit, row, column, quote.
"""


def chunk(
    document: Document,
    limit: int = CHUNK_CHARACTERS,
    *,
    ranges: list[tuple[int, int]] | None = None,
) -> list[tuple[int, int]]:
    """Split text ranges on paragraph boundaries, preserving document offsets."""
    spans = []
    for start, stop in ranges if ranges is not None else [(0, len(document.text))]:
        while start < stop:
            end = min(stop, start + limit)
            if end < stop:
                boundary = document.text.rfind("\n", start, end)
                if boundary <= start:
                    boundary = document.text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary
            if document.text[start:end].strip():
                spans.append((start, end))
            start = end
    return spans


def parse_value(raw: str) -> float | None:
    """Read a number from the model's string, accepting "738,192,000,000" too."""
    text = (raw or "").strip().replace(" ", "").replace("\u00a0", "")
    text = text.replace("$", "").replace("\u20ac", "").replace("\u00a3", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def instructions_for(kpis: list[str], period: str) -> str:
    names = "\n".join(f"- {name}" for name in kpis)
    return (
        f"{INSTRUCTIONS}\nDie angefragte Periode ist {period}.\n\nAngefragte Kennzahlen:\n{names}"
    )


async def extract(
    provider: LlmProvider,
    document: Document,
    kpis: list[str],
    period: str,
    *,
    spans: list[tuple[int, int]] | None = None,
    on_call: Callable[[], None] | None = None,
) -> list[KpiValue]:
    """Ask for every KPI separately and merge the answers.

    One request per KPI keeps each answer small and lets a failure on one KPI
    leave the others intact.
    """
    spans = chunk(document) if spans is None else spans
    answers: list[KpiValue] = []
    for name in kpis:
        answers.append(await _one(provider, document, name, period, spans, on_call))
    return answers


async def _one(
    provider: LlmProvider,
    document: Document,
    name: str,
    period: str,
    spans: list[tuple[int, int]],
    on_call: Callable[[], None] | None,
) -> KpiValue:
    """The answer for one KPI.

    Every chunk is asked, and the answers are merged: the first chunk that
    names a value wins, but a chunk that only reports the row is completed by a
    later one that carries the figure. A provider failure on one chunk is
    recorded, not swallowed: if no chunk yields an answer the cell is marked
    failed rather than "not reported", and if another chunk succeeds the failure
    stays in the error field so the caller can still surface it.
    """
    instructions = instructions_for([name], period)
    merged: KpiValue | None = None
    errors: list[str] = []
    for start, end in spans:
        text = document.text[start:end]
        try:
            result = await provider.complete(
                instructions=instructions, text=text, schema=Extraction
            )
        except Exception as error:
            # A provider failure on one chunk must not discard the KPIs that
            # already have answers; the next chunk may still find this one.
            errors.append(str(error))
            continue
        finally:
            if on_call is not None:
                on_call()
        if not result.found:
            continue
        answer = KpiValue(
            name=name,
            found=True,
            value=parse_value(str(result.value)) if str(result.value).strip() else None,
            unit=result.unit,
            period=period,
            column=result.column,
            row=result.row,
            quote=result.quote,
        )
        if answer.value is not None:
            return answer
        merged = merged or answer
    if merged is not None:
        return merged.model_copy(update={"error": "; ".join(errors)})
    if errors:
        return KpiValue(name=name, found=False, period=period, error="; ".join(errors))
    return KpiValue(name=name, found=False, period=period)
