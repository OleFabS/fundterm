import asyncio
from pathlib import Path

import pytest

from fundterm.db.repo import Repository
from fundterm.kpi.extract import CHUNK_CHARACTERS, chunk
from fundterm.kpi.sections import operating_sections
from fundterm.kpi.text import parse
from fundterm.services import kpi
from fundterm.services.kpi import Job, KpiService


def test_progress_tracks_all_ten_calls_and_exposes_the_current_filing(tmp_path, monkeypatch):
    cik = "1"
    accession = "0000000001-26-000001"
    document = parse("<p>Q3'26 Results</p><p>" + "x" * (9 * CHUNK_CHARACTERS - 10) + "</p>")
    assert len(chunk(document)) == 10
    job = Job("TEST", cik, ["Metric"], ["2026-Q3"], "fake")
    snapshots = []

    class Sec:
        async def filing_documents(self, cik, accession):
            return [{"name": "ex99.htm", "type": "EX-99.1", "url": "https://sec.test/ex99.htm"}]

    class Model:
        async def complete(self, *, instructions, text, schema):
            snapshots.append(job.status())
            return schema(found=False)

    async def fetch_document(sec, source):
        return document

    monkeypatch.setattr(kpi, "fetch_document", fetch_document)
    repo = Repository(tmp_path / "progress.duckdb")
    try:
        repo.put(
            "company",
            cik,
            {"filings": [{"form": "8-K", "items": "2.02", "accessionNumber": accession}]},
            "SEC",
        )
        asyncio.run(KpiService(repo, Sec()).run(job, Model()))
    finally:
        repo.close()

    assert [status["done"] for status in snapshots] == list(range(10))
    assert {status["total"] for status in snapshots} == {10}
    assert all(status["filing"] == {"form": "8-K", "accession": accession} for status in snapshots)
    assert {status["period"] for status in snapshots} == {"2026-Q3"}
    assert job.done == job.total == 10


@pytest.mark.parametrize("found_in_exhibit", [False, True])
def test_meli_10q_fallback_sends_only_item_2_and_uses_full_source(
    tmp_path, monkeypatch, found_in_exhibit
):
    cik = "1099590"
    exhibit_accession = "0001099590-26-000027"
    quarterly_accession = "0001099590-26-000029"
    fixtures = Path(__file__).parents[1] / "fixtures" / "u14"
    exhibit = parse((fixtures / "meli-2026-q3-earnings-exhibit.html").read_text())
    quarterly = parse((fixtures / "meli-2026-q3-quarterly-item2.html").read_text())
    job = Job("MELI", cik, ["Fintech revenue growth"], ["2026-Q3"], "fake")
    calls = []

    class Sec:
        async def filing_documents(self, cik, accession):
            if accession == exhibit_accession:
                return [{"name": "ex99.htm", "type": "EX-99.1", "url": "https://sec.test/ex99.htm"}]
            return [{"name": "10q.htm", "type": "10-Q", "url": "https://sec.test/10q.htm"}]

    class Model:
        async def complete(self, *, instructions, text, schema):
            calls.append((job.filing, text, job.total))
            if found_in_exhibit and job.filing.accession == exhibit_accession:
                return schema(found=True, value=38, unit="%", quote="up 38% YoY")
            if "Our Fintech revenues grew 47.4%" in text:
                return schema(
                    found=True, value=47.4, unit="%", quote="Our Fintech revenues grew 47.4%"
                )
            return schema(found=False)

    async def fetch_document(sec, source):
        return exhibit if source.accession == exhibit_accession else quarterly

    monkeypatch.setattr(kpi, "fetch_document", fetch_document)
    repo = Repository(tmp_path / "section.duckdb")
    try:
        repo.put(
            "company",
            cik,
            {
                "financials": {
                    "values": [
                        {
                            "period": "quarter",
                            "end": "2026-09-30",
                            "fiscal_year": 2026,
                            "fiscal_quarter": 3,
                        }
                    ],
                },
                "filings": [
                    {
                        "form": "10-Q",
                        "accessionNumber": quarterly_accession,
                        "filingDate": "2026-11-05",
                        "reportDate": "2026-09-30",
                    },
                    {
                        "form": "8-K",
                        "accessionNumber": exhibit_accession,
                        "filingDate": "2026-11-04",
                        "reportDate": "2026-11-04",
                        "items": "2.02",
                    },
                ],
            },
            "SEC",
        )
        asyncio.run(KpiService(repo, Sec()).run(job, Model()))
        assert calls[0][0].accession == exhibit_accession
        assert calls[0][1] == exhibit.text
        fallback = [text for filing, text, _ in calls if filing.accession == quarterly_accession]
        fallback_sections = chunk(quarterly, ranges=operating_sections(quarterly, "10-Q"))
        assert {estimate for _, _, estimate in calls} == {1 + len(fallback_sections)}
        assert job.done == job.total == len(calls)
        if found_in_exhibit:
            assert fallback == []
            return
        assert 0 < 2 * len(fallback) <= len(chunk(quarterly))
        sent = "\n".join(fallback)
        assert "ITEM 2. MANAGEMENT'S DISCUSSION" in sent
        assert "Fintech monthly active users" in sent
        assert "ITEM 1A. RISK FACTORS" not in sent
        assert "CONSOLIDATED FINANCIAL STATEMENTS" not in sent
        assert "NOTE 1. NATURE OF BUSINESS" not in sent
        assert "ITEM 3." not in sent
        assert (
            repo.get("kpi_document", f"{cik}:{quarterly_accession}").value["text"] == quarterly.text
        )
        value = repo.kpi_values(cik)[0]
        assert value["status"] == "bestaetigt"
        assert quarterly.text[value["start_offset"] : value["end_offset"]] == value["quote"]
    finally:
        repo.close()


def test_job_saves_exact_table_amount_and_its_source(tmp_path, monkeypatch):
    cik, period = "1", "2026-Q3"
    accession = "0000000001-26-000001"
    name = "Gross merchandise volume"
    quote = "Gross merchandise volume was $23 billion."
    document = parse(
        "<p>Third quarter ended September 30, 2026</p>"
        f"<p>{quote}</p>"
        "<table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
        f"<tr><td>{name}</td><td>22,818</td></tr></table>"
    )

    class Sec:
        async def filing_documents(self, cik, accession):
            return [{"name": "ex99.htm", "type": "EX-99.1", "url": "https://sec.test/ex99.htm"}]

    class Model:
        async def complete(self, *, instructions, text, schema):
            return schema(found=True, value=23_000_000_000, unit="USD", quote=quote)

    async def fetch_document(sec, source):
        return document

    monkeypatch.setattr(kpi, "fetch_document", fetch_document)
    repo = Repository(tmp_path / "rounded.duckdb")
    try:
        repo.put(
            "company",
            cik,
            {"filings": [{"form": "8-K", "items": "2.02", "accessionNumber": accession}]},
            "SEC",
        )
        asyncio.run(
            KpiService(repo, Sec()).run(Job("TEST", cik, [name], [period], "fake"), Model())
        )
        [stored] = repo.kpi_values(cik)
        assert stored["status"] == "bestaetigt"
        assert stored["value"] == 22_818_000_000
        assert stored["quote"] == f"{name} | 22,818"
        assert document.text[stored["start_offset"] : stored["end_offset"]] == stored["quote"]
    finally:
        repo.close()
