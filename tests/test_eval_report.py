import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "eval"))

from documents import FIXTURE_NAMES, FIXTURES  # noqa: E402
from harness import Outcome, Report, evaluate, judge, load_references  # noqa: E402

from fundterm.kpi.extract import BatchExtraction  # noqa: E402

DOCUMENTS = {
    "NFLX": FIXTURES / "nflx_ex991.htm",
    "UBER": FIXTURES / "uber_ex991.htm",
    "NVDA": FIXTURES / "nvda_ex991.htm",
    "ASML": FIXTURES / "asml_pr.htm",
    "NBIS": FIXTURES / "nbis_ex991.htm",
}


class SilentModel:
    name = "schweigt"

    async def complete(self, *, instructions, text, schema, context=""):
        return schema(values=[]) if schema is BatchExtraction else schema(found=False)


class PriorColumnModel:
    """Reports the prior-year figure from the row that holds the real value.

    The quote is real and the number is real; only the period is wrong. This is
    the failure the evidence check exists to stop.
    """

    name = "falsche-spalte"

    def __init__(self, document, kpi: str, value: float) -> None:
        self.document = document
        self.kpi = kpi
        self.value = value

    async def complete(self, *, instructions, text, schema, context=""):
        name = instructions.splitlines()[-1].removeprefix("- ").strip()
        row = next((row for row in self.document.rows if row.text.startswith(self.kpi)), None)
        if row is None or name != self.kpi:
            return schema(found=False)
        return schema(found=True, value=self.value, unit="USD", row=self.kpi)


def html(ticker: str) -> str:
    return DOCUMENTS[ticker].read_text(encoding="utf-8")


def test_reference_sets_record_review_status():
    references = load_references()
    assert {item.ticker for item in references} >= {"NFLX", "UBER", "NVDA", "ASML", "NBIS"}
    assert all(item.status in {"geprüft", "ungeprueft"} for item in references)
    assert all(item.source.startswith("https://www.sec.gov/") for item in references)


def test_every_reference_document_is_backed_by_a_real_fixture():
    references = {(item.accession, item.document) for item in load_references()}
    assert FIXTURE_NAMES.keys() <= references
    assert all((FIXTURES / filename).is_file() for filename in FIXTURE_NAMES.values())
    periods = {}
    for reference in load_references():
        periods.setdefault(reference.ticker, set()).add(reference.period)
    assert len(periods) == 12
    assert periods.pop("COST") == {"2025-Q4", "2026-Q3"}
    assert periods.pop("MELI") == {"2026-Q2", "2026-Q3"}
    assert all(
        len(quarters) == (8 if ticker in {"NFLX", "UBER", "NVDA"} else 4)
        for ticker, quarters in periods.items()
    )


def test_a_confirmed_value_that_differs_from_the_reference_is_a_false_confirmation():
    outcome = Outcome("NFLX", "Revenue", value=1, expected=2, status="bestaetigt")
    assert judge(outcome) == "falsch bestaetigt"


def test_a_confirmed_forbidden_value_is_a_false_confirmation():
    outcome = Outcome(
        "NFLX", "Revenue", value=1, expected=None, status="bestaetigt", forbidden=True
    )
    assert judge(outcome) == "falsch bestaetigt"


def test_a_rounded_headline_figure_is_a_hit():
    """ASML prints 11,662 in the table and 11.7 billion in its headline."""
    outcome = Outcome(
        "ASML",
        "Total net sales",
        value=11_700_000_000,
        expected=11_662_000_000,
        status="bestaetigt",
    )
    assert judge(outcome) == "treffer"


def test_a_value_outside_the_rounding_window_is_a_false_confirmation():
    outcome = Outcome(
        "ASML",
        "Total net sales",
        value=12_000_000_000,
        expected=11_662_000_000,
        status="bestaetigt",
    )
    assert judge(outcome) == "falsch bestaetigt"


def test_unconfirmed_is_separate_from_false_confirmation():
    assert judge(Outcome("NFLX", "Revenue", value=1, expected=2, status="unbestaetigt")) == (
        "unbestaetigt"
    )
    assert judge(Outcome("NFLX", "Revenue", status="nicht_berichtet")) == "fehlend"
    assert judge(Outcome("NFLX", "Revenue")) == "fehlend"


def test_report_counts_per_company_and_gates_on_false_confirmation():
    report = Report(model="m")
    report.outcomes = [
        Outcome("NFLX", "Revenue", value=1, expected=1, status="bestaetigt"),
        Outcome("NFLX", "Net Income", value=2, expected=3, status="bestaetigt"),
        Outcome("UBER", "Trips", value=4, expected=4, status="bestaetigt"),
        Outcome("UBER", "Gross Bookings", value=None, expected=5, status="unbestaetigt"),
    ]
    assert report.counts == {
        "treffer": 2,
        "falsch bestaetigt": 1,
        "unbestaetigt": 1,
        "fehlgeschlagen": 0,
        "fehlend": 0,
    }
    assert report.per_company()["NFLX"]["falsch bestaetigt"] == 1
    assert report.per_company()["UBER"]["unbestaetigt"] == 1
    assert not report.passes_release_gate
    rendered = report.render()
    assert "Treffer" in rendered
    assert "falsch bestätigt" in rendered
    assert "Release-Bedingung" in rendered


def test_run_measures_only_the_selected_company():
    reference = [item for item in load_references() if item.ticker == "NBIS"][0]
    report = asyncio.run(evaluate([reference], SilentModel(), {reference.key: html("NBIS")}))
    assert {outcome.ticker for outcome in report.outcomes} == {"NBIS"}
    assert report.counts["fehlend"] == len(reference.targets)
    assert report.prompt_version == "kpi-extract-10"
    assert report.batch_size == 8


def test_failed_calls_are_reported_with_reason():
    from fundterm.llm.base import LlmError

    class FailingModel:
        async def complete(self, **kwargs):
            raise LlmError("Testfehler")

    reference = next(item for item in load_references() if item.ticker == "NBIS")
    report = asyncio.run(evaluate([reference], FailingModel(), {reference.key: html("NBIS")}))
    assert report.counts["fehlgeschlagen"] == len(reference.targets)
    assert report.counts["fehlend"] == report.counts["unbestaetigt"] == 0
    assert report.per_company()["NBIS"]["fehlgeschlagen"] == len(reference.targets)
    assert "Testfehler" in report.render()
    assert "Testfehler" in report.outcomes[0].reason


def test_a_wrong_column_is_never_confirmed():
    from fundterm.kpi.text import parse

    reference = [item for item in load_references() if item.ticker == "NFLX"][0]
    document = parse(html("NFLX"))
    report = asyncio.run(
        evaluate(
            [reference],
            PriorColumnModel(document, "Revenue", 11_510_000_000),
            {reference.key: html("NFLX")},
            batch_size=1,
        )
    )
    revenue = next(outcome for outcome in report.outcomes if outcome.name == "Revenue")
    # The row prints six numbers, and the model named no column, so the check
    # refuses it. That is the intended outcome for an ambiguous row.
    assert revenue.status == "unbestaetigt"
    assert {key: revenue.as_row()[key] for key in ("row", "column", "quote")} == {
        "row": "Revenue",
        "column": "",
        "quote": "",
    }
    assert "row='Revenue', column='', quote=''" in report.render()
    assert report.counts["falsch bestaetigt"] == 0
    assert not report.passes_release_gate
    assert "Sollwerte noch ungeprüft" in report.render()
    report.reference_status = "geprüft"
    assert report.passes_release_gate


def test_prior_year_value_without_any_column_is_unconfirmed():
    reference = [item for item in load_references() if item.ticker == "NVDA"][0]
    assert any(item["name"] == "Revenue" for item in reference.must_not_confirm)


def test_two_prompt_versions_render_separately(tmp_path):
    run = Path(__file__).parents[1] / "eval" / "report.py"
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    payload = {
        "model": "m",
        "reference_status": "ungeprueft",
        "counts": {"treffer": 2, "falsch bestaetigt": 0, "unbestaetigt": 1, "fehlend": 0},
        "accuracy": 0.66,
        "passes_release_gate": True,
        "rows": [],
    }
    first.write_text(json.dumps({**payload, "prompt_version": "kpi-extract-1"}))
    second.write_text(json.dumps({**payload, "prompt_version": "kpi-extract-2", "accuracy": 0.75}))
    result = subprocess.run(
        [sys.executable, str(run), "--compare", str(first), str(second)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "kpi-extract-1 -> kpi-extract-2" in result.stdout


def test_evaluate_groups_multiple_periods_and_excludes_unreported_targets():
    from dataclasses import replace

    original = next(item for item in load_references() if item.ticker == "NFLX")
    other = replace(
        original,
        period="Q2'26",
        targets=[{"name": "Paid Memberships", "status": "nicht_berichtet"}],
        must_not_confirm=[],
    )
    report = asyncio.run(
        evaluate(
            [original, other],
            SilentModel(),
            {original.key: html("NFLX"), other.key: html("NFLX")},
        )
    )
    expected = sum(target.get("status") != "nicht_berichtet" for target in original.targets)
    assert report.total == expected
    assert report.per_company()["NFLX"]["fehlend"] == expected
    assert report.per_period()["NFLX Q2'26"]["fehlend"] == 0
    assert report.outcomes[-1].as_row()["outcome"] == "nicht_berichtet"


def test_document_cache_uses_distinct_accessions(tmp_path):
    from dataclasses import replace

    from documents import documents_for

    original = next(item for item in load_references() if item.ticker == "NFLX")
    other = replace(original, period="Q2'26", accession="0001065280-26-000001")
    path = tmp_path / other.ticker / other.accession / other.document
    path.parent.mkdir(parents=True)
    path.write_text("<html>Earlier quarter</html>")
    documents = asyncio.run(documents_for([original, other], tmp_path))
    assert documents[original.key] == html("NFLX")
    assert documents[other.key] == "<html>Earlier quarter</html>"


def test_evaluate_counts_all_cells_after_a_false_confirmation(monkeypatch, tmp_path):
    from dataclasses import replace
    from types import SimpleNamespace

    import harness
    import run

    from fundterm.kpi.extract import KpiValue

    reference = next(item for item in load_references() if item.ticker == "NFLX")
    first = replace(
        reference,
        status="geprüft",
        targets=[{"name": "Revenue", "value": 10}, {"name": "Operating Margin", "value": 1}],
        must_not_confirm=[{"name": "Revenue", "value": 2, "row": "Revenue", "why": "Vorquartal"}],
    )
    second = replace(first, period="Q2'26", must_not_confirm=[])
    periods = []

    async def extract(provider, document, names, period, **kwargs):
        periods.append(period)
        return [KpiValue(name=name, found=True, value=1, row=name) for name in names]

    async def documents_for(references, *args, **kwargs):
        return {first.key: html("NFLX"), second.key: "<p>Results</p>"}

    loaded = tmp_path / "report.json"
    monkeypatch.setattr(harness, "extract", extract)
    monkeypatch.setattr(
        harness, "verify", lambda *args, **kwargs: SimpleNamespace(status="bestaetigt", reason="")
    )
    monkeypatch.setattr(run, "load_references", lambda: [first, second])
    monkeypatch.setattr(run, "documents_for", documents_for)
    monkeypatch.setattr(run, "provider_from_args", lambda args: SilentModel())
    monkeypatch.setattr(sys, "argv", ["eval/run.py", "--json", str(loaded)])

    with pytest.raises(SystemExit) as result:
        run.main()

    report = json.loads(loaded.read_text())
    assert result.value.code == 1
    assert periods == [first.period, second.period]
    assert report["references_evaluated"] == report["references_requested"] == 2
    assert [row["outcome"] for row in report["rows"]] == [
        "falsch bestaetigt",
        "falsch bestaetigt",
        "treffer",
        "falsch bestaetigt",
        "treffer",
    ]
    assert report["counts"]["falsch bestaetigt"] == 3
    assert report["counts"]["treffer"] == 2
    assert not report["passes_release_gate"]


def test_document_cache_can_select_the_nflx_exhibit_from_submissions(tmp_path):
    from documents import documents_for

    reference = next(item for item in load_references() if item.ticker == "NFLX")
    fixtures = Path(__file__).parent / "fixtures" / "filings"
    directory = tmp_path / "NFLX" / reference.accession
    directory.mkdir(parents=True)
    (directory / f"{reference.accession}-index.html").write_text(
        (fixtures / "nflx_8k_index.html").read_text()
    )
    (directory / reference.document).write_text(html("NFLX"))
    documents = asyncio.run(documents_for([reference], tmp_path, select_from_submissions=True))
    assert documents[reference.key] == html("NFLX")


def test_evaluate_compares_percentage_fraction_with_normalized_value(monkeypatch):
    from dataclasses import replace

    import harness

    from fundterm.kpi.extract import KpiValue

    reference = next(item for item in load_references() if item.ticker == "NFLX")
    target = {"name": "Operating Margin", "value": 0.346, "unit": "%"}
    reference = replace(reference, targets=[target])

    async def extract(*args, **kwargs):
        return [
            KpiValue(
                name=target["name"],
                found=True,
                value=34.6,
                unit="%",
                row=target["name"],
                column="Q3'26",
                period=reference.period,
            )
        ]

    monkeypatch.setattr(harness, "extract", extract)
    report = asyncio.run(evaluate([reference], SilentModel(), {reference.key: html("NFLX")}))
    assert report.counts["treffer"] == 1
    assert report.counts["falsch bestaetigt"] == 0


@pytest.mark.parametrize(("batch_size", "calls_per_section"), [(8, 2), (1, 9)])
@pytest.mark.parametrize("form", ["8-K", "10-Q"])
def test_eval_sends_the_same_requests_as_the_job(
    tmp_path, monkeypatch, batch_size, calls_per_section, form
):
    from dataclasses import replace

    from fundterm.db.repo import Repository
    from fundterm.kpi.extract import CHUNK_CHARACTERS, JOB_PROMPT_VERSION
    from fundterm.kpi.text import parse
    from fundterm.services import kpi

    class RecordingModel:
        name = "fake"

        def __init__(self):
            self.calls = []

        async def complete(self, *, instructions, text, schema):
            self.calls.append((instructions, text, schema))
            names = instructions.split("Angefragte Kennzahlen:\n")[1].splitlines()
            if schema is BatchExtraction:
                return schema(
                    values=[
                        {"name": name.removeprefix("- "), "found": True, "value": "1"}
                        for name in names
                    ]
                )
            return schema(found=True, value="1")

    raw = (
        "<p>Q3'26 Results</p><p>Outside MD&amp;A</p>"
        "<p>Item 2. Management's Discussion and Analysis</p>"
        "<p>Operating performance " + "x " * (CHUNK_CHARACTERS // 2) + "</p>"
        "<p>Item 3. Market Risk</p>"
    )
    document = parse(raw)
    reference = replace(
        next(item for item in load_references() if item.ticker == "NFLX"),
        period="2026-Q3",
        targets=[{"name": f"Metric {index}", "value": index} for index in range(9)],
        must_not_confirm=[],
        form=form,
    )

    class Sec:
        async def filing_documents(self, cik, accession):
            doc_type = "EX-99.1" if form == "8-K" else form
            return [{"name": "report.htm", "type": doc_type, "url": "https://sec.test/report.htm"}]

    async def fetch_document(sec, source):
        return document

    monkeypatch.setattr(kpi, "fetch_document", fetch_document)
    monkeypatch.setattr(kpi, "JOB_BATCH_SIZE", batch_size)
    job = kpi.Job(
        reference.ticker,
        reference.cik,
        [target["name"] for target in reference.targets],
        [reference.period],
        "fake",
    )
    job_model = RecordingModel()
    repo = Repository(tmp_path / "eval.duckdb")
    try:
        repo.put(
            "company",
            reference.cik,
            {
                "filings": [
                    {
                        "form": form,
                        "items": "2.02",
                        "accessionNumber": reference.accession,
                        "reportDate": "2026-09-30",
                    }
                ]
            },
            "SEC",
        )
        asyncio.run(kpi.KpiService(repo, Sec()).run(job, job_model))
    finally:
        repo.close()

    eval_model = RecordingModel()
    kwargs = {} if batch_size == 8 else {"batch_size": batch_size}
    report = asyncio.run(evaluate([reference], eval_model, {reference.key: raw}, **kwargs))
    assert eval_model.calls == job_model.calls
    assert len(eval_model.calls) == 2 * calls_per_section
    assert any("Outside MD&A" in call[1] for call in eval_model.calls) == (form == "8-K")
    assert any("Operating performance" in call[1] for call in eval_model.calls)
    assert any("Item 3. Market Risk" in call[1] for call in eval_model.calls) == (form == "8-K")
    assert [call[2] is BatchExtraction for call in eval_model.calls] == (
        [True, True, False, False] if batch_size == 8 else [False] * 18
    )
    assert report.prompt_version == JOB_PROMPT_VERSION
    assert report.batch_size == batch_size
    assert f"Bündelgröße {batch_size}" in report.render()
    assert report.counts["unbestaetigt"] == 9
