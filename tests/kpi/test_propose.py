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


def test_nflx_proposal_keeps_reported_regional_metrics():
    from httpx import Response

    from fundterm.kpi.propose import Entry, Proposal

    regional = [
        Entry(name=f"{region} {metric}", unit=unit)
        for region in ("UCAN", "EMEA", "LATAM", "APAC")
        for metric, unit in (("Revenue", "USD"), ("F/X Neutral Y/Y Growth", "%"))
    ]
    rejected = [
        Entry(name="Free Cash Flow", unit="USD"),
        Entry(name="Operating Margin", unit="%"),
        Entry(name="Revenue Y/Y Growth", unit="%"),
        Entry(name="Revenue Y/Y % Growth", unit="%"),
    ]

    class Sec:
        async def filing_documents(self, cik, accession):
            assert accession == "0001065280-26-000290"
            return [{"type": "EX-99.1", "url": "https://www.sec.gov/ex991_q326.htm"}]

        async def get(self, url):
            return Response(200, text=FIXTURE.with_name("nflx_ex991.htm").read_text("utf-8"))

    class Model:
        async def complete(self, **kwargs):
            report = kwargs["text"]
            instructions = kwargs["instructions"]
            assert "Paid Memberships" not in instructions
            assert "ARPU" not in instructions
            for entry in regional[1::2]:
                assert f"- {entry.name} ({entry.unit})" in instructions
            start = report.index("Regional Breakdown")
            for region in ("UCAN", "EMEA", "LATAM", "APAC"):
                start = report.index(f"{region}: Revenue", start)
                start = report.index("F/X Neutral Y/Y % Growth", start)
            return Proposal(entries=rejected + regional)

    result = asyncio.run(
        propose(
            Model(),
            Sec(),
            "1065280",
            "Netflix",
            [
                {
                    "form": "8-K",
                    "accessionNumber": "0001065280-26-000290",
                    "filingDate": "2026-10-20",
                    "items": "2.02,9.01",
                }
            ],
            sic_description="Services-Video Tape Rental",
        )
    )

    assert result.source == "model"
    assert result.entries == regional[1::2]
    assert all(entry.name in result.reason for entry in rejected)


def test_uber_and_nvda_reported_kpis_exclude_xbrl_segment_revenues():
    from httpx import Response

    from fundterm.kpi.propose import Entry, Proposal

    class Sec:
        async def filing_documents(self, cik, accession):
            return [{"type": "EX-99.1", "url": "https://www.sec.gov/quarterly.htm"}]

        async def get(self, url):
            return Response(200, text="<table><tr><td>Operating results</td></tr></table>")

    class Model:
        def __init__(self, names):
            self.names = names

        async def complete(self, **kwargs):
            assert "jede Zeile der KPI-Tabellen" in kwargs["instructions"]
            return Proposal(entries=[Entry(name=name, unit=unit) for name, unit in self.names])

    uber = [
        ("MAPCs", "Anzahl"),
        ("Trips", "Anzahl"),
        ("Gross Bookings", "USD"),
        ("Mobility Gross Bookings", "USD"),
        ("Delivery Gross Bookings", "USD"),
        ("Freight Gross Bookings", "USD"),
        ("Mobility Gross Bookings Constant-Currency Growth", "%"),
        ("Delivery Gross Bookings Constant-Currency Growth", "%"),
        ("Freight Gross Bookings Constant-Currency Growth", "%"),
    ]
    filings = [{"form": "8-K", "accessionNumber": "1", "filingDate": "2026-11-04", "items": "2.02"}]
    for cik, name, kept, omitted in [
        (
            "1543151",
            "Uber",
            uber,
            [("Mobility Revenue", "USD"), ("Delivery Revenue", "USD"), ("Freight Revenue", "USD")],
        ),
        ("1045810", "NVIDIA", [("Non-GAAP Diluted EPS", "USD")], [("Data Center Revenue", "USD")]),
    ]:
        result = asyncio.run(propose(Model(kept + omitted), Sec(), cik, name, filings))
        assert result.source == "model"
        assert [(entry.name, entry.unit) for entry in result.entries] == kept
        assert all(label in result.reason for label, _ in omitted)


def test_proposal_removes_periods_values_and_notes_before_deduplicating():
    from httpx import Response

    from fundterm.kpi.propose import Entry, Proposal

    class Sec:
        async def filing_documents(self, cik, accession):
            return [{"type": "EX-99.1", "url": "https://www.sec.gov/quarterly.htm"}]

        async def get(self, url):
            return Response(200, text="<p>Quarterly operating results</p>")

    class Model:
        async def complete(self, **kwargs):
            return Proposal(
                entries=[
                    Entry(name="Unique active buyers (Q3'26)", unit="count"),
                    Entry(name="unique active buyers – Q3 2026", unit="Anzahl"),
                    Entry(name="Credit portfolio (30 Sep 2026, approx. $18bn)", unit="USD"),
                    Entry(
                        name="Acquiring TPV FX-neutral YoY growth, Brazil (duplicate check)",
                        unit="%",
                    ),
                    Entry(
                        name="Fintech cost to serve per active user (Q3’26, approx. $1 per month)",
                        unit="USD",
                    ),
                    Entry(name="15-90 day NPL ratio (FY 2026)", unit="%"),
                    Entry(name="Gross merchandise volume (GMV, Q3'26)", unit="USD"),
                    Entry(name="Take rate: 3.5%", unit="%"),
                    Entry(name="Trips, approximately 42 million", unit="Anzahl"),
                    Entry(name="Credit portfolio as of 2026-09-30", unit="USD"),
                ]
            )

    filings = [{"form": "8-K", "accessionNumber": "1", "filingDate": "2026-11-04", "items": "2.02"}]
    result = asyncio.run(propose(Model(), Sec(), "1", "Issuer", filings))

    assert [(entry.name, entry.unit) for entry in result.entries] == [
        ("Unique active buyers", "Anzahl"),
        ("Credit portfolio", "USD"),
        ("Acquiring TPV FX-neutral YoY growth, Brazil", "%"),
        ("Fintech cost to serve per active user", "USD"),
        ("15-90 day NPL ratio", "%"),
        ("Gross merchandise volume (GMV)", "USD"),
        ("Take rate", "%"),
        ("Trips", "Anzahl"),
    ]
