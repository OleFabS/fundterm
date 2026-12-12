from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from fundterm.providers.sec.form4 import parse_form4, raw_form4_url
from fundterm.providers.yahoo.ownership import extract_ownership_and_events

SAMPLE_FORM4 = """<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <reportingOwnerId>
      <rptOwnerName>Jane Example</rptOwnerName>
    </reportingOwnerId>
    <reportingOwnerRelationship>
      <isDirector>0</isDirector>
      <isOfficer>1</isOfficer>
      <officerTitle>Chief Financial Officer</officerTitle>
    </reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-11-15</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>125.50</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>24000</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-11-10</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>500</value></transactionShares>
        <transactionPricePerShare><value>120.00</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>25000</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""


def test_parse_form4_extracts_transactions_and_strips_xslt_prefix() -> None:
    url = raw_form4_url("0001065280", "0001065280-26-000123", "xslF345X05/form4.xml")
    assert url == "https://www.sec.gov/Archives/edgar/data/1065280/000106528026000123/form4.xml"

    txns = parse_form4(
        SAMPLE_FORM4,
        accession="0001065280-26-000123",
        filing_date="2026-11-16",
        url=url,
    )
    assert len(txns) == 2
    sale = txns[0]
    assert sale["insider"] == "Jane Example"
    assert sale["role"] == "Chief Financial Officer"
    assert sale["date"] == "2026-11-15"
    assert sale["code"] == "S"
    assert sale["action"] == "Sale"
    assert sale["shares"] == 1000.0
    assert sale["price"] == 125.5
    assert sale["value"] == 125500.0
    assert sale["shares_after"] == 24000.0

    purchase = txns[1]
    assert purchase["code"] == "P"
    assert purchase["action"] == "Purchase"
    assert purchase["value"] == 60000.0


def test_extract_yahoo_ownership_and_events() -> None:
    class FakeStock:
        institutional_holders = pd.DataFrame(
            [
                {
                    "Holder": "Vanguard Group Inc",
                    "Shares": 38_000_000,
                    "Date Reported": pd.Timestamp("2026-09-30"),
                    "pctHeld": 0.088,
                    "Value": 3_800_000_000,
                    "pctChange": 0.012,
                }
            ]
        )
        major_holders = pd.DataFrame(
            {"Value": [0.015, 0.82, 0.83, 3100]},
            index=[
                "insidersPercentHeld",
                "institutionsPercentHeld",
                "institutionsFloatPercentHeld",
                "institutionsCount",
            ],
        )
        calendar = {
            "Earnings Date": [date(2027, 1, 20)],
            "Earnings Average": 5.42,
            "Revenue Average": 10_500_000_000,
            "Ex-Dividend Date": date(2026, 12, 18),
        }

    result = extract_ownership_and_events(FakeStock())
    assert len(result["institutions"]) == 1
    holder = result["institutions"][0]
    assert holder["holder"] == "Vanguard Group Inc"
    assert holder["shares"] == 38_000_000.0
    assert holder["pct_held"] == 8.8
    assert holder["date_reported"] == "2026-09-30"

    assert result["major_holders"]["insiders_pct"] == 1.5
    assert result["major_holders"]["institutions_pct"] == 82.0
    assert result["major_holders"]["institutions_count"] == 3100

    assert result["events"]["earnings_dates"] == ["2027-01-20"]
    assert result["events"]["eps_estimate"] == 5.42
    assert result["events"]["revenue_estimate"] == 10_500_000_000.0
    assert result["events"]["ex_dividend_date"] == "2026-12-18"


@pytest.mark.anyio
async def test_ownership_endpoint_isolates_yahoo_failure_and_caches_form4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    from fundterm.app import create_app
    from fundterm.config import Identity
    from fundterm.db.repo import Repository
    from fundterm.providers.base import ProviderError
    from fundterm.services import ownership as ownership_svc
    from fundterm.services.company import CompanyService

    app = create_app(tmp_path)
    app.state.config.save(Identity(name="Test User", email="test@example.com"))
    repo = Repository(tmp_path / "fundterm.duckdb")
    repo.put(
        "company",
        "0001065280",
        {
            "ticker": "NFLX",
            "name": "Netflix, Inc.",
            "cik": "0001065280",
            "foreign_issuer": False,
            "filings": [
                {
                    "accessionNumber": "0001065280-26-000123",
                    "form": "4",
                    "filingDate": "2026-11-16",
                    "primaryDocument": "xslF345X05/form4.xml",
                }
            ],
            "financials": {"values": [], "source": "SEC"},
        },
        "SEC",
    )

    class FakeSec:
        async def get(self, url: str) -> httpx.Response:
            assert url.endswith("/form4.xml")
            return httpx.Response(200, text=SAMPLE_FORM4)

        async def close(self) -> None:
            return None

    class FakeCompanyService(CompanyService):
        async def company(self, ticker: str) -> dict:
            cached = self.repo.get("company", "0001065280")
            assert cached is not None
            return {**cached.value, "stale": False, "fetched_at": cached.fetched_at}

    async def fail_yahoo(_ticker: str) -> dict:
        raise ProviderError("Yahoo temporarily unavailable")

    monkeypatch.setattr(ownership_svc, "fetch_yahoo_ownership", fail_yahoo)
    app.state.company_service = FakeCompanyService(repo, FakeSec())  # type: ignore[arg-type]

    transport = httpx.ASGITransport(app=app)
    headers = {"host": "127.0.0.1:8000"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        resp = await client.get("/api/company/NFLX/ownership", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["insiders"]) == 2
        assert body["insiders"][0]["insider"] == "Jane Example"
        assert body["institutions"] == []
        assert any("Yahoo" in w for w in body["warnings"])
    repo.close()
