import json
from pathlib import Path

from fundterm.providers.sec.segments import parse_segments
from fundterm.services.segments import build_segments

BUSINESS = "us-gaap:StatementBusinessSegmentsAxis"
PRODUCT = "srt:ProductOrServiceAxis"


def example_fact(label, amount, axis=None, **extra):
    return {
        "metric": "revenue",
        "axis": axis,
        "fixed_axis": None,
        "fixed_member": None,
        "fixed_label": None,
        "member": f"example:{label}Member" if axis else None,
        "label": label,
        "unit": "USD",
        "val": amount,
        "start": "2026-07-01",
        "end": "2026-09-30",
        "filed": "2026-11-01",
        "form": "10-Q",
        "accn": "example",
        "tag": "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
        **extra,
    }


def test_segment_subtotal_and_derived_reconciliation():
    block = build_segments(
        [
            example_fact("Total", 90),
            example_fact("Group", 100, BUSINESS),
            example_fact("Alpha", 55, BUSINESS, operating_segments=True),
            example_fact("Alpha", 45, BUSINESS),
            example_fact("Beta", 45, BUSINESS),
        ]
    )[0]
    rows = {row["label"]: row for row in block["rows"]}
    assert rows["Alpha"]["parent"] == rows["Group"]["member"]
    assert rows["Beta"]["parent"] == rows["Group"]["member"]
    adjustment = rows["Überleitung"]["values"][0]
    assert adjustment["value"] == -10
    assert adjustment["derived"]
    assert not block["mismatches"]


def test_product_difference_is_not_a_derived_reconciliation():
    block = build_segments(
        [
            example_fact("Total", 90),
            example_fact("Alpha", 55, PRODUCT),
            example_fact("Beta", 45, PRODUCT),
        ]
    )[0]
    assert all(row["label"] != "Überleitung" for row in block["rows"])
    assert block["mismatches"][0]["difference"] == 10


def test_segment_reconciliation_combines_reported_adjustments():
    block = build_segments(
        [
            example_fact("Total", 90),
            example_fact("Alpha", 55, BUSINESS),
            example_fact("Beta", 45, BUSINESS),
            example_fact("Eliminations", -12, BUSINESS, member="srt:IntersegmentEliminationMember"),
            example_fact("Corporate", 2, BUSINESS, member="srt:CorporateNonSegmentMember"),
        ]
    )[0]
    adjustment = next(row for row in block["rows"] if row["label"] == "Überleitung")["values"][0]
    assert adjustment["value"] == -10
    assert not adjustment.get("derived")


def test_region_subset_is_retained_and_excluded_from_rollup():
    axis = "srt:StatementGeographicalAxis"
    block = build_segments(
        [
            example_fact("Total", 100),
            example_fact("North", 60, axis),
            example_fact("South", 40, axis),
            example_fact("Island", 23, axis),
        ]
    )[0]
    assert block["rows"][-1]["label"] == "Island (davon)"
    assert not block["mismatches"]


def test_presentation_parent_requires_a_matching_sum():
    block = build_segments(
        [
            example_fact("Total", 100),
            example_fact("Core", 70, PRODUCT),
            example_fact("Service", 20, PRODUCT, parents=["example:CoreMember"]),
            example_fact("Energy", 10, PRODUCT, parents=["example:CoreMember"]),
        ]
    )[0]
    assert len(block["rows"]) == 3
    assert all(row["parent"] is None for row in block["rows"])
    assert not block["mismatches"]


def test_ltm_is_hidden_for_incomplete_layout():
    periods = [
        ("2025-01-01", "2025-12-31", 400),
        ("2025-01-01", "2025-09-30", 300),
        ("2026-01-01", "2026-09-30", 300),
        ("2026-07-01", "2026-09-30", 100),
    ]
    facts = [
        example_fact(label, amount, axis, start=start, end=end)
        for start, end, amount in periods
        for label, amount, axis in (("Total", amount, None), ("Alpha", amount * 0.7, PRODUCT))
    ]
    complete = build_segments(
        facts
        + [
            example_fact("Beta", amount * 0.3, PRODUCT, start=start, end=end)
            for start, end, amount in periods
        ],
        "1231",
    )[0]
    assert any(value["period"] == "ltm" for value in complete["total"]["values"])

    facts.append(example_fact("Beta", 30, PRODUCT))
    block = build_segments(facts, "1231")[0]
    assert not any(
        value["period"] == "ltm"
        for row in [*block["rows"], block["total"]]
        for value in row["values"]
    )


def test_geographical_segments_complete_country_only_disclosure():
    region = "srt:StatementGeographicalAxis"
    block = next(
        block
        for block in build_segments(
            [
                example_fact("Total", 100),
                example_fact("North America", 60, BUSINESS),
                example_fact("Europe", 40, BUSINESS),
                example_fact("United States", 51, region, member="country:US"),
            ]
        )
        if block["axis"] == region
    )
    assert {row["label"] for row in block["rows"]} == {
        "North America",
        "Europe",
        "United States (davon)",
    }
    assert not block["mismatches"]


def sec_block(filing_name, accession, title, comparison, filed):
    folder = Path(__file__).parent / "fixtures/sec/u20"
    facts = parse_segments(
        (folder / f"{filing_name}_htm.xml").read_text(),
        {"accessionNumber": accession, "form": "10-Q", "filingDate": filed},
        (folder / f"{filing_name}_lab.xml").read_text(),
        (folder / f"{filing_name}_pre.xml").read_text(),
        include_totals=True,
    )
    facts.extend(json.loads((folder / f"{comparison}-facts.json").read_text()))
    return next(block for block in build_segments(facts, "1231") if block["title"] == title)


def test_sec_cat_reportable_segments_reconcile():
    block = sec_block(
        "cat-20260930", "cat-q3-2026", "Umsatz nach Segment", "cat-20240930", "2026-10-28"
    )
    rows = {row["label"]: row for row in block["rows"]}
    parent = "us-gaap:ReportableSegmentAggregationBeforeOtherOperatingSegmentMember"
    assert {
        row["label"]
        for row in rows.values()
        if any(v["end"] == "2026-09-30" and v["parent"] == parent for v in row["values"])
    } == {
        "Construction Industries",
        "Power & Energy",
        "Resource Industries",
        "Financial Products",
    }
    assert (
        next(v["value"] for v in rows["Überleitung"]["values"] if v["end"] == "2026-09-30")
        == -1949000000
    )
    assert (
        next(v for v in rows["Überleitung"]["values"] if v["end"] == "2026-09-30")["parent"] is None
    )
    assert not block["mismatches"]


def test_sec_meta_us_is_a_subset():
    block = sec_block(
        "meta-20220930", "meta-q3-2022", "Umsatz nach Region", "meta-20230930", "2022-10-27"
    )
    row = block["rows"][-1]
    assert row["label"] == "United States (davon)"
    value = next(v for v in row["values"] if v["end"] == "2022-09-30")
    assert value["value"] == 11290000000
    assert value["accessions"] == ["0001326801-23-000103"]
    assert value["excluded_from_total"]
    assert not block["mismatches"]


def test_sec_tsla_product_layout_matches_the_numbers():
    block = sec_block(
        "tsla-20260930",
        "tsla-q3-2026",
        "Umsatz nach Produkt/Plattform",
        "tsla-20250930",
        "2026-10-22",
    )
    rows = {row["label"]: row for row in block["rows"]}
    assert (
        next(v for v in rows["Services And Other"]["values"] if v["end"] == "2026-09-30")["parent"]
        is None
    )
    assert (
        next(
            v
            for v in rows["Energy Generation And Storage Sales"]["values"]
            if v["end"] == "2026-09-30"
        )["parent"]
        == rows["Energy Generation and Storage"]["member"]
    )
    assert not block["mismatches"]


def test_fixed_member_total_requires_rows_in_the_same_period():
    region = "srt:StatementGeographicalAxis"
    fixed = {
        "fixed_axis": PRODUCT,
        "fixed_member": "example:SubscriptionMember",
        "fixed_label": "Subscription",
    }
    block = next(
        block
        for block in build_segments(
            [
                example_fact("Total", 100),
                example_fact("Subscription", 100, PRODUCT),
                example_fact("Subscription", 90, PRODUCT, start="2026-04-01", end="2026-06-30"),
                example_fact("North", 60, region, **fixed),
                example_fact("South", 40, region, **fixed),
            ]
        )
        if block["fixed_member"]
    )
    assert [(value["end"], value["value"]) for value in block["total"]["values"]] == [
        ("2026-09-30", 100)
    ]


def test_region_excludes_country_when_reported_segments_form_the_geographic_rollup():
    region = "srt:StatementGeographicalAxis"
    block = next(
        block
        for block in build_segments(
            [
                example_fact("Total", 18_517, end="2026-10-24", start="2026-07-26"),
                *[
                    example_fact(label, value, axis, end="2026-10-24", start="2026-07-26", **extra)
                    for label, value, axis, extra in (
                        ("Americas", 11_506, BUSINESS, {}),
                        ("Europe, Middle East, And Africa", 4_456, BUSINESS, {}),
                        ("Asia Pacific, Japan, And China", 2_556, BUSINESS, {}),
                        ("United States", 10_500, region, {"member": "country:US"}),
                    )
                ],
            ]
        )
        if block["title"] == "Umsatz nach Region"
    )
    row = next(row for row in block["rows"] if row["member"] == "country:US")
    assert row["values"][0]["excluded_from_total"]
    assert not block["mismatches"]


def test_all_zero_reported_reconciliation_is_omitted():
    block = build_segments(
        [
            example_fact("Total", 100),
            example_fact("Alpha", 60, BUSINESS),
            example_fact("Beta", 40, BUSINESS),
            example_fact("Corporate", 0, BUSINESS, member="srt:CorporateNonSegmentMember"),
        ]
    )[0]
    assert all(row["member"] != "reconciliation" for row in block["rows"])
