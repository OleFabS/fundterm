import asyncio
from collections import defaultdict
from datetime import date
from pathlib import Path

from fundterm.db.repo import Repository
from fundterm.kpi.extract import CHUNK_CHARACTERS
from fundterm.kpi.text import parse
from fundterm.services import kpi
from fundterm.services.kpi import Job, KpiService

# Filing pairs from SEC submissions. The large payloads are abbreviated to
# representative sections; the full-size comparison is run against EDGAR.
FILINGS = [
    ("2026-09-30", "2026-11-04", "26-000027", "26-000029"),
    ("2026-06-30", "2026-08-05", "26-000021", "26-000023"),
    ("2026-03-31", "2026-05-07", "26-000014", "26-000017"),
    ("2025-12-31", "2026-02-24", "26-000003", "26-000006"),
    ("2025-09-30", "2025-10-29", "25-000048", "25-000051"),
    ("2025-06-30", "2025-08-04", "25-000041", "25-000044"),
    ("2025-03-31", "2025-05-07", "25-000025", "25-000028"),
    ("2024-12-31", "2025-02-20", "25-000004", "25-000007"),
]


def test_meli_checks_eight_exhibits_before_fallback_within_one_old_10q_budget(
    tmp_path, monkeypatch
):
    cik = "1099590"
    job = Job("MELI", cik, [f"KPI {i}" for i in range(38)], [], "fake", quarters=8)
    calls = defaultdict(list)
    estimates = set()
    submitted = []
    financials = []
    docs = {}
    fixtures = Path(__file__).parents[1] / "fixtures" / "u14"
    exhibit = (fixtures / "meli-2026-q3-earnings-exhibit.html").read_text()
    quarterly = (fixtures / "meli-2026-q3-quarterly-item2.html").read_text()

    for end, filed, release, report in FILINGS:
        day = date.fromisoformat(end)
        quarter = day.month // 3
        accession = f"0001099590-{release}"
        submitted.append(
            {
                "form": "8-K",
                "accessionNumber": accession,
                "items": "2.02,9.01",
                "filingDate": filed,
                "reportDate": filed,
            }
        )
        title = exhibit if release == "26-000027" else f"<p>Q{quarter}'{day.year % 100} Results</p>"
        docs[accession] = parse(title + "<p>" + "x" * (4 * CHUNK_CHARACTERS) + "</p>")
        accession = f"0001099590-{report}"
        form, section = ("10-K", 7) if quarter == 4 else ("10-Q", 2)
        submitted.append(
            {
                "form": form,
                "accessionNumber": accession,
                "filingDate": filed,
                "reportDate": end,
            }
        )
        financials.append(
            {
                "period": "quarter",
                "end": end,
                "fiscal_year": day.year,
                "fiscal_quarter": quarter,
            }
        )
        if report == "26-000029":
            docs[accession] = parse(quarterly)
        else:
            title = f"<h2>Item {section}. Management's Discussion and Analysis</h2>"
            docs[accession] = parse(title + "<p>" + "y" * (7 * CHUNK_CHARACTERS) + "</p>")

    class Sec:
        async def filing_documents(self, cik, accession):
            exhibit_types = {f"0001099590-{release}": "EX-99.1" for _, _, release, _ in FILINGS}
            exhibit_types["0001099590-26-000003"] = "EX-99"
            kind = exhibit_types.get(accession)
            name = "earnings-ex991.htm" if kind else "filing.htm"
            return [{"name": name, "type": kind or "", "url": f"https://sec.test/{name}"}]

    class Model:
        async def complete(self, *, instructions, text, schema):
            estimates.add(job.total)
            calls[job.period].append(job.filing.accession)
            return schema(values=[]) if "values" in schema.model_fields else schema(found=False)

    async def fetch_document(sec, source):
        return docs[source.accession]

    monkeypatch.setattr(kpi, "fetch_document", fetch_document)
    repo = Repository(tmp_path / "meli.duckdb")
    try:
        repo.put(
            "company",
            cik,
            {
                "filings": submitted,
                "financials": {"values": financials},
                "fiscal_year_end": "1231",
            },
            "SEC",
        )
        asyncio.run(KpiService(repo, Sec()).run(job, Model()))
    finally:
        repo.close()

    assert job.errors == []
    assert list(calls) == [
        "2026-Q3",
        "2026-Q2",
        "2026-Q1",
        "2025-Q4",
        "2025-Q3",
        "2025-Q2",
        "2025-Q1",
        "2024-Q4",
    ]
    for accessions, (_, _, release, report) in zip(calls.values(), FILINGS, strict=True):
        assert list(dict.fromkeys(accessions)) == [f"0001099590-{release}", f"0001099590-{report}"]
    # The original MELI Q3 2026 10-Q had 29 full-document sections.
    assert job.done == job.total <= 38 * 29
    assert estimates == {job.total}
