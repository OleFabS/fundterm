import asyncio
import json
from hashlib import sha256
from pathlib import Path

import httpx
import pytest

from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient
from fundterm.providers.sec.instances import merge_instance, parse_instance
from fundterm.services.company import CompanyService
from fundterm.services.financials import financials

FIXTURES = Path(__file__).parents[1] / "fixtures" / "sec"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def test_arqq_recovers_annual_and_half_year_filings(tmp_path):
    annual, half = fixture("ARQQ-filings")
    non_xbrl = {**annual, "accessionNumber": "0001104659-26-090000", "isXBRL": 0}
    future_report = {
        **half,
        "accessionNumber": "0001104659-26-090001",
        "reportDate": "2026-06-30",
    }
    filings = [half, annual, non_xbrl, future_report]
    responses = []
    cik = "0001859690"

    def respond(request):
        path = request.url.path
        responses.append(path)
        if path.startswith("/submissions/"):
            return httpx.Response(
                200,
                json={
                    "cik": cik,
                    "fiscalYearEnd": "0930",
                    "filings": {"recent": {key: [f[key] for f in filings] for key in annual}},
                },
            )
        if "/companyfacts/" in path:
            return httpx.Response(200, json={"facts": {}})
        for filing in (annual, half):
            if filing["accessionNumber"].replace("-", "") not in path:
                continue
            if path.endswith("/index.json"):
                return httpx.Response(
                    200, json={"directory": {"item": [{"name": filing["instance"]}]}}
                )
            if path.endswith("/" + filing["instance"]):
                return httpx.Response(200, text=(FIXTURES / filing["instance"]).read_text())
        pytest.fail(f"Unexpected SEC request: {path}")

    repo = Repository(tmp_path / "financials.duckdb")
    identity = Identity(name="Test User", email="test@example.org")
    sec = SecClient(lambda: identity, transport=httpx.MockTransport(respond))
    service = CompanyService(repo, sec)

    async def refresh():
        try:
            result = await service._refresh(cik, None)
            assert len(responses) == 6
            responses.clear()
            await service._refresh(cik, None)
            assert len(responses) == 2  # Submissions and Companyfacts; instances are cached.
            return result
        finally:
            await service.close()

    result = asyncio.run(refresh())

    data = result["financials"]
    annual_rows = {
        row["metric"]: row
        for row in data["values"]
        if row["start"] == "2024-10-01" and row["end"] == "2025-09-30"
    }
    for metric, value in {
        "revenue": 530_000,
        "operating_income": -38_539_000,
        "net_income": -35_343_000,
        "eps_basic": -2.56,
    }.items():
        row = annual_rows[metric]
        assert row["fiscal_year"] == 2025
        assert row["value"] == value
        assert row["accessions"] == [annual["accessionNumber"]]
    assert annual_rows["eps_basic"]["unit"] == "USD/shares"

    ltm = data["ltm"]
    assert ltm["end"] == "2026-03-31"
    rows = {row["metric"]: row for row in ltm["values"]}
    assert rows["revenue"]["value"] == 1_086_000
    assert rows["revenue"]["derived"]
    assert rows["revenue"]["derivation"]["formula"] == "FY 2025 + 6M 2026 − 6M 2025"
    assert rows["revenue"]["accessions"] == [annual["accessionNumber"], half["accessionNumber"]]
    assert rows["assets"]["value"] == 36_236_000
    assert rows["assets"]["accessions"] == [half["accessionNumber"]]
    assert rows["assets"]["derived"]
    assert "eps_basic" not in rows


def test_instance_excludes_dimensional_profit_loss():
    annual, _ = fixture("ARQQ-filings")
    xml = (FIXTURES / annual["instance"]).read_text()
    assert "explicitMember" in xml
    parsed = parse_instance(xml, annual)
    facts = parsed["ifrs-full"]["ProfitLoss"]["units"]["USD"]
    assert {
        row["val"] for row in facts if row["start"] == "2024-10-01" and row["end"] == "2025-09-30"
    } == {-35_343_000}
    assert len(facts) == xml.count("<ifrs-full:ProfitLoss ") - 1


@pytest.mark.parametrize(
    ("filed", "expected"), [("2026-01-02", 1), ("2025-12-09", 1), ("2025-12-08", 530_000)]
)
def test_latest_filing_wins_and_tie_keeps_companyfacts(filed, expected):
    annual, _ = fixture("ARQQ-filings")
    instance = parse_instance((FIXTURES / annual["instance"]).read_text(), annual)
    tag = "RevenueFromContractsWithCustomers"
    original = instance["ifrs-full"][tag]["units"]["USD"][0]
    existing = {**original, "val": 1, "filed": filed, "accn": "previous"}
    payload = {"facts": {"ifrs-full": {tag: {"units": {"USD": [existing]}}}}}
    merge_instance(payload, instance)
    assert payload["facts"]["ifrs-full"][tag]["units"]["USD"][0]["val"] == expected


def test_nflx_quarterly_ltm_and_missing_comparative():
    payload = fixture("NFLX-LTM")
    ltm = financials(payload, False, "1231")["ltm"]
    assert ltm["end"] == "2026-09-30"
    rows = {row["metric"]: row for row in ltm["values"]}
    assert rows["revenue"]["value"] == 49_734_633_000
    assert rows["operating_cash_flow"]["value"] == 12_307_938_000
    assert rows["assets"]["value"] == 58_681_954_000
    assert rows["revenue"]["derivation"]["formula"] == "FY 2025 + 9M 2026 − 9M 2025"
    assert "eps_basic" not in rows
    revenues = payload["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    revenues[:] = [row for row in revenues if row["end"] != "2025-09-30"]
    ltm = financials(payload, False, "1231")["ltm"]
    assert ltm["end"] == "2026-09-30"
    assert "revenue" not in {row["metric"] for row in ltm["values"]}


@pytest.mark.parametrize(
    ("ticker", "foreign", "digest"),
    [
        ("NFLX", False, "9f2dfa761ab8a6ebb983f03f0a7ddcc7190cf715405b77727f607d1f85e92572"),
        ("ASML", True, "b906b827183e31aea59f4f59aa605f846619d06bee4b9d20dcff70698b092f86"),
        ("NBIS", True, "f40b0b06d27221f2ea3a24baa99fb1e2873acf6e4bf833214c092f7f7fbff8ea"),
    ],
)
def test_existing_financial_rows_are_unchanged(ticker, foreign, digest):
    original_metrics = {
        "assets",
        "investing_cash_flow",
        "financing_cash_flow",
        "cash",
        "eps_basic",
        "operating_income",
        "net_income",
        "current_liabilities",
        "capital_expenditure",
        "eps_diluted",
        "current_assets",
        "gross_profit",
        "liabilities",
        "operating_cash_flow",
        "cost_of_revenue",
        "equity",
        "revenue",
    }
    rows = [
        row
        for row in financials(fixture(ticker), foreign)["values"]
        if row["metric"] in original_metrics
    ]
    assert sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() == digest
