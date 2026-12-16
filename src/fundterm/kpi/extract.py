"""Ask for KPI values and evidence, then merge answers across document sections."""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from pydantic import BaseModel, WithJsonSchema

from fundterm.kpi.sections import operating_sections
from fundterm.kpi.text import Document
from fundterm.llm.base import LlmProvider

JOB_PROMPT_VERSION = "kpi-extract-10"
JOB_BATCH_SIZE = 8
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


class NamedExtraction(Extraction):
    name: str


class BatchExtraction(BaseModel):
    # Inline the item schema: OpenAI-compatible endpoints reject $ref in the
    # extraction schema. Use the same Pydantic validation for each result.
    values: Annotated[
        list[NamedExtraction],
        WithJsonSchema({"type": "array", "items": NamedExtraction.model_json_schema()}),
    ]


VALUE_RULES = """\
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
"""

INSTRUCTIONS = (
    VALUE_RULES
    + """\
- Steht die Kennzahl nicht im Text, setze `found` auf false und lass die übrigen \
Felder leer. Erfinde nichts.

Antworte nur mit einem JSON-Objekt mit den Feldern found, value, unit, row, column, quote.
"""
)


BATCH_INSTRUCTIONS = (
    VALUE_RULES
    + """\
- Steht die Kennzahl nicht im Text, lass sie aus. Erfinde nichts.

Antworte mit einem JSON-Objekt mit dem Array values. Trage für jeden Treffer name, found, \
value, unit, row, column und quote ein. Kopiere in name die angefragte Kennzahl exakt und \
setze found auf true. Verwende ein leeres Array, wenn keine Kennzahl vorkommt.
"""
)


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
    instructions = BATCH_INSTRUCTIONS if len(kpis) > 1 else INSTRUCTIONS
    return (
        f"{instructions}\nDie angefragte Periode ist {period}.\n\nAngefragte Kennzahlen:\n{names}"
    )


def job_spans(document: Document, form: str) -> list[tuple[int, int]]:
    """Select the text spans that the KPI job sends for this filing form."""
    ranges = operating_sections(document, form) if form in {"10-Q", "10-K"} else None
    return chunk(document, ranges=ranges)


async def extract(
    provider: LlmProvider,
    document: Document,
    kpis: list[str],
    period: str,
    *,
    spans: list[tuple[int, int]] | None = None,
    on_call: Callable[[], None] | None = None,
    batch_size: int = 1,
    scan_all: bool = False,
    concurrency: int = 1,
) -> list[KpiValue]:
    """Merge each batch across its sections. The eval keeps single-KPI requests.

    With `scan_all`, every section is read anyway, so up to `concurrency`
    requests run at once; answers still merge in document order, so the result
    matches a sequential run.
    """
    spans = chunk(document) if spans is None else spans
    limit = asyncio.Semaphore(max(1, concurrency))
    answers: list[KpiValue] = []
    for start in range(0, len(kpis), batch_size):
        names = kpis[start : start + batch_size]
        answers.extend(
            await _batch(provider, document, names, period, spans, on_call, scan_all, limit)
        )
    return answers


type CallResult = list[tuple[str, Extraction]] | Exception


async def _call(
    provider: LlmProvider,
    instructions: str,
    text: str,
    names: list[str],
    on_call: Callable[[], None] | None,
    limit: asyncio.Semaphore,
) -> CallResult:
    """One section request; a failure is returned, not raised, so siblings finish."""
    async with limit:
        try:
            if len(names) == 1:
                result = await provider.complete(
                    instructions=instructions, text=text, schema=Extraction
                )
                return [(names[0], result)]
            batch = await provider.complete(
                instructions=instructions, text=text, schema=BatchExtraction
            )
            return [(result.name, result) for result in batch.values]
        except Exception as error:
            return error
        finally:
            if on_call is not None:
                on_call()


async def _batch(
    provider: LlmProvider,
    document: Document,
    names: list[str],
    period: str,
    spans: list[tuple[int, int]],
    on_call: Callable[[], None] | None,
    scan_all: bool,
    limit: asyncio.Semaphore,
) -> list[KpiValue]:
    instructions = instructions_for(names, period)
    merged: dict[str, KpiValue] = {}
    errors: list[str] = []

    def call(start: int, end: int) -> Coroutine[Any, Any, CallResult]:
        return _call(provider, instructions, document.text[start:end], names, on_call, limit)

    # Every section is read regardless under `scan_all`, so the requests can
    # overlap. Otherwise they stay sequential to stop at the first full answer.
    outcomes = await asyncio.gather(*(call(*span) for span in spans)) if scan_all else None
    for index, span in enumerate(spans):
        outcome = outcomes[index] if outcomes is not None else await call(*span)
        if isinstance(outcome, Exception):
            errors.append(str(outcome))
            continue
        for name, result in outcome:
            if name not in names or not result.found:
                continue
            previous = merged.get(name)
            if previous is not None and previous.value is not None:
                continue
            value = parse_value(str(result.value))
            if previous is None or value is not None:
                merged[name] = KpiValue(
                    name=name,
                    found=True,
                    value=value,
                    unit=result.unit,
                    period=period,
                    column=result.column,
                    row=result.row,
                    quote=result.quote,
                )
        if not scan_all and all(
            name in merged and merged[name].value is not None for name in names
        ):
            return [merged[name] for name in names]

    failure = "; ".join(errors)
    answers = []
    for name in names:
        answer = merged.get(name)
        if answer is None:
            answer = KpiValue(name=name, found=False, period=period, error=failure)
        elif answer.value is None:
            answer.error = failure
        answers.append(answer)
    return answers
