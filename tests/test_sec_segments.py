from pathlib import Path

import pytest

from fundterm.providers.sec.segments import parse_segments

FIXTURES = Path(__file__).parent / "fixtures/sec/segments"
PRODUCT = "srt:ProductOrServiceAxis"
BUSINESS = "us-gaap:StatementBusinessSegmentsAxis"
REGION = "srt:StatementGeographicalAxis"


def read(ticker: str, *, labels: bool = True) -> list[dict]:
    xml = sorted(FIXTURES.glob(f"{ticker}-*_htm.xml"))[-1]
    lab = xml.with_name(xml.name.replace("_htm.xml", "_lab.xml"))
    filing = {"accessionNumber": "test", "form": "10-Q", "filingDate": "2026-11-04"}
    return parse_segments(xml.read_text(), filing, lab.read_text() if labels else None)


def members(rows: list[dict], axis: str, fixed: str | None = None) -> set[str]:
    return {
        row["member"].split(":")[-1]
        for row in rows
        if row["tag"] == "us-gaap:Revenues"
        and row["axis"] == axis
        and (row["fixed_member"].split(":")[-1] if row["fixed_member"] else None) == fixed
    }


def test_nvda_reports_separate_platform_and_business_members() -> None:
    rows = read("NVDA")
    assert {
        "HyperscaleMember",
        "AICloudsIndustrialEnterpriseMember",
        "DataCenterMember",
        "EdgeComputingMember",
    } <= members(rows, PRODUCT)
    assert members(rows, BUSINESS) == {"ComputeAndNetworkingSegmentMember", "GraphicsSegmentMember"}
    assert any(
        row["member"].endswith(":CorporateNonSegmentMember")
        and row["tag"] == "us-gaap:OperatingIncomeLoss"
        for row in rows
    )


def test_label_file_and_missing_file() -> None:
    rows = read("NVDA")
    assert any(row["label"] == "Compute & Networking" for row in rows)
    assert any(
        row["member"].endswith(":DataCenterMember") and row["label"] == "Data Center"
        for row in read("NVDA", labels=False)
    )


def test_uber_ignores_operating_segments_consolidation_axis() -> None:
    rows = read("UBER")
    assert members(rows, BUSINESS) == {"MobilityMember", "DeliveryMember", "FreightMember"}
    assert all(row["fixed_member"] is None for row in rows if row["axis"] == BUSINESS)


def test_nflx_retains_regions_with_streaming_dimension() -> None:
    rows = read("NFLX")
    assert members(rows, REGION, "StreamingMember") == {
        "UnitedStatesAndCanadaMember",
        "EMEAMember",
        "LatinAmericaMember",
        "AsiaPacificMember",
    }
    assert {row["fixed_axis"] for row in rows if row["axis"] == REGION and row["fixed_member"]} == {
        PRODUCT
    }


@pytest.mark.parametrize("ticker", ["NVDA", "UBER"])
def test_one_axis_block_suppresses_two_axis_versions(ticker: str) -> None:
    rows = read(ticker)
    assert not any(
        row["fixed_member"] and len(members(rows, row["axis"])) >= 2
        for row in rows
        if row["tag"] == "us-gaap:Revenues"
    )


def test_nvda_consolidated_income_and_presentation_hierarchy() -> None:
    xml = next(FIXTURES.glob("NVDA-2026-07-26-*_htm.xml"))
    lab = xml.with_name(xml.name.replace("_htm.xml", "_lab.xml"))
    pre = xml.with_name(xml.name.replace("_htm.xml", "_pre.xml"))
    filing = {"accessionNumber": "0001045810-26-000075", "form": "10-Q", "filingDate": "2026-08-26"}
    rows = parse_segments(
        xml.read_text(), filing, lab.read_text(), pre.read_text(), include_totals=True
    )
    quarter = [r for r in rows if r["start"] == "2026-04-27" and r["end"] == "2026-07-26"]
    assert {
        r["val"] for r in quarter if r["axis"] is None and r["metric"] == "operating_income"
    } == {63_734_000_000}
    assert {"United States", "Taiwan"} <= {r["label"] for r in quarter if r["axis"] == REGION}
    assert any(
        r["member"].endswith(":HyperscaleMember") and r["parents"] == ["nvda:DataCenterMember"]
        for r in quarter
        if r["axis"] == PRODUCT
    )


def test_uber_company_specific_segment_metric_uses_standard_label() -> None:
    xml = next(FIXTURES.glob("UBER-2025-12-31-*_htm.xml"))
    lab = xml.with_name(xml.name.replace("_htm.xml", "_lab.xml"))
    filing = {"accessionNumber": "0001543151-26-000015", "form": "10-K", "filingDate": "2026-02-13"}
    rows = parse_segments(xml.read_text(), filing, lab.read_text())
    assert any(
        r["metric_label"] == "Adjusted EBITDA"
        and r["axis"] == BUSINESS
        and r["member"].endswith(":MobilityMember")
        and r["val"] == 7_899_000_000
        for r in rows
    )


def test_parse_segments_strips_whitespace_around_context_dates() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
                xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
                xmlns:us-gaap="http://fasb.org/us-gaap/2023"
                xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
                xmlns:test="http://example.com/test">
      <xbrli:context id="c1">
        <xbrli:entity>
          <xbrli:identifier scheme="http://www.sec.gov/CIK">0001513761</xbrli:identifier>
          <xbrli:segment>
            <xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">
              test:CruiseMember
            </xbrldi:explicitMember>
          </xbrli:segment>
        </xbrli:entity>
        <xbrli:period>
          <xbrli:startDate>\n2018-01-01\n</xbrli:startDate>
          <xbrli:endDate>\n2018-03-31\n</xbrli:endDate>
        </xbrli:period>
      </xbrli:context>
      <xbrli:unit id="u1"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
      <us-gaap:Revenues contextRef="c1" unitRef="u1" decimals="-6">1200000000</us-gaap:Revenues>
    </xbrli:xbrl>
    """
    filing = {"accessionNumber": "0001513761-18-000001", "form": "10-Q", "filingDate": "2018-05-01"}
    rows = parse_segments(xml, filing)
    assert len(rows) == 1
    assert rows[0]["start"] == "2018-01-01"
    assert rows[0]["end"] == "2018-03-31"
