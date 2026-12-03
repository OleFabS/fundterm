from pathlib import Path

import pytest

from fundterm.providers.sec.segments import parse_segments
from fundterm.services.segments import build_segments

FIXTURES = Path(__file__).parent / "fixtures/sec/consolidation"
BUSINESS = "us-gaap:StatementBusinessSegmentsAxis"


def read_fact(name, accession, end, member, amount):
    rows = parse_segments(
        (FIXTURES / f"{name}.xml").read_text(),
        {"accessionNumber": accession, "form": "10-Q", "filingDate": "2025-11-01"},
    )
    assert any(
        row["metric"] == "operating_income"
        and row["axis"] == BUSINESS
        and row["end"] == end
        and row["member"].endswith(f":{member}")
        and row["val"] == amount
        for row in rows
    )


def test_amd_all_other_belongs_to_the_business_axis():
    read_fact("amd-all-other", "0000002488-25-000166", "2024-09-28", "AllOtherMember", -977_000_000)


def test_unh_legacy_consolidation_axis_does_not_hide_united_healthcare():
    read_fact(
        "unh-unitedhealthcare",
        "0000731766-17-000045",
        "2016-09-30",
        "UnitedhealthcareMember",
        2_113_000_000,
    )


@pytest.mark.parametrize("namespace", ["srt", "us-gaap"])
def test_synthetic_consolidation_member_preserves_the_product_axis(namespace):
    xml = """
    <xbrl xmlns="http://www.xbrl.org/2003/instance"
          xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
          xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
          xmlns:srt="http://fasb.org/srt/2025"
          xmlns:us-gaap="http://fasb.org/us-gaap/2025"
          xmlns:example="http://example.test/2025">
      <context id="c">
        <entity><identifier scheme="http://www.sec.gov/CIK">0000000001</identifier><segment>
          <xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">
            example:AlphaMember
          </xbrldi:explicitMember>
          <xbrldi:explicitMember dimension="PREFIX:ConsolidationItemsAxis">
            example:CustomMember
          </xbrldi:explicitMember>
        </segment></entity>
        <period><startDate>2025-01-01</startDate><endDate>2025-03-31</endDate></period>
      </context>
      <unit id="usd"><measure>iso4217:USD</measure></unit>
      <us-gaap:OperatingIncomeLoss contextRef="c" unitRef="usd" decimals="0">
        17
      </us-gaap:OperatingIncomeLoss>
    </xbrl>
    """.replace("PREFIX", namespace)
    [fact] = parse_segments(
        xml, {"accessionNumber": "synthetic", "form": "10-Q", "filingDate": "2025-05-01"}
    )
    assert fact["axis"] == "srt:ProductOrServiceAxis"
    assert fact["member"] == "example:AlphaMember"


def test_nvda_comparative_corporate_total_preserves_reported_all_other():
    original = "0001045810-17-000172"
    comparative = "0001045810-18-000150"
    facts = []
    for name, accession, filed in (
        ("nvda-original", original, "2017-11-21"),
        ("nvda-comparative", comparative, "2018-11-15"),
    ):
        facts.extend(
            parse_segments(
                (FIXTURES / f"{name}.xml").read_text(),
                {"accessionNumber": accession, "form": "10-Q", "filingDate": filed},
                include_totals=True,
            )
        )
    [block] = build_segments(facts)
    assert {
        row["member"]: (value["value"], value["accessions"])
        for row in block["rows"]
        for value in row["values"]
    } == {
        "nvda:GpuMember": (978_000_000, [original]),
        "nvda:TegraProcessorMember": (88_000_000, [original]),
        "nvda:AllOtherMember": (-171_000_000, [original]),
    }
    assert block["total"]["values"][0]["value"] == 895_000_000
