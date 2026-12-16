import asyncio
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from fundterm.app import create_app
from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.base import ProviderError
from fundterm.providers.sec.client import RateGate, SecClient
from fundterm.services.company import COMPANY_TTL, FINANCIALS_VERSION, CompanyService

NFLX, NBIS, NEWCO = "1065280", "1513845", "1700000"
COMPANIES = {NFLX: "Netflix", NBIS: "Nebius", NEWCO: "Newco"}
EXPIRED = COMPANY_TTL + 1  # seconds, just beyond the 24-hour company cache window
COMPANYFACTS = {
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "start": "2024-01-01",
                            "end": "2024-12-31",
                            "val": 100,
                            "filed": "2025-02-01",
                            "accn": "0000000001-25-000001",
                        }
                    ]
                }
            }
        }
    }
}
OLDER_PAGE = {
    "accessionNumber": ["0000000000-19-000001"],
    "form": ["10-K"],
    "filingDate": ["2019-02-01"],
    "primaryDocument": ["old.htm"],
}


def count(calls: list[str], fragment: str) -> int:
    return sum(fragment in path for path in calls)


class OfflineQuarterly:
    async def quarterly(self, ticker: str) -> list[dict]:
        raise ProviderError("fixture outage")


@pytest.fixture
def fixture_client(tmp_path):
    pytest.importorskip("duckdb")
    app = create_app(tmp_path)
    identity = Identity(name="Alice", email="alice@example.org")
    app.state.config.save(identity)
    calls: list[str] = []
    state = {
        "now": 1_000.0,
        "down": False,
        "facts": deepcopy(COMPANYFACTS),
        "filings": {
            NFLX: [("0000000001-25-000001", "10-K")],
            NBIS: [("0000000002-25-000001", "20-F")],
            NEWCO: [("0000000003-25-000001", "10-K")],
        },
    }

    def submissions(cik: str) -> dict:
        rows = state["filings"][cik]
        recent = {
            "accessionNumber": [accession for accession, _ in rows],
            "form": [form for _, form in rows],
            "filingDate": ["2025-02-01"] * len(rows),
            "primaryDocument": ["report.htm"] * len(rows),
        }
        files = [{"name": f"CIK{int(cik):010}-submissions-001.json"}] if cik == NFLX else []
        return {
            "cik": int(cik),
            "name": COMPANIES[cik],
            "fiscalYearEnd": state.get("fiscal_year_end"),
            "filings": {"recent": recent, "files": files},
        }

    def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if state["down"]:
            return httpx.Response(503)
        if path.endswith("company_tickers_exchange.json"):
            return httpx.Response(
                200,
                json={
                    "fields": ["cik", "name", "ticker", "exchange"],
                    "data": [
                        [int(NFLX), "Netflix", "NFLX", "Nasdaq"],
                        [int(NFLX), "Netflix", "NFLY", "NYSE"],
                        [int(NBIS), "Nebius", "NBIS", "Nasdaq"],
                        [int(NEWCO), "Newco", "NEWC", "Nasdaq"],
                    ],
                },
            )
        if "-submissions-" in path:
            return httpx.Response(200, json=OLDER_PAGE)
        cik = next((cik for cik in COMPANIES if f"CIK{int(cik):010}" in path), None)
        assert cik is not None, f"Unexpected request: {request.url}"
        if "/companyfacts/" in path:
            return httpx.Response(404) if cik == NEWCO else httpx.Response(200, json=state["facts"])
        return httpx.Response(200, json=submissions(cik))

    app.state.company_service = CompanyService(
        Repository(tmp_path / "fundterm.duckdb"),
        SecClient(lambda: identity, transport=httpx.MockTransport(respond), gate=RateGate()),
        clock=lambda: state["now"],
        quarterly=OfflineQuarterly(),
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, calls, state


def test_company_served_from_cache_within_window(fixture_client):
    client, calls, _ = fixture_client
    assert client.get("/api/company/NFLX").status_code == 200
    before = len(calls)
    assert client.get("/api/company/NFLX").status_code == 200
    assert len(calls) == before


def test_financials_refresh_a_fresh_cache_with_old_fiscal_labels(fixture_client):
    client, calls, state = fixture_client
    state["fiscal_year_end"] = "1231"
    annual = state["facts"]["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]
    annual.update(start="2024-12-29", end="2026-01-02")
    assert client.get("/api/company/NFLX").status_code == 200
    repo = client.app.state.company_service.repo
    cik = NFLX.zfill(10)
    cached = repo.get("company", cik)
    repo.put(
        "company",
        cik,
        {
            **cached.value,
            "financials_version": 4,
            "financials": {"values": [{"fiscal_year": 2026}]},
        },
        "SEC",
        now=state["now"],
    )

    repo.put("facts_pending", cik, True, "SEC", now=state["now"])

    response = client.get("/api/company/NFLX/financials")
    assert response.status_code == 200
    assert count(calls, "/companyfacts/") == 2
    assert {row["fiscal_year"] for row in response.json()["values"]} == {2025}
    assert repo.get("company", cik).value["financials_version"] == FINANCIALS_VERSION


def _drain_revalidation(client: TestClient) -> None:
    service = client.app.state.company_service
    if service is not None and client.portal is not None:
        client.portal.call(service.wait_for_revalidation)


def test_company_refreshes_facts_only_after_new_financial_filing(fixture_client):
    client, calls, state = fixture_client
    assert client.get("/api/company/NFLX").status_code == 200
    assert count(calls, "/companyfacts/") == 1
    state["now"] += EXPIRED
    state["filings"][NFLX].append(("0000000001-25-000002", "4"))
    stale = client.get("/api/company/NFLX")
    assert stale.status_code == 200
    assert stale.json()["stale"] is True
    assert stale.json()["refreshing"] is True
    _drain_revalidation(client)
    assert count(calls, "/submissions/CIK0001065280.json") == 2
    assert count(calls, "/companyfacts/") == 1
    state["now"] += EXPIRED
    state["filings"][NFLX].append(("0000000001-25-000003", "10-Q"))
    assert client.get("/api/company/NFLX/financials").json()["refreshing"] is True
    _drain_revalidation(client)
    financials = client.get("/api/company/NFLX/financials").json()
    assert count(calls, "/companyfacts/") == 2
    assert financials["values"][0]["value"] == 100
    assert financials["values"][0]["source"] == "SEC"
    assert not financials["values"][0]["derived"]
    assert client.get("/api/company/UNKNOWN").status_code == 404


def test_older_submission_pages_are_fetched_once(fixture_client):
    client, calls, state = fixture_client
    client.get("/api/company/NFLX")
    state["now"] += EXPIRED
    client.get("/api/company/NFLX")
    _drain_revalidation(client)
    assert count(calls, "CIK0001065280-submissions-001.json") == 1
    assert count(calls, "/submissions/CIK0001065280.json") == 2


def test_sec_outage_serves_cached_data_marked_stale(fixture_client):
    client, _, state = fixture_client
    assert client.get("/api/company/NFLX").json()["stale"] is False
    state["now"] += 86_401
    state["down"] = True
    company = client.get("/api/company/NFLX")
    assert company.status_code == 200
    assert company.json()["stale"] is True
    assert company.json()["name"] == "Netflix"
    financials = client.get("/api/company/NFLX/financials").json()
    assert financials["stale"] is True
    assert financials["values"][0]["value"] == 100
    filings = client.get("/api/company/NFLX/filings").json()
    assert filings["stale"] is True
    assert filings["filings"][0]["accessionNumber"] == "0000000001-25-000001"


def test_company_without_xbrl_gets_empty_financials_with_hint(fixture_client):
    client, _, _ = fixture_client
    response = client.get("/api/company/NEWC/financials")
    assert response.status_code == 200
    assert response.json()["values"] == []
    assert "XBRL" in response.json()["hint"]


def test_foreign_issuer_and_watchlist(fixture_client):
    client, _, _ = fixture_client
    result = client.get("/api/company/NBIS/financials").json()
    assert result["foreign_issuer"]
    assert all(row["period"] != "quarter" for row in result["values"])
    assert "Yahoo" in result["quarterly_note"]
    assert client.post("/api/watchlist", json={"ticker": "nflx"}).json() == ["NFLX"]
    assert client.get("/api/watchlist").json() == ["NFLX"]
    assert client.request("DELETE", "/api/watchlist", json={"ticker": "NFLX"}).json() == []
    assert client.post("/api/watchlist", json={"ticker": "UNKNOWN"}).status_code == 404
    filings = client.get("/api/company/NFLX/filings").json()["filings"]
    assert "sec.gov/Archives" in filings[0]["url"]


def test_company_refresh_retries_delayed_companyfacts(fixture_client):
    client, calls, state = fixture_client
    url = "/api/company/NFLX"
    original = client.get(url).json()
    accession = "0000000001-25-000004"
    state["filings"][NFLX].insert(0, (accession, "10-K"))
    state["now"] += EXPIRED

    pending = client.get(url).json()
    assert pending["stale"] is True
    assert pending["fetched_at"] == original["fetched_at"]
    _drain_revalidation(client)
    assert client.get(url + "/financials").json()["values"][0]["value"] == 100
    after_pending = client.get(url).json()
    assert after_pending["stale"] is True
    assert after_pending["refreshing"] is False
    assert count(calls, "/companyfacts/") == 2

    facts = next(iter(state["facts"]["facts"]["us-gaap"].values()))["units"]["USD"]
    facts.append({**facts[0], "accn": accession, "filed": "2025-02-02", "val": 110})
    state["now"] += 61
    assert client.get(url).json()["refreshing"] is True
    _drain_revalidation(client)
    refreshed = client.get(url).json()
    assert refreshed["stale"] is False
    assert refreshed["refreshing"] is False
    assert client.get(url + "/financials").json()["values"][0]["value"] == 110
    assert count(calls, "/companyfacts/") == 3


def test_company_cache_preserves_listing_metadata(fixture_client):
    client, calls, _ = fixture_client

    async def concurrent_requests():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url=str(client.base_url)) as api:
            return await asyncio.gather(api.get("/api/company/NFLX"), api.get("/api/company/NFLY"))

    first, second = asyncio.run(concurrent_requests())
    assert first.status_code == second.status_code == 200
    assert (first.json()["ticker"], first.json()["exchange"]) == ("NFLX", "Nasdaq")
    assert (second.json()["ticker"], second.json()["exchange"]) == ("NFLY", "NYSE")
    assert client.get("/api/company/NFLY").json()["ticker"] == "NFLY"
    assert count(calls, "/companyfacts/") == 1


def test_segment_route_refreshes_older_cache_format(fixture_client):
    from fundterm.services.segments import SEGMENTS_VERSION

    client, _, state = fixture_client
    repo = client.app.state.company_service.repo
    cik = NFLX.zfill(10)
    repo.put("segments", cik, {"version": 1, "blocks": ["old"]}, "SEC", now=state["now"])

    response = client.get("/api/company/NFLX/segments")
    assert response.status_code == 200
    assert response.json()["version"] == SEGMENTS_VERSION
    assert response.json()["blocks"] == []


def test_segment_route_refreshes_version_ten_for_newco(fixture_client):
    client, _, state = fixture_client
    repo = client.app.state.company_service.repo
    repo.put(
        "segments",
        NEWCO.zfill(10),
        {"version": 10, "blocks": ["obsolete-segment-audit"]},
        "SEC",
        now=state["now"],
    )

    response = client.get("/api/company/NEWC/segments")
    assert response.status_code == 200
    assert response.json()["version"] == 12
    assert response.json()["blocks"] == []


def test_ratios_endpoints_include_groups_provenance_and_daily_closes(fixture_client):
    from datetime import UTC, datetime

    client, _, state = fixture_client
    state["now"] = datetime(2025, 2, 4, tzinfo=UTC).timestamp()
    state["fiscal_year_end"] = "1231"
    facts = state["facts"]["facts"]["us-gaap"]
    base = facts["Revenues"]["units"]["USD"][0]
    facts["EarningsPerShareDiluted"] = {"units": {"USD/shares": [{**base, "val": 5}]}}
    facts["GrossProfit"] = {"units": {"USD": [{**base, "val": 40}]}}

    class Providers:
        async def valuation_market(self, ticker):
            return {
                "currency": "USD",
                "points": [
                    {"time": day, "value": 50} for day in ("2024-12-31", "2025-01-31", "2025-02-03")
                ],
            }

        async def analysts(self, ticker):
            return {
                "ratings": [],
                "forward_consensus": {
                    "source": "Yahoo",
                    "eps": [
                        {"unit": "USD", "value": 5, "analysts": 2, "end": "2025-12-31"},
                        {"unit": "USD", "value": 6, "analysts": 3, "end": "2026-12-31"},
                    ],
                },
            }

    service = client.app.state.company_service
    service.prices = service.analysts = Providers()
    response = client.get("/api/company/NFLX/ratios?cadence=annual")
    assert response.status_code == 200
    data = response.json()
    rows = {row["key"]: row for row in data["rows"]}
    assert rows["gross_margin"]["cells"][0]["value"] == 40
    assert rows["gross_margin"]["cells"][0]["inputs"][0]["source"] == "SEC"
    assert rows["pe"]["cells"][0]["value"] == 10
    assert data["ltm"] == data["current"]
    assert data["current"]["pe"]["value"] == 10
    assert data["current"]["forward_pe"]["inputs"][1]["components"][0]["analysts"] == 2

    daily = client.get("/api/company/NFLX/ratios/daily?key=pe&start=2025-01-01")
    assert daily.status_code == 200
    assert [point["value"] for point in daily.json()["points"]] == [None, 10]
    assert daily.json()["points"][1]["basis_end"] == "2024-12-31"
    assert "publicly filed" in daily.json()["points"][1]["convention"]
    catalog = client.get("/api/company/NFLX/chart-series").json()
    plotted = {row["id"]: row for row in catalog["series"]}
    assert plotted["ratio:pe"]["current"]["value"] == data["ltm"]["pe"]["value"]
    assert plotted["ratio:peg"]["current"]["value"] == data["current"]["peg"]["value"]
    overview = client.get("/api/company/NFLX/ratios/overview").json()["current"]
    assert all(data["ltm"][key] == cell for key, cell in overview.items())
    assert (
        plotted["ratio:forward_pe"]["consensus"]["ntm"]["value"]
        == (data["current"]["forward_pe"]["value"])
    )
    assert client.get("/api/company/NFLX/ratios/daily?key=bogus").status_code == 422


def test_foreign_quarter_availability_requires_matching_earnings_and_falls_back():
    from fundterm.services.foreign_quarters import date_quarter_rows

    quarter = {"metric": "revenue", "period": "quarter", "end": "2026-09-30"}
    filings = [
        {
            "form": "6-K",
            "reportDate": "2026-09-30",
            "filingDate": "2026-10-08",
            "accessionNumber": "0000000001-26-000001",
            "primaryDocument": "monthly.htm",
        },
        {
            "form": "6-K",
            "reportDate": "2026-09-30",
            "filingDate": "2026-10-15",
            "accessionNumber": "0000000001-26-000002",
            "primaryDocument": "results.htm",
        },
    ]

    class Service:
        async def _filing_document(self, kind, url):
            if url.endswith("/monthly.htm"):
                return "<p>Company reports September 2026 revenue</p>"
            if url.endswith("/results.htm"):
                return "<p>Financial results for the third quarter ended September 30, 2026</p>"
            return ""

    company = {"cik": "1", "fiscal_year_end": "1231", "filings": filings}
    rows = asyncio.run(date_quarter_rows(Service(), company, [quarter], []))
    assert rows[0]["filed"] == "2026-10-15"
    assert rows[0]["accessions"] == ["0000000001-26-000002"]

    rows = asyncio.run(
        date_quarter_rows(Service(), {**company, "filings": filings[:1]}, [quarter], [])
    )
    assert rows[0]["filed"] == "2026-11-29"
    assert "60 days" in rows[0]["availability"]


def test_daily_valuation_reuses_loaded_filings_until_company_state_changes(
    fixture_client, monkeypatch
):
    from fundterm.services import company_ratios

    client, _, state = fixture_client
    state["fiscal_year_end"] = "1231"
    state["now"] = 1738627200
    facts = state["facts"]["facts"]["us-gaap"]
    base = facts["Revenues"]["units"]["USD"][0]
    facts["EarningsPerShareDiluted"] = {"units": {"USD/shares": [{**base, "val": 5}]}}
    service = client.app.state.company_service

    class Prices:
        async def valuation_market(self, ticker):
            return {"currency": "USD", "points": [{"time": "2025-02-03", "value": 50}]}

    service.prices = Prices()
    build = company_ratios.company_valuation
    calls = []

    async def counted(owner, issuer):
        calls.append(issuer["ticker"])
        return await build(owner, issuer)

    monkeypatch.setattr(company_ratios, "company_valuation", counted)
    url = "/api/company/NFLX/chart-series/daily?key=pe"
    first = client.get(url)
    assert first.status_code == 200
    assert first.json()["points"][0]["value"] == 10
    assert client.get(url).json() == first.json()
    assert calls == ["NFLX"]

    # A refreshed filing state within the price TTL must rebuild the valuation.
    original_company = service.company

    async def refreshed(ticker):
        issuer = await original_company(ticker)
        return {**issuer, "filing_accessions": [*issuer["filing_accessions"], "new-filing"]}

    monkeypatch.setattr(service, "company", refreshed)
    assert client.get(url).status_code == 200
    assert calls == ["NFLX", "NFLX"]
