from pathlib import Path
from xml.etree import ElementTree as ET

from fundterm.providers.sec.segments import parse_segments, read_geographic_adjustments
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
        "United States",
    }
    assert not block["mismatches"]

    us = next(row for row in block["rows"] if row["member"] == "country:US")
    assert us["parent"] == "example:North AmericaMember"


def sec_block(filing_name, accession, title):
    folder = Path(__file__).parent / "fixtures/sec/u20"
    facts = parse_segments(
        (folder / f"{filing_name}_htm.xml").read_text(),
        {"accessionNumber": accession, "form": "10-Q", "filingDate": "2026-11-01"},
        (folder / f"{filing_name}_lab.xml").read_text(),
        (folder / f"{filing_name}_pre.xml").read_text(),
        include_totals=True,
    )
    return next(block for block in build_segments(facts, "1231") if block["title"] == title)


def test_sec_cat_reportable_segments_reconcile():
    block = sec_block("cat-20260930", "cat-q3-2026", "Umsatz nach Segment")
    rows = {row["label"]: row for row in block["rows"]}
    parent = "us-gaap:ReportableSegmentAggregationBeforeOtherOperatingSegmentMember"
    assert {row["label"] for row in rows.values() if row["parent"] == parent} == {
        "Construction Industries",
        "Power & Energy",
        "Resource Industries",
        "Financial Products",
    }
    assert rows["Überleitung"]["values"][0]["value"] == -1949000000
    assert not block["mismatches"]


def test_sec_meta_us_is_a_subset():
    block = sec_block("meta-20220930", "meta-q3-2022", "Umsatz nach Region")
    row = next(row for row in block["rows"] if row["member"] == "country:US")
    assert row["parent"] == "meta:USCanadaMember"
    assert row["values"][0]["value"] == 11290000000
    assert not block["mismatches"]


def test_sec_tsla_product_layout_matches_the_numbers():
    block = sec_block("tsla-20260930", "tsla-q3-2026", "Umsatz nach Produkt/Plattform")
    rows = {row["label"]: row for row in block["rows"]}
    assert rows["Services And Other"]["parent"] is None
    assert (
        rows["Energy Generation And Storage Sales"]["parent"]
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


def test_derived_product_quarters_require_a_consolidated_sum():
    facts = []
    for label, axis, annual, nine_months in (
        ("Total", None, 1000, 750),
        ("Alpha", PRODUCT, 610, 450),
        ("Beta", PRODUCT, 390, 310),
    ):
        facts.extend(
            [
                example_fact(
                    label, annual, axis, start="2025-01-01", end="2025-12-31", form="10-K"
                ),
                example_fact(label, nine_months, axis, start="2025-01-01", end="2025-09-30"),
            ]
        )
    block = build_segments(facts, "1231")[0]
    assert all(value["period"] == "annual" for row in block["rows"] for value in row["values"])

    facts[-1]["val"] = 300
    block = build_segments(facts, "1231")[0]
    assert (
        sum(
            value["value"]
            for row in block["rows"]
            for value in row["values"]
            if value["period"] == "quarter"
        )
        == 250
    )


def r4_filing(name, accession, form, filed):
    folder = Path(__file__).parent / "fixtures/sec/u20"
    return parse_segments(
        (folder / f"u20-r4-{name}.xml").read_text(),
        {"accessionNumber": accession, "form": form, "filingDate": filed},
        include_totals=True,
    )


def test_msft_restatement_does_not_create_product_quarter():
    annual = r4_filing("msft-annual", "0000950170-23-035122", "10-K", "2023-07-27")
    nine_months = r4_filing("msft-nine-months", "0001564590-22-015675", "10-Q", "2022-04-26")
    block = next(
        block for block in build_segments(annual + nine_months, "0630") if block["axis"] == PRODUCT
    )
    other = next(
        row for row in block["rows"] if row["member"].endswith(":OtherProductsAndServicesMember")
    )
    assert [value["value"] for value in other["values"]] == [373_000_000]
    assert all(value["period"] == "annual" for row in block["rows"] for value in row["values"])
    assert [value["value"] for value in block["total"]["values"]] == [168_088_000_000]


def test_children_count_when_their_parent_has_no_value():
    facts = []
    for year in (2024, 2025):
        dates = {"start": f"{year}-01-01", "end": f"{year}-12-31"}
        facts.extend(
            [
                example_fact("Total", 100, **dates),
                example_fact("Alpha", 30, PRODUCT, parents=["example:CoreMember"], **dates),
                example_fact("Beta", 40, PRODUCT, parents=["example:CoreMember"], **dates),
                example_fact("Retail", 30, PRODUCT, **dates),
            ]
        )
    facts.append(example_fact("Core", 70, PRODUCT, start="2025-01-01", end="2025-12-31"))
    block = build_segments(facts, "1231")[0]
    rows = {row["label"]: row for row in block["rows"]}
    assert rows["Alpha"]["parent"] == rows["Core"]["member"]
    assert {
        value["end"]: value.get("parent", rows["Alpha"]["parent"])
        for value in rows["Alpha"]["values"]
    } == {"2024-12-31": None, "2025-12-31": rows["Core"]["member"]}
    assert not block["mismatches"]


def period_filing(name, accession, form, filed):
    folder = Path(__file__).parent / "fixtures/sec/u20"

    def read(suffix):
        file = folder / f"u20-r6-{name}{suffix}.xml"
        return file.read_text() if file.exists() else None

    return parse_segments(
        read(""),
        {"accessionNumber": accession, "form": form, "filingDate": filed},
        read("-labels"),
        read("-presentation"),
        include_totals=True,
    )


def test_aapl_product_rollup_counts_children_in_2016():
    facts = period_filing("aapl-comparative", "0000320193-18-000145", "10-K", "2018-11-05")
    facts += period_filing("aapl-hierarchy", "0000320193-19-000119", "10-K", "2019-10-31")
    block = next(b for b in build_segments(facts, "0929") if b["axis"] == PRODUCT)
    end = "2016-09-24"
    rows = {
        row["member"]: (row, value)
        for row in block["rows"]
        for value in row["values"]
        if value["end"] == end
    }
    assert rows["aapl:IPhoneMember"][0]["parent"] == "us-gaap:ProductMember"
    assert rows["aapl:IPhoneMember"][1]["parent"] is None
    assert rows["us-gaap:ManufacturedProductOtherMember"][1]["value"] == 11_132_000_000
    assert sum(
        v["value"] for row, v in rows.values() if v.get("parent", row["parent"]) is None
    ) == (215_639_000_000)
    assert not block["mismatches"]


def test_result_subtotal_counts_once_only_in_periods_where_it_matches():
    facts = []
    for year, group in ((2024, 70), (2025, 58)):
        dates = {"start": f"{year}-01-01", "end": f"{year}-12-31"}
        total = 68 if year == 2024 else 126
        for label, amount, axis in (
            ("Company", total, None),
            ("Group", group, BUSINESS),
            ("Alpha", 90, BUSINESS),
            ("Beta", -20, BUSINESS),
        ):
            facts.append(
                example_fact(
                    label,
                    amount,
                    axis,
                    metric="operating_income",
                    metric_label="Betriebsergebnis",
                    tag="us-gaap:OperatingIncomeLoss",
                    **dates,
                )
            )
    block = build_segments(facts, "1231")[0]
    rows = {r["label"]: r for r in block["rows"]}
    assert {
        v["end"]: v.get("parent", rows["Alpha"]["parent"]) for v in rows["Alpha"]["values"]
    } == {"2024-12-31": rows["Group"]["member"], "2025-12-31": None}
    assert [v["value"] for v in rows["Überleitung"]["values"]] == [-2, -2]


def test_intc_result_subtotal_in_2022_reuses_the_reported_adjustments():
    facts = period_filing("intc-result", "0000050863-25-000009", "10-K", "2025-01-31")
    block = next(b for b in build_segments(facts, "1228") if b["axis"] == BUSINESS)
    rows = {
        row["member"]: (row, value)
        for row in block["rows"]
        for value in row["values"]
        if value["end"] == "2022-12-31" and value["period"] == "annual"
    }
    parent = "intc:ClientComputingGroupDatacenterAndAIAndNetworkAndEdgeMember"
    for member in ("ClientComputingGroup", "DatacenterAndAI", "NetworkAndEdge"):
        assert rows[f"intc:{member}Member"][1]["parent"] == parent
    assert rows[parent][1]["value"] == 13_937_000_000
    adjustment = rows["reconciliation"][1]
    assert adjustment["value"] == -7_608_000_000
    assert not adjustment["derived"]


def test_result_reconciles_to_company_total_from_another_filing():
    facts = [
        example_fact(
            "Company",
            400,
            start="2024-01-01",
            end="2024-12-31",
            metric="operating_income",
            metric_label="Betriebsergebnis",
            tag="us-gaap:OperatingIncomeLoss",
            form="10-K",
        )
    ]
    for quarter, start, end in (
        (1, "2024-01-01", "2024-03-31"),
        (2, "2024-04-01", "2024-06-30"),
    ):
        for index, (label, amount, axis) in enumerate(
            (
                ("Company", 80, None),
                ("Alpha", 25, BUSINESS),
                ("Beta", 65, BUSINESS),
                ("Gamma", 20, BUSINESS),
            )
        ):
            if index == 3 and quarter == 1:
                continue
            accession = "company-comparative" if index == 0 else f"segments-{quarter}"
            facts.append(
                example_fact(
                    label,
                    amount,
                    axis,
                    start=start,
                    end=end,
                    metric="operating_income",
                    metric_label="Betriebsergebnis",
                    tag="us-gaap:OperatingIncomeLoss",
                    accn=accession,
                )
            )
    block = build_segments(facts, "1231")[0]
    row = next(row for row in block["rows"] if row["member"] == "reconciliation")
    first = next(value for value in row["values"] if value["end"] == "2024-03-31")
    assert first["value"] == -10
    assert first["derived"]
    assert first["accessions"] == ["company-comparative", "segments-1"]


def test_ba_result_q1_2016_reconciles_to_later_filing():
    facts = period_filing("ba-segments", "0000012927-17-000024", "10-Q", "2017-04-26")
    facts += period_filing("ba-later-layout", "0000012927-17-000073", "10-Q", "2017-10-25")
    facts += period_filing("ba-consolidated", "0000012927-18-000007", "10-K", "2018-02-02")
    block = next(b for b in build_segments(facts, "1231") if b["axis"] == BUSINESS)
    row = next(r for r in block["rows"] if r["member"] == "reconciliation")
    quarter = next(v for v in row["values"] if v["end"] == "2016-03-31")
    assert quarter["value"] == -72_000_000
    assert quarter["derived"]
    assert quarter["accessions"] == ["0000012927-18-000007", "0000012927-17-000024"]


def test_fixed_member_rejects_another_members_total():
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
                example_fact("Total", 180),
                example_fact("Subscription", 120, PRODUCT, member="example:UnrelatedMember"),
                example_fact("North", 60, region, **fixed),
                example_fact("South", 40, region, **fixed),
            ]
        )
        if block["fixed_member"]
    )
    assert block["total"]["values"] == []
    assert not block["mismatches"]


def test_u20_r8_fixed_xom_keeps_the_chemical_scope():
    fixture = Path(__file__).parent / "fixtures/sec/u20/u20-r8-fixed-xom.xml"
    raw = parse_segments(
        fixture.read_text(),
        {"accessionNumber": "0000034088-26-000093", "form": "10-Q", "filingDate": "2026-08-03"},
        include_totals=True,
    )
    block = next(
        block
        for block in build_segments(raw)
        if block["fixed_member"] == "xom:ChemicalProductsMember"
    )
    assert sorted(value["value"] for row in block["rows"] for value in row["values"]) == [
        4_560_000_000,
        5_515_000_000,
    ]
    assert block["total"]["values"] == []
    assert not block["mismatches"]


def test_u20_after_warning_diagnosis_assigns_geography_per_period():
    region = "srt:StatementGeographicalAxis"
    history = [
        example_fact(label, amount, axis, start="2026-04-01", end="2026-06-30", **extra)
        for label, amount, axis, extra in [
            ("Total", 100, None, {}),
            ("Americas", 60, region, {}),
            ("Asia Pacific", 40, region, {}),
            ("United States", 50, region, {"member": "country:US"}),
            ("China", 30, region, {"member": "country:CN"}),
        ]
    ]
    block = build_segments(
        history
        + [
            example_fact("Total", 100),
            example_fact("United States", 50, region, member="country:US"),
            example_fact("China", 30, region, member="country:CN"),
            example_fact("Other", 20, region),
        ]
    )[0]
    rows = {row["member"]: row for row in block["rows"]}
    for country, parent in [
        ("country:US", "example:AmericasMember"),
        ("country:CN", "example:Asia PacificMember"),
    ]:
        row = rows[country]
        by_end = {value["end"]: value for value in row["values"]}
        first, second = by_end["2026-06-30"], by_end["2026-09-30"]
        assert first.get("parent", row["parent"]) == parent
        assert first.get("excluded_from_total", row.get("excluded_from_total", False))
        assert second.get("parent", row["parent"]) is None
        assert not second.get("excluded_from_total", row.get("excluded_from_total", False))
    assert not block["mismatches"]


def test_u20_r8_cisco_regions_do_not_count_the_us_twice():
    fixture = Path(__file__).parent / "fixtures/sec/u20/u20-r8-geography-csco.xml"
    raw = parse_segments(
        fixture.read_text(),
        {"accessionNumber": "0000858877-26-000132", "form": "10-K", "filingDate": "2026-09-03"},
        include_totals=True,
    )
    block = next(block for block in build_segments(raw) if block["title"] == "Umsatz nach Region")
    row = next(row for row in block["rows"] if row["member"] == "country:US")
    assert row["values"][0]["value"] == 34_400_000_000
    assert row["values"][0].get("parent", row["parent"]) == "csco:AmericasSegmentMember"
    assert block["total"]["values"][0]["value"] == 63_325_000_000
    assert not block["warning"]


def test_geography_keeps_a_reported_unallocated_adjustment():
    region = "srt:StatementGeographicalAxis"
    common = {"start": "2025-01-01", "end": "2025-12-31", "form": "10-K"}
    raw = [
        example_fact("Total", 90, **common),
        example_fact("United States", 50, region, member="country:US", **common),
        example_fact("Non-US", 45, region, member="us-gaap:NonUsMember", **common),
        example_fact("Asia", 20, region, member="srt:AsiaMember", **common),
    ]
    note = [
        ["Year ended December 31", "2025"],
        ["Asia", "20"],
        ["Total non-U.S. revenues", "45"],
        ["United States", "50"],
        ["Customer credits", "(5)"],
        ["Total revenues", "90"],
    ]
    instance = """<xbrl xmlns="http://www.xbrl.org/2003/instance"
        xmlns:us-gaap="http://fasb.org/us-gaap/2025">
        <context id="annual"><entity><identifier scheme="example">1</identifier></entity>
        <period><startDate>2025-01-01</startDate><endDate>2025-12-31</endDate></period>
        </context><us-gaap:SegmentReportingDisclosureTextBlock contextRef="annual">
        &lt;table&gt;{}&lt;/table&gt;</us-gaap:SegmentReportingDisclosureTextBlock>
        </xbrl>""".format(
        "".join(
            "&lt;tr&gt;" + "".join(f"&lt;td&gt;{cell}&lt;/td&gt;" for cell in row) + "&lt;/tr&gt;"
            for row in note
        )
    )
    adjustments = read_geographic_adjustments(ET.fromstring(instance), raw)
    block = build_segments(raw + adjustments)[0]
    rows = {row["label"]: row for row in block["rows"]}
    assert rows["Customer credits"]["values"][0]["value"] == -5
    assert rows["Asia"]["parent"] == "us-gaap:NonUsMember"
    assert not block["warning"]


def test_incomplete_breakdown_warning_names_affected_periods():
    block = build_segments(
        [
            example_fact(label, amount, axis, start=start, end=end)
            if end != "2026-12-31"
            else example_fact(
                label,
                {"Total": 300, "Alpha": 175, "Beta": 125}[label],
                axis,
                start=start,
                end=end,
                form="10-K",
            )
            for start, end in [
                ("2026-04-01", "2026-06-30"),
                ("2026-07-01", "2026-09-30"),
                ("2026-01-01", "2026-12-31"),
            ]
            for label, amount, axis in [
                ("Total", 100, None),
                ("Alpha", 50, PRODUCT),
                ("Beta", 25, PRODUCT),
            ]
        ],
        "1231",
    )[0]
    assert block["warning"] == (
        "The company does not report a complete breakdown for Q2 2026 and Q3 2026."
    )


def test_newco_adds_only_a_supplement_reported_in_the_same_revenue_table():
    filing = {"accessionNumber": "newco", "form": "10-K", "filingDate": "2027-01-31"}
    instance = """<xbrl xmlns="http://www.xbrl.org/2003/instance"
        xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
        xmlns:srt="http://fasb.org/srt/2025" xmlns:newco="https://example.com/newco"
        xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
        <unit id="usd"><measure>iso4217:USD</measure></unit>
        {}
        <us-gaap:DisaggregationOfRevenueTableTextBlock contextRef="total">
        {}
        </us-gaap:DisaggregationOfRevenueTableTextBlock>
        </xbrl>"""

    def context(name, amount, dimensions=()):
        segment = "".join(
            f'<xbrldi:explicitMember dimension="{axis}">newco:{member}Member'
            "</xbrldi:explicitMember>"
            for axis, member in dimensions
        )
        return f"""<context id="{name}"><entity><identifier scheme="example">1</identifier>
        {"<segment>" + segment + "</segment>" if segment else ""}</entity>
        <period><startDate>2026-01-01</startDate><endDate>2026-12-31</endDate></period>
        </context><us-gaap:Revenues contextRef="{name}" unitRef="usd" decimals="INF">
        {amount}</us-gaap:Revenues>"""

    facts = (
        context("total", 100)
        + context("platform", 60, ((PRODUCT, "Platform"),))
        + context("other", 30, ((PRODUCT, "Other"),))
        + context("security", 10, ((PRODUCT, "Other"), (BUSINESS, "Security")))
    )

    def table(rows):
        return "&lt;table&gt;{}&lt;/table&gt;".format(
            "".join(
                "&lt;tr&gt;"
                + "".join(f"&lt;td&gt;{cell}&lt;/td&gt;" for cell in row)
                + "&lt;/tr&gt;"
                for row in rows
            )
        )

    heading = ("Year ended", "2026")
    product_rows = [heading, ("Platform", 60), ("Other", 30), ("Total revenue", 100)]
    for disclosure, expected in (
        (table(product_rows) + table([heading, ("Security", 10)]), False),
        (table([*product_rows[:-1], ("Security", 10), product_rows[-1]]), True),
    ):
        parsed = parse_segments(instance.format(facts, disclosure), filing, include_totals=True)
        block = next(
            block
            for block in build_segments(parsed)
            if block["axis"] == PRODUCT and not block["fixed_member"]
        )
        rows = {row["label"]: row["values"][0]["value"] for row in block["rows"]}
        assert ("Security" in rows) is expected
        assert bool(block["warning"]) is not expected


def adjusted_ebitda_facts(beta_annual=390):
    facts = []
    for label, annual, nine_months in (("Alpha", 610, 450), ("Beta", beta_annual, 310)):
        for amount, start, end, form in (
            (annual, "2025-01-01", "2025-12-31", "10-K"),
            (nine_months, "2025-01-01", "2025-09-30", "10-Q"),
        ):
            facts.append(
                example_fact(
                    label,
                    amount,
                    BUSINESS,
                    start=start,
                    end=end,
                    form=form,
                    metric="adjusted ebitda",
                    metric_label="Adjusted EBITDA",
                    tag="example:SegmentAdjustedEBITDA",
                    operating_segments=True,
                )
            )
    return facts


def quarters(block):
    return {
        row["label"]: [value["value"] for value in row["values"] if value["period"] == "quarter"]
        for row in block["rows"]
    }


def test_result_without_consolidated_total_keeps_derived_q4():
    block = build_segments(adjusted_ebitda_facts(), "1231")[0]
    assert block["title"] == "Adjusted EBITDA nach Segment"
    assert quarters(block) == {"Alpha": [160], "Beta": [80]}


def test_result_without_consolidated_total_rejects_q4_from_another_layout():
    facts = adjusted_ebitda_facts()
    facts.append(
        example_fact(
            "Gamma",
            50,
            BUSINESS,
            start="2025-01-01",
            end="2025-12-31",
            form="10-K",
            metric="adjusted ebitda",
            metric_label="Adjusted EBITDA",
            tag="example:SegmentAdjustedEBITDA",
            operating_segments=True,
        )
    )
    block = build_segments(facts, "1231")[0]
    assert all(values == [] for values in quarters(block).values())
