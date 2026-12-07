"""Reusable evaluation harness for the KPI accuracy test.

The harness is split from the command line so tests can drive it with a scripted
model. What it measures is the thing that matters: a value the model reported
and the evidence check confirmed, compared with the hand-checked reference.
"""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from fundterm.kpi.documents import document_period
from fundterm.kpi.extract import JOB_BATCH_SIZE, JOB_PROMPT_VERSION, extract, job_spans
from fundterm.kpi.text import Document, parse
from fundterm.kpi.verify import verify
from fundterm.llm.base import LlmProvider

COMPANIES = Path(__file__).parent / "companies"
CORE_TICKERS = {"NFLX", "UBER", "NVDA"}
XBRL_SCOPE = (
    "Die Harness prüft die Dokumentbelege. Der XBRL-Abgleich läuft nur in der Produktion "
    "für Umsatz."
)
OUTCOMES = ("treffer", "falsch bestaetigt", "unbestaetigt", "fehlgeschlagen", "fehlend")


@dataclass(frozen=True)
class Reference:
    ticker: str
    company: str
    cik: str
    status: str
    document: str
    accession: str
    source: str
    period: str
    targets: list[dict]
    must_not_confirm: list[dict]
    period_end: str = ""
    form: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.ticker, self.period


@dataclass
class Outcome:
    """One KPI of one company, judged against the reference."""

    ticker: str
    name: str
    value: float | None = None
    expected: float | None = None
    status: str = "fehlend"
    reason: str = ""
    # Values the reference marks as wrong (prior-year column, forecast). They
    # have no `expected`, yet confirming one is still a false confirmation.
    forbidden: bool = False
    period: str = ""
    reference_absent: bool = False
    row: str | None = None
    column: str | None = None
    quote: str | None = None

    @property
    def correct(self) -> bool:
        """Is the confirmed value the reference value, allowing its rounding?

        A filing prints both "€11.7 billion" in its headline and "11,662" in its
        table. A model that quotes the headline reports a rounded but true
        figure, so a relative 0.5 % window counts as correct; anything wider is
        a different number. A forbidden value is never correct.
        """
        if self.forbidden or self.expected is None or self.value is None:
            return False
        if self.value == self.expected:
            return True
        scale = abs(self.expected)
        return scale > 0 and abs(self.value - self.expected) / scale <= 0.005

    def as_row(self) -> dict:
        return {
            "ticker": self.ticker,
            "period": self.period,
            "name": self.name,
            "expected": self.expected,
            "value": self.value,
            "status": self.status,
            "outcome": "nicht_berichtet" if self.status == "nicht_berichtet" else judge(self),
            "reason": self.reason,
            "row": self.row,
            "column": self.column,
            "quote": self.quote,
        }


def judge(outcome: Outcome) -> str:
    """Classify the verification or extraction result.

    A false confirmation is the only outcome that blocks a release: the user is
    told a wrong number is backed by the filing. It covers two cases: the model
    confirmed a value that differs from the reference, and the model confirmed a
    value the reference explicitly marks as wrong (the prior-year column, for
    instance). A missed value stays visible as unconfirmed.
    """
    if outcome.status == "bestaetigt":
        return "treffer" if outcome.correct else "falsch bestaetigt"
    if outcome.status in {"unbestaetigt", "fehlgeschlagen"}:
        return outcome.status
    return "fehlend"


@dataclass
class Report:
    model: str
    prompt_version: str = JOB_PROMPT_VERSION
    reference_status: str = "ungeprueft"
    outcomes: list[Outcome] = field(default_factory=list)
    effort: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    elapsed_seconds: float | None = None
    references_evaluated: int = 0
    batch_size: int = JOB_BATCH_SIZE

    @property
    def counts(self) -> dict[str, int]:
        counts = dict.fromkeys(OUTCOMES, 0)
        for outcome in self.outcomes:
            if outcome.status != "nicht_berichtet":
                counts[judge(outcome)] += 1
        return counts

    @property
    def total(self) -> int:
        return sum(
            not row.reference_absent and row.status != "nicht_berichtet" for row in self.outcomes
        )

    @property
    def accuracy(self) -> float:
        return self.counts["treffer"] / self.total if self.total else 0.0

    @property
    def passes_release_gate(self) -> bool:
        """Release requires reviewed references and no false confirmations."""
        return self.reference_status == "geprüft" and self.counts["falsch bestaetigt"] == 0

    def per_company(self) -> dict[str, dict[str, int]]:
        return self.group_counts(lambda row: row.ticker)

    def per_period(self) -> dict[str, dict[str, int]]:
        return self.group_counts(lambda row: f"{row.ticker} {row.period}".strip())

    def group_counts(self, key) -> dict[str, dict[str, int]]:
        grouped: dict[str, dict[str, int]] = {}
        for row in self.outcomes:
            bucket = grouped.setdefault(key(row), dict.fromkeys(OUTCOMES, 0))
            if row.status != "nicht_berichtet":
                bucket[judge(row)] += 1
        return grouped

    def cohort(self, *, core: bool) -> tuple[dict[str, int], int]:
        rows = [
            row
            for row in self.outcomes
            if (row.ticker in CORE_TICKERS) == core and row.status != "nicht_berichtet"
        ]
        counts = dict.fromkeys(OUTCOMES, 0)
        for row in rows:
            counts[judge(row)] += 1
        return counts, sum(not row.reference_absent for row in rows)

    def core_accuracy(self) -> float:
        counts, total = self.cohort(core=True)
        return counts["treffer"] / total if total else 0.0

    def render(self) -> str:
        counts = self.counts
        effort = f" · Effort {self.effort}" if self.effort else ""
        lines = [
            f"Modell: {self.model}{effort} · Prompt {self.prompt_version}"
            f" · Bündelgröße {self.batch_size}"
        ]
        if self.elapsed_seconds is not None:
            lines.append(f"Laufzeit: {self.elapsed_seconds:.2f} s")
        if self.effort:
            tokens = ", ".join(f"{key}={value}" for key, value in self.usage.items())
            lines.append(f"Tokens: {tokens or 'keine Nutzungsdaten'}")
        lines.extend(
            [
                f"Sollwerte: {self.reference_status}"
                + (
                    "  (noch keine Referenz, bis geprüft)"
                    if self.reference_status != "geprüft"
                    else ""
                ),
                "",
                f"{'Firma / Quartal':20} {'Treffer':>8} {'falsch bestätigt':>17} "
                f"{'unbestätigt':>12} {'fehlgeschlagen':>15} {'fehlend':>8}",
            ]
        )
        for ticker, bucket in [
            *sorted(self.per_company().items()),
            *sorted(self.per_period().items()),
        ]:
            lines.append(
                f"{ticker:20} {bucket['treffer']:>8} {bucket['falsch bestaetigt']:>17} "
                f"{bucket['unbestaetigt']:>12} {bucket['fehlgeschlagen']:>15} "
                f"{bucket['fehlend']:>8}"
            )
        lines.append(
            f"{'gesamt':20} {counts['treffer']:>8} {counts['falsch bestaetigt']:>17} "
            f"{counts['unbestaetigt']:>12} {counts['fehlgeschlagen']:>15} {counts['fehlend']:>8}"
        )
        lines.append("")
        for name, core in (("NFLX/UBER/NVDA", True), ("Weitere Firmen", False)):
            cohort, total = self.cohort(core=core)
            counts_text = " / ".join(f"{key} {count}" for key, count in cohort.items())
            accuracy = cohort["treffer"] / total if total else 0.0
            threshold = " · Schwelle 95 %" if core else ""
            lines.append(
                f"{name}: {accuracy:.1%} bei {total} Sollwerten{threshold} · {counts_text}"
            )
        lines.append(XBRL_SCOPE)
        lines.append(f"Genauigkeit: {self.accuracy:.1%} von {self.total} Werten")
        lines.append(
            "Release-Bedingung (0 falsch bestätigte Werte): "
            + ("erfüllt" if self.passes_release_gate else "nicht erfüllt")
            + (" (Sollwerte noch ungeprüft)" if self.reference_status != "geprüft" else "")
        )
        missed = [
            row
            for row in self.outcomes
            if judge(row) in {"unbestaetigt", "fehlgeschlagen", "falsch bestaetigt"}
        ]
        if missed:
            lines.append("")
            lines.append("Unbestätigt, fehlgeschlagen oder falsch bestätigt:")
            for outcome in missed:
                lines.append(
                    f"  {outcome.ticker} {outcome.period} · {outcome.name}: "
                    f"{outcome.reason or 'kein Grund angegeben'}"
                )
        lines.extend(("", "Modellbelege je Zelle"))
        for outcome in self.outcomes:
            lines.append(
                f"  {outcome.ticker} {outcome.period} · {outcome.name} · {outcome.status} · "
                f"row={outcome.row!r}, column={outcome.column!r}, quote={outcome.quote!r}"
            )
        return "\n".join(lines)


def load_references(directory: Path = COMPANIES) -> list[Reference]:
    references = []
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        for period in data.get("periods", [data]):
            reference = Reference(
                ticker=data["ticker"],
                company=data["company"],
                cik=data["cik"],
                status=period.get("status", data.get("status", "ungeprueft")),
                document=period["document"],
                accession=period["accession"],
                source=period["source"],
                period=period["period"],
                targets=period.get("targets", []),
                must_not_confirm=period.get("must_not_confirm", []),
                period_end=period.get("period_end", ""),
                form=period.get("form", data.get("form", "")),
            )
            if any(reference.key == item.key for item in references):
                raise ValueError(f"Doppelter Sollwertsatz für {reference.key}")
            references.append(reference)
    return references


async def evaluate(
    references: list[Reference],
    provider: LlmProvider,
    documents: dict[tuple[str, str], str],
    model_name: str | None = None,
    *,
    batch_size: int = JOB_BATCH_SIZE,
) -> Report:
    """Run extraction and verification for every company and score it.

    `documents` maps a (ticker, period) pair to its reference HTML.
    """
    if batch_size < 1:
        raise ValueError("Die Bündelgröße muss mindestens 1 sein.")
    report = Report(
        model=model_name or getattr(provider, "name", "unbekannt"),
        batch_size=batch_size,
        reference_status=_combined_status(references),
    )
    for reference in references:
        report.references_evaluated += 1
        document = parse(documents[reference.key])
        for wrong in reference.must_not_confirm:
            if "row" not in wrong:
                continue
            evidence = verify(
                document,
                kpi_name=wrong["name"],
                row_label=wrong["row"],
                quote=wrong.get("evidence", ""),
                unit=wrong.get("unit"),
                # verify() takes the printed figure: 0.261 as a fraction is 26.1 %.
                value=(
                    round(wrong["value"] * 100, 6) if wrong.get("unit") == "%" else wrong["value"]
                ),
                period=reference.period,
                period_end=reference.period_end,
                column=wrong.get("column", ""),
            )
            if evidence.status == "bestaetigt":
                report.outcomes.append(
                    Outcome(
                        reference.ticker,
                        wrong["name"],
                        period=reference.period,
                        status=evidence.status,
                        value=wrong["value"],
                        forbidden=True,
                        reason=wrong["why"],
                    )
                )
        expected = {target["name"]: target for target in reference.targets}
        label, _, _ = document_period(document)
        answers = await extract(
            provider,
            document,
            list(expected),
            label or reference.period,
            spans=job_spans(document, reference.form),
            batch_size=batch_size,
            scan_all=True,
        )
        by_name = {answer.name: answer for answer in answers}
        for name, target in expected.items():
            outcome = Outcome(reference.ticker, name, period=reference.period)
            report.outcomes.append(outcome)
            absent = target.get("status") == "nicht_berichtet"
            outcome.reference_absent = absent
            if not absent:
                # Percentages are stored as fractions, like the normalized
                # model value: 57.5 % is 0.575.
                outcome.expected = float(target["value"])
            answer = by_name.get(name)
            if answer is not None:
                outcome.row = answer.row
                outcome.column = answer.column
                outcome.quote = answer.quote
            if answer is None or answer.error or not answer.found:
                if absent:
                    outcome.status = "nicht_berichtet"
                    outcome.reason = target.get("reason", "")
                elif answer is not None and answer.error:
                    outcome.status = "fehlgeschlagen"
                    outcome.reason = answer.error
                continue
            evidence = verify(
                document,
                kpi_name=name,
                row_label=answer.row or (answer.name if not answer.quote else ""),
                quote=answer.quote,
                unit=answer.unit,
                period_end=reference.period_end,
                value=answer.value or 0.0,
                period=reference.period,
                column=answer.column,
                resolve_rounded_table=True,
            )
            outcome.value = answer.base_value if evidence.status == "bestaetigt" else answer.value
            if evidence.table_value is not None:
                outcome.value = evidence.table_value
                outcome.quote = document.text[evidence.quote_start : evidence.quote_end]
            outcome.status = evidence.status
            outcome.reason = evidence.reason
            for wrong in reference.must_not_confirm:
                if wrong["name"] == name and wrong["value"] in (
                    answer.value,
                    answer.base_value,
                    outcome.value,
                ):
                    outcome.forbidden = True
                    outcome.reason = f"{outcome.reason} · {wrong['why']}".strip(" ·")
                    break
            if absent:
                outcome.forbidden = True
                if evidence.status != "bestaetigt":
                    outcome.status = "nicht_berichtet"
    return report


def _combined_status(references: list[Reference]) -> str:
    """Only a set a person checked counts as a reference."""
    checked = all(item.status == "geprüft" for item in references)
    return "geprüft" if references and checked else "ungeprueft"


def document_from_reference(reference: Reference, html: str) -> Document:
    """Parse the reference document. The reference names the file it was built from."""
    return parse(html)
