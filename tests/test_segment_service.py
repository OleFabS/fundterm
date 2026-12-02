import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

from fundterm.providers.sec.segments import parse_segments
from fundterm.services.segments import build_segments

FIXTURES = Path(__file__).parent / "fixtures/sec/segments"


def facts(ticker: str) -> list[dict]:
    result = []
    filings = {
        "2025-09-30": ("0001065280-25-000406", "10-Q", "2025-10-22"),
        "2026-09-30": ("0001065280-26-000291", "10-Q", "2026-10-21"),
        "2024-01-28": ("0001045810-24-000029", "10-K", "2024-02-21"),
        "2026-01-25": ("0001045810-26-000021", "10-K", "2026-02-25"),
        "2025-12-31": ("0001543151-26-000015", "10-K", "2026-02-13")
        if ticker == "UBER"
        else ("0001065280-26-000034", "10-K", "2026-01-23"),
        "2026-07-26": ("0001045810-26-000075", "10-Q", "2026-08-26"),
    }
    for xml in sorted(FIXTURES.glob(f"{ticker}-*_htm.xml")):
        accn, form, filed = filings[xml.name[5:15]]
        lab = xml.with_name(xml.name.replace("_htm.xml", "_lab.xml"))
        result.extend(
            parse_segments(
                xml.read_text(),
                {"accessionNumber": accn, "form": form, "filingDate": filed},
                lab.read_text(),
                include_totals=True,
            )
        )
    return result


def test_nflx_ucan_q4_is_annual_less_nine_months() -> None:
    raw = facts("NFLX")
    block = next(
        b for b in build_segments(raw, "1231") if b["title"] == "Umsatz nach Region · Streaming"
    )
    row = next(r for r in block["rows"] if r["member"].endswith(":UnitedStatesAndCanadaMember"))
    q4 = next(
        value
        for value in row["values"]
        if value["period"] == "quarter" and value["end"] == "2025-12-31"
    )
    source = {
        value["end"]: value["val"]
        for value in sorted(raw, key=lambda value: value["filed"])
        if value["tag"] == block["tag"]
        and value["axis"] == block["axis"]
        and value["member"] == row["member"]
        and value["start"] == "2025-01-01"
    }
    assert q4["value"] == source["2025-12-31"] - source["2025-09-30"]
    assert q4["derived"] and q4["fiscal_quarter"] == 4
    assert "0001065280-26-000034" in q4["accessions"]
    assert any(value["period"] == "ltm" for value in row["values"])


def test_platform_members_with_different_histories_and_mismatch() -> None:
    raw = facts("NVDA")
    raw = [
        v for v in raw if not (v["member"] == "nvda:DataCenterMember" and v["end"] > "2025-07-27")
    ]
    for value in raw:
        if value["tag"] == "us-gaap:Revenues" and value["axis"] is None:
            value["val"] *= 2
    block = next(b for b in build_segments(raw) if b["title"] == "Umsatz nach Produkt/Plattform")
    data_center = next(r for r in block["rows"] if r["member"].endswith(":DataCenterMember"))
    hyperscale = next(r for r in block["rows"] if r["member"].endswith(":HyperscaleMember"))
    assert max(v["end"] for v in data_center["values"]) < max(
        v["end"] for v in hyperscale["values"]
    )
    assert block["warning"]


def test_filing_without_xbrl_makes_no_request() -> None:
    from fundterm.services.company import CompanyService

    sec = AsyncMock()
    service = CompanyService(AsyncMock(), sec)
    assert asyncio.run(service._instance_documents("1", {"isXBRL": 0}, labels=True)) == (
        "",
        None,
        None,
    )
    assert not sec.mock_calls
