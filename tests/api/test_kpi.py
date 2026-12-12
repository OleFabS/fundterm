import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Identity, LlmSettings
from fundterm.kpi.documents import Filing, Source
from fundterm.kpi.text import parse
from fundterm.services.kpi import Job, KpiService

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"
NFLX = "1065280"
UBER = "1543151"
NVDA = "1045810"
UNAVAILABLE = "No language model configured."


class NoCalls:
    """A provider that fails the test if it is asked anything."""

    name = "verboten"

    async def complete(self, **kwargs):
        raise AssertionError("GET must never call the model")


class Recording:
    name = "Skript"

    def __init__(self, document) -> None:
        self.document = document
        self.calls: list[str] = []

    async def complete(self, *, instructions, text, schema, context=""):
        names = [
            line.removeprefix("- ")
            for line in instructions.split("Angefragte Kennzahlen:\n")[1].splitlines()
        ]
        self.calls.extend(names)
        answers = []
        if "Revenue" in names:
            row = next(row for row in self.document.rows if row.text.startswith("Revenue |"))
            answers.append(
                dict(
                    name="Revenue",
                    found=True,
                    value=12_874_000_000,
                    unit="USD",
                    column="Q3'26",
                    quote=row.text,
                )
            )
        if "Paid Memberships" in names:
            answers.append(
                dict(
                    name="Paid Memberships",
                    found=True,
                    value=325_000_000,
                    unit="Anzahl",
                    quote="Paid memberships 325.0 million",
                )
            )
        return schema(values=answers)


@pytest.fixture
def client(tmp_path):
    pytest.importorskip("duckdb")
    app = create_app(tmp_path)
    app.state.config.save(Identity(name="Alice", email="alice@example.org"))
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client


def _request(client):
    from starlette.requests import Request

    scope = {"type": "http", "app": client.app, "headers": [], "query_string": b"", "method": "GET"}
    return Request(scope)


def filing_rows() -> list[dict]:
    return [
        {
            "accessionNumber": "0001065280-26-000290",
            "form": "8-K",
            "filingDate": "2026-10-20",
            "primaryDocument": "nflx-20261020.htm",
            "items": "2.02,9.01",
            "url": "https://www.sec.gov/x",
        }
    ]


def stub_company(monkeypatch) -> list[str]:
    """Replace the network-backed company lookup with a loaded fixture company."""
    from fundterm.api import company as company_api

    calls: list[str] = []

    async def company(self, ticker: str) -> dict:
        calls.append(ticker)
        return {
            "ticker": ticker.upper(),
            "cik": NFLX,
            "name": "Netflix",
            "filings": filing_rows(),
            "financials": {"values": []},
            "foreign_issuer": False,
        }

    monkeypatch.setattr(company_api.CompanyService, "company", company)
    return calls


def test_get_kpi_view_never_calls_the_model(client, monkeypatch):
    """GET is read-only: extraction only ever starts from a POST."""
    calls = stub_company(monkeypatch)
    response = client.get("/api/company/NFLX/kpis")
    assert response.status_code == 200
    body = response.json()
    assert calls == ["NFLX"]
    assert body["job"] is None
    assert body["llm_configured"] is False
    assert body["values"] == []


def test_get_kpi_view_hides_values_verified_under_the_old_period_rules(client, monkeypatch):
    from fundterm.api.kpi import kpi_service
    from fundterm.kpi.extract import JOB_PROMPT_VERSION

    stub_company(monkeypatch)
    repo = kpi_service(_request(client)).repo
    for period, version in [("2026-Q4", "kpi-extract-9"), ("2027-Q3", JOB_PROMPT_VERSION)]:
        repo.save_kpi(
            NFLX,
            "Revenue",
            period,
            100.0,
            "USD",
            "bestaetigt",
            "accession",
            "Revenue | 100",
            0,
            13,
            "Skript",
            version,
        )
    response = client.get("/api/company/NFLX/kpis")
    assert response.status_code == 200
    assert [value["period"] for value in response.json()["values"]] == ["2027-Q3"]


def test_extraction_without_a_model_is_refused(client, monkeypatch):
    stub_company(monkeypatch)
    response = client.post("/api/company/NFLX/kpis/extract", json={"quarters": 8})
    assert response.status_code == 428
    assert UNAVAILABLE in response.json()["detail"]


def test_propose_without_a_model_is_refused(client, monkeypatch):
    stub_company(monkeypatch)
    response = client.post("/api/company/NFLX/kpis/propose", json={})
    assert response.status_code == 428


def test_extraction_requires_a_confirmed_list(client, monkeypatch):
    stub_company(monkeypatch)
    client.app.state.config.save_llm(
        LlmSettings(provider="openai", base_url="http://127.0.0.1:9/v1", model="fake")
    )
    response = client.post("/api/company/NFLX/kpis/extract", json={"quarters": 8})
    assert response.status_code == 409


def test_non_json_write_is_refused(client):
    response = client.post(
        "/api/company/NFLX/kpis/extract",
        content="x=1",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 415


def test_kpi_service_verifies_and_stores(tmp_path):
    pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    document = parse((FIXTURES / "nflx_ex991.htm").read_text(encoding="utf-8"))
    repo = Repository(tmp_path / "k.db")
    repo.put(
        "company",
        NFLX,
        {"cik": NFLX, "name": "Netflix", "filings": filing_rows(), "financials": {"values": []}},
        "SEC",
    )
    sec = SecClient(lambda: Identity(name="A", email="a@example.org"))
    sec.filing_documents = _documents  # type: ignore[method-assign]
    sec.get = _get(document)  # type: ignore[method-assign]
    service_ = KpiService(repo, sec)
    model = Recording(document)
    job = Job(
        ticker="NFLX",
        cik=NFLX,
        kpis=["Revenue", "Paid Memberships"],
        periods=["2026-Q3"],
        provider_name=model.name,
    )
    asyncio.run(service_.run(job, model))
    stored = {row["name"]: row for row in repo.kpi_values(NFLX)}
    assert stored["Revenue"]["status"] == "bestaetigt"
    assert stored["Revenue"]["value"] == 12_874_000_000
    # The quote is not in the filing, so this one must not be confirmed.
    assert stored["Paid Memberships"]["status"] == "unbestaetigt"
    assert job.state == "fertig"
    assert any("Paid Memberships" in error for error in job.errors)
    repo.close()


async def _documents(cik: str, accession: str) -> list[dict]:
    return [{"type": "EX-99.1", "name": "ex991.htm", "url": "https://www.sec.gov/Archives/x.htm"}]


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text


def _get(document):
    async def get(url: str):
        return _Response(document.html)

    return get


def test_failed_document_does_not_abort_the_run(tmp_path):
    pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient, SecError

    repo = Repository(tmp_path / "k.db")
    repo.put("company", NFLX, {"filings": filing_rows()}, "SEC")
    sec = SecClient(lambda: Identity(name="A", email="a@example.org"))

    async def documents(cik: str, accession: str) -> list[dict]:
        raise SecError("SEC antwortet mit HTTP 500.", 502)

    sec.filing_documents = documents  # type: ignore[method-assign]
    service_ = KpiService(repo, sec)
    job = Job(
        ticker="NFLX",
        cik=NFLX,
        kpis=["Revenue"],
        periods=["2026-Q3"],
        provider_name="Skript",
    )
    asyncio.run(service_.run(job, Recording(parse("<p>x</p>"))))
    assert job.state == "fertig"
    assert any("2026-Q3" in error for error in job.errors)
    repo.close()


def test_choose_document_for_a_6k_falls_back_to_the_exhibit():
    from fundterm.kpi.documents import choose_document

    chosen = choose_document(
        Filing("1", "6-K", "2026-11-12", "1513845", primary_document="nbis-20261112x6k.htm"),
        [
            {"type": "6-K", "name": "nbis-20261112x6k.htm", "url": "https://www.sec.gov/a.htm"},
            {"type": "EX-99.1", "name": "nbis-ex99d1.htm", "url": "https://www.sec.gov/b.htm"},
        ],
    )
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("b.htm")


def test_a_late_reporter_stores_under_the_quarter_it_reports(tmp_path):
    """Uber files on 2026-11-04 for the quarter ending 2026-09-30.

    The run names no accession: the service picks the filing itself, and this
    proves the quarter key comes from the period end, not the filing month.
    """
    pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    document = parse((FIXTURES / "uber_ex991.htm").read_text(encoding="utf-8"))
    repo = Repository(tmp_path / "k.db")
    repo.put(
        "company",
        UBER,
        {
            "cik": UBER,
            "name": "Uber",
            "filings": [
                {
                    "accessionNumber": "0001543151-26-000039",
                    "form": "8-K",
                    "filingDate": "2026-11-04",
                    "reportDate": "2026-11-04",
                    "items": "2.02,9.01",
                    "url": "https://www.sec.gov/x",
                }
            ],
            "financials": {"values": []},
        },
        "SEC",
    )
    sec = SecClient(lambda: Identity(name="A", email="a@example.org"))
    sec.filing_documents = _documents  # type: ignore[method-assign]
    sec.get = _get(document)  # type: ignore[method-assign]
    service_ = KpiService(repo, sec)
    job = Job(
        ticker="UBER",
        cik=UBER,
        kpis=["Trips"],
        periods=["2026-Q3"],
        provider_name="Skript",
    )
    asyncio.run(service_.run(job, TripModel(document)))
    stored = repo.kpi_values(UBER)
    assert [(row["name"], row["period"], row["status"]) for row in stored] == [
        ("Trips", "2026-Q3", "bestaetigt")
    ]
    repo.close()


def test_a_model_failure_is_stored_as_failed_not_as_not_reported(tmp_path):
    pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    document = parse((FIXTURES / "nflx_ex991.htm").read_text(encoding="utf-8"))
    repo = Repository(tmp_path / "k.db")
    repo.put("company", NFLX, {"cik": NFLX, "filings": filing_rows()}, "SEC")
    sec = SecClient(lambda: Identity(name="A", email="a@example.org"))
    sec.filing_documents = _documents  # type: ignore[method-assign]
    sec.get = _get(document)  # type: ignore[method-assign]
    service_ = KpiService(repo, sec)
    job = Job(
        ticker="NFLX",
        cik=NFLX,
        kpis=["Revenue"],
        periods=["2026-Q3"],
        provider_name="kaputt",
    )

    class Broken:
        name = "kaputt"

        async def complete(self, **kwargs):
            raise RuntimeError("kein gültiges JSON")

    asyncio.run(service_.run(job, Broken()))
    stored = repo.kpi_values(NFLX)
    assert stored[0]["status"] == "fehlgeschlagen"
    assert stored[0]["value"] is None
    assert any("kein gültiges JSON" in error for error in job.errors)
    repo.close()


class NvdaModel:
    name = "Skript"

    async def complete(self, *, instructions, text, schema, context=""):
        name = instructions.splitlines()[-1].removeprefix("- ").strip()
        if name != "Revenue" or "Revenue | $115.8" not in text:
            return schema(found=False)
        return schema(found=True, value="115800000000", unit="USD", column="Q3 FY27", row="Revenue")


@pytest.mark.parametrize("xbrl_value, status", [(115.8e9, "bestaetigt"), (114e9, "unbestaetigt")])
def test_a_january_fiscal_year_uses_the_matching_xbrl_quarter(tmp_path, xbrl_value, status):
    pytest.importorskip("duckdb")
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    document = parse((FIXTURES / "nvda_ex991.htm").read_text(encoding="utf-8"))
    repo = Repository(tmp_path / "n.db")
    repo.put(
        "company",
        NVDA,
        {
            "cik": NVDA,
            "name": "NVIDIA",
            "filings": [
                {
                    "accessionNumber": "0001045810-26-000088",
                    "form": "8-K",
                    "filingDate": "2026-11-17",
                    "reportDate": "2026-11-17",
                    "items": "2.02,9.01",
                    "url": "https://www.sec.gov/x",
                }
            ],
            "financials": {
                "values": [
                    {
                        "metric": "revenue",
                        "period": "quarter",
                        "fiscal_year": 2027,
                        "fiscal_quarter": 3,
                        "end": "2026-10-25",
                        "value": xbrl_value,
                    },
                    {
                        "metric": "revenue",
                        "period": "quarter",
                        "fiscal_year": 2026,
                        "fiscal_quarter": 4,
                        "end": "2026-01-25",
                        "value": 115.8e9,
                    },
                ]
            },
        },
        "SEC",
    )
    sec = SecClient(lambda: Identity(name="A", email="a@example.org"))
    sec.filing_documents = _documents  # type: ignore[method-assign]
    sec.get = _get(document)  # type: ignore[method-assign]
    service_ = KpiService(repo, sec)
    job = Job(
        ticker="NVDA",
        cik=NVDA,
        kpis=["Revenue"],
        periods=[],
        quarters=1,
        provider_name="Skript",
    )
    asyncio.run(service_.run(job, NvdaModel()))
    stored = repo.kpi_values(NVDA)
    assert [(row["name"], row["period"], row["status"]) for row in stored] == [
        ("Revenue", "2027-Q3", status)
    ]
    repo.close()


class TripModel:
    name = "Skript"

    def __init__(self, document) -> None:
        self.document = document

    async def complete(self, *, instructions, text, schema, context=""):
        name = instructions.splitlines()[-1].removeprefix("- ").strip()
        if name != "Trips" or "Trips |" not in text:
            return schema(found=False)
        return schema(found=True, value="4061000000", unit="Anzahl", column="2026", row="Trips")


def test_service_stores_percentages_as_fractions_for_both_statuses(tmp_path):
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    class PercentModel:
        async def complete(self, *, instructions, text, schema):
            return schema(
                values=[
                    {
                        "name": "Operating margin",
                        "found": True,
                        "value": 57.5,
                        "unit": "%",
                        "quote": "The operating margin was 57.5%.",
                    },
                    {
                        "name": "Guided margin",
                        "found": True,
                        "value": 57.5,
                        "unit": "%",
                        "quote": "We expect a guided margin of 57.5%.",
                    },
                ]
            )

    document = parse(
        "<p>The operating margin was 57.5%.</p><p>We expect a guided margin of 57.5%.</p>"
    )
    source = Source("accession", "8-K", "2026-10-20", "https://www.sec.gov/x", "EX-99.1")
    job = Job(
        ticker="NFLX",
        cik=NFLX,
        kpis=["Operating margin", "Guided margin"],
        periods=["2026-Q3"],
        provider_name="Skript",
    )
    repo = Repository(tmp_path / "k.db")
    try:
        service = KpiService(repo, SecClient(lambda: None))
        asyncio.run(
            service._extract_period(job, PercentModel(), source, document, "2026-Q3", "", "", "")
        )
        values = {row["name"]: (row["status"], row["value"]) for row in repo.kpi_values(NFLX)}
        assert values == {
            "Operating margin": ("bestaetigt", 0.575),
            "Guided margin": ("unbestaetigt", 0.575),
        }
    finally:
        repo.close()


@pytest.mark.parametrize("conflict", [False, True])
def test_cost_q4_prefers_earnings_exhibit_over_later_annual_filing(tmp_path, conflict):
    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient

    document = parse((FIXTURES / "cost_q4_ex991.htm").read_text(encoding="utf-8"))
    repo = Repository(tmp_path / "k.db")
    repo.put(
        "company",
        "909832",
        {
            "fiscal_year_end": "0830",
            "financials": {
                "values": [
                    {
                        "period": "quarter",
                        "fiscal_year": 2026 if conflict else 2025,
                        "fiscal_quarter": 4,
                        "end": "2025-08-31",
                    }
                ],
            },
            "filings": [
                {
                    "form": "10-K",
                    "filingDate": "2025-10-08",
                    "reportDate": "2025-08-31",
                    "accessionNumber": "0000909832-25-000101",
                },
                {
                    "form": "8-K",
                    "items": "2.02,9.01",
                    "filingDate": "2025-09-25",
                    "reportDate": "2025-09-25",
                    "accessionNumber": "0000909832-25-000093",
                },
            ],
        },
        "SEC",
    )

    class CostModel:
        name = "cost-test"

        async def complete(self, *, instructions, text, schema, context=""):
            return schema(found=True, value=5.7, unit="%", row="Total Company", column="16 Weeks")

    sec = SecClient(lambda: None)
    sec.filing_documents = _documents  # type: ignore[method-assign]
    sec.get = _get(document)  # type: ignore[method-assign]
    model = CostModel()
    job = Job(
        ticker="COST",
        cik="909832",
        kpis=["Comparable Sales Total Company"],
        periods=["2025-Q4"],
        provider_name=model.name,
    )
    asyncio.run(KpiService(repo, sec).run(job, model))
    rows = repo.kpi_values("909832")
    if conflict:
        assert rows == []
        assert any(
            "The document reports 2025-Q4, while the financial data reports 2026-Q4" in error
            for error in job.errors
        )
    else:
        assert len(rows) == 1
        assert rows[0]["period"] == "2025-Q4"
        assert rows[0]["status"] == "bestaetigt"
        assert rows[0]["value"] == 0.057
    asyncio.run(sec.close())
    repo.close()


def test_nflx_falls_back_to_the_10q_only_for_missing_kpis(tmp_path):
    import json

    from fundterm.db.repo import Repository
    from fundterm.providers.sec.client import SecClient
    from fundterm.providers.sec.filings import filing_rows

    excerpt = json.loads((FIXTURES / "nflx_submissions_excerpt.json").read_text())
    rows = filing_rows(excerpt, "1065280")[:2]
    release = parse((FIXTURES / "nflx_ex991.htm").read_text())
    quarterly = parse(
        "<p>Item 2. Management's Discussion and Analysis</p>"
        "<table><tr><td>Metric</td><td>Q3'26</td></tr><tr><td>Other KPI</td><td>4</td></tr></table>"
    )
    seen = []

    class Model:
        name = "nflx-test"

        async def complete(self, *, instructions, text, schema, context=""):
            margin = "Operating Margin" in instructions
            is_release = "Other KPI | 4" not in text
            if is_release:
                return schema(
                    values=[
                        {
                            "name": "Operating Margin",
                            "found": True,
                            "value": 34.6,
                            "unit": "%",
                            "row": "Operating Margin",
                            "column": "Q3'26",
                        }
                    ]
                    if margin
                    else []
                )
            assert not margin
            return schema(found=True, value=4, row="Other KPI", column="Q3'26")

    async def documents(cik, accession):
        seen.append(accession[-3:])
        if accession.endswith("290"):
            return [{"type": "EX-99.1", "name": "ex991.htm", "url": "https://sec.test/ex991.htm"}]
        return [{"type": "10-Q", "name": "nflx-20260930.htm", "url": "https://sec.test/10q.htm"}]

    async def get(url):
        return _Response(release.html if url.endswith("ex991.htm") else quarterly.html)

    async def run():
        sec = SecClient(lambda: None)
        sec.filing_documents = documents  # type: ignore[method-assign]
        sec.get = get  # type: ignore[method-assign]
        try:
            await KpiService(repo, sec).run(job, Model())
        finally:
            await sec.close()

    repo = Repository(tmp_path / "k.db")
    try:
        repo.put("company", "1065280", {"filings": rows}, "SEC")
        job = Job("NFLX", "1065280", ["Operating Margin", "Other KPI"], ["2026-Q3"], Model.name)
        asyncio.run(run())
        assert seen == ["290", "291"]
        assert job.done == job.total == 4
        values = {row["name"]: row for row in repo.kpi_values("1065280")}
        assert values["Operating Margin"]["status"] == "bestaetigt"
        assert values["Operating Margin"]["document"].endswith("290")
        assert values["Other KPI"]["status"] == "bestaetigt"
        assert values["Other KPI"]["document"].endswith("291")
    finally:
        repo.close()


@pytest.mark.parametrize("count, explicit_entries", [(57, False), (150, True)])
def test_large_kpi_proposal_can_be_saved_and_extracted(
    client, monkeypatch, count, explicit_entries
):
    from fundterm.api import kpi as kpi_api
    from fundterm.kpi.propose import ProposalResult

    stub_company(monkeypatch)
    monkeypatch.setattr(kpi_api, "build", lambda settings, **_kwargs: NoCalls())
    entries = [{"name": f"Betriebskennzahl {index}", "unit": "Anzahl"} for index in range(count)]
    started = []

    async def proposal(*args, **kwargs):
        return ProposalResult(entries=entries, source="model", reason="Aus dem Ergebnisbericht.")

    async def run(self, job, provider):
        started.append((job.kpis, job.units))

    monkeypatch.setattr(kpi_api, "propose", proposal)
    monkeypatch.setattr(KpiService, "run", run)
    base = "/api/company/MELI/kpis"
    response = client.post(f"{base}/propose", json={})
    assert response.status_code == 200
    assert response.json()["entries"] == entries
    saved = client.post(f"{base}/list", json={"entries": response.json()["entries"]})
    assert saved.status_code == 200, saved.json()
    assert client.get(base).json()["entries"] == entries
    body = {"quarters": 8}
    if explicit_entries:
        body["entries"] = entries
    extraction = client.post(f"{base}/extract", json=body)
    assert extraction.status_code == 200, extraction.json()
    assert started == [
        ([entry["name"] for entry in entries], {entry["name"]: entry["unit"] for entry in entries})
    ]


@pytest.mark.parametrize("operation", ["list", "extract"])
def test_kpi_entry_limit_returns_localized_error(client, operation):
    entries = [{"name": f"Betriebskennzahl {index}"} for index in range(151)]
    rejected = client.post(f"/api/company/MELI/kpis/{operation}", json={"entries": entries})
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "The KPI list can contain up to 150 metrics."
