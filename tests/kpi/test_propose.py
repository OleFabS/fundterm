import asyncio
import json
from pathlib import Path

from fundterm.kpi.propose import propose
from fundterm.kpi.templates import template_for
from fundterm.llm.base import LlmError

FIXTURE = Path(__file__).parents[1] / "fixtures" / "filings" / "cost_submissions_excerpt.json"


def test_cost_monthly_sales_8k_is_excluded():
    """Use the SEC submissions rows around Costco's July 2026 monthly sales release."""
    from fundterm.kpi.documents import earnings_filings

    filings = earnings_filings(json.loads(FIXTURE.read_text())["filings"])
    assert [filing.accession for filing in filings] == [
        "0000909832-26-000051",
        "0000909832-26-000046",
    ]


def test_cost_proposal_selects_quarterly_release_and_marks_retail_fallback():
    cost = json.loads(FIXTURE.read_text())

    class Sec:
        async def filing_documents(self, cik, accession):
            assert accession == "0000909832-26-000046"
            return [{"type": "EX-99.1", "url": "https://www.sec.gov/quarterly.htm"}]

        async def get(self, url):
            from httpx import Response

            return Response(200, text="<p>Costco reports third quarter operating results</p>")

    class Model:
        async def complete(self, **kwargs):
            assert "Comparable Sales" in kwargs["instructions"]
            raise LlmError("offline")

    result = asyncio.run(
        propose(
            Model(),
            Sec(),
            "909832",
            "Costco Wholesale Corp",
            cost["filings"],
            sic_description=cost["sicDescription"],
        )
    )
    assert result.source == "template"
    assert "Sprachmodell" in result.reason
    assert [entry.name for entry in result.entries] == [
        "Comparable Sales",
        "Membership Fees",
        "Paid Members",
        "Warehouses",
        "E-Commerce Growth",
    ]


def test_default_template_contains_operating_metrics():
    assert ("Customers", "Anzahl") in template_for(None, "Unknown Company")


def test_proposal_normalizes_model_units():
    from fundterm.kpi.propose import normalize_unit

    assert normalize_unit("USD billions") == "USD"
    assert normalize_unit("USD trillion") == "USD"
    assert normalize_unit("EUR (millions)") == "EUR"
    assert normalize_unit("count") == "Anzahl"
    assert normalize_unit("%") == "%"
    assert normalize_unit("basis points") == "bps"
    assert normalize_unit("barrels per day") is None
