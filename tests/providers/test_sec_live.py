import asyncio
import os

import pytest

from fundterm.config import Identity
from fundterm.db.repo import Repository
from fundterm.providers.sec.client import SecClient
from fundterm.services.company import CompanyService


@pytest.mark.live
def test_sec_real_companies(tmp_path):
    name = os.environ.get("FUNDTERM_SEC_NAME")
    email = os.environ.get("FUNDTERM_SEC_EMAIL")
    if not name or not email:
        pytest.skip("Set FUNDTERM_SEC_NAME and FUNDTERM_SEC_EMAIL for live requests")

    async def scenario():
        service = CompanyService(
            Repository(tmp_path / "live.duckdb"),
            SecClient(lambda: Identity(name=name, email=email)),
        )
        try:
            for ticker in ["NFLX", "ASML", "NBIS"]:
                result = await service.company(ticker)
                assert result["filings"]
                assert not result["stale"]
                assert any(row["metric"] == "revenue" for row in result["financials"]["values"])
        finally:
            await service.close()

    asyncio.run(scenario())
