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
UNAVAILABLE = "Kein Sprachmodell eingerichtet."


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
        name = instructions.splitlines()[-1].removeprefix("- ").strip()
        self.calls.append(name)
        if name == "Revenue":
            row = next(row for row in self.document.rows if row.text.startswith("Revenue |"))
            return schema(
                found=True,
                value=12_874_000_000,
                unit="USD",
                column="Q3'26",
                quote=row.text,
            )
        if name == "Paid Memberships":
            return schema(
                found=True,
                value=325_000_000,
                unit="Anzahl",
                quote="Paid memberships were 325.0 million",
            )
        return schema(found=False)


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
