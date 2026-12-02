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
