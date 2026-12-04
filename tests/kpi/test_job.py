import asyncio

from fundterm.db.repo import Repository
from fundterm.kpi.extract import CHUNK_CHARACTERS, chunk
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
