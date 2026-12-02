import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

from fundterm.providers.sec.segments import parse_segments
from fundterm.services.segments import build_segments

FIXTURES = Path(__file__).parent / "fixtures/sec/segments"


def facts(ticker: str) -> list[dict]:
    result = []
    filings = {
        "2018-12-31": ("0001065280-19-000043", "10-K", "2019-01-29"),
        "2019-03-31": ("0001065280-19-000157", "10-Q", "2019-04-22"),
        "2019-12-31": ("0001543151-20-000010", "10-K", "2020-03-02"),
        "2020-03-31": ("0001543151-20-000022", "10-Q", "2020-05-08"),
        "2021-03-31": ("0001543151-21-000029", "10-Q", "2021-05-06"),
        "2025-09-30": ("0001065280-25-000406", "10-Q", "2025-10-22"),
        "2026-09-30": ("0001065280-26-000291", "10-Q", "2026-10-21"),
        "2022-01-30": ("0001045810-22-000036", "10-K", "2022-03-18"),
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
        pre = xml.with_name(xml.name.replace("_htm.xml", "_pre.xml"))
        result.extend(
            parse_segments(
                xml.read_text(),
                {"accessionNumber": accn, "form": form, "filingDate": filed},
                lab.read_text(),
                pre.read_text() if pre.exists() else None,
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


def test_nvda_merges_revenue_tags_and_renamed_business_member() -> None:
    raw = facts("NVDA")
    assert {r["tag"] for r in raw if r["metric"] == "revenue" and r["axis"] is not None} >= {
        "us-gaap:Revenues",
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
    }
    blocks = [b for b in build_segments(raw, "0125") if b["title"] == "Umsatz nach Segment"]
    assert len(blocks) == 1
    (row,) = [r for r in blocks[0]["rows"] if r["label"] == "Compute & Networking"]
    assert {v["tag"] for v in row["values"]} >= {
        "us-gaap:Revenues",
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
    }


def test_nvda_reconciles_income_using_dimensionless_total() -> None:
    block = next(
        b
        for b in build_segments(facts("NVDA"), "0125")
        if b["title"] == "Betriebsergebnis nach Segment"
    )
    bridge = next(r for r in block["rows"] if r["label"] == "Überleitung")
    quarter = next(
        v for v in bridge["values"] if v["period"] == "quarter" and v["end"] == "2026-07-26"
    )
    assert quarter["value"] == -2_861_000_000
    assert quarter["derived"]
    assert quarter["derivation"]["formula"] == "Konzernwert − Segmentsumme"
    assert not any(
        (row["member"] or "").endswith(":CorporateNonSegmentMember") for row in block["rows"]
    )
    reported = [value for value in bridge["values"] if not value["derived"]]
    assert reported
    assert all(value["member"].endswith(":CorporateNonSegmentMember") for value in reported)


def test_nvda_product_hierarchy_from_presentation_and_values() -> None:
    block = next(
        b
        for b in build_segments(facts("NVDA"), "0125")
        if b["title"] == "Umsatz nach Produkt/Plattform"
    )
    rows = {r["member"].split(":")[-1]: r for r in block["rows"]}
    assert {
        rows[m]["parent"]
        for m in (
            "HyperscaleMember",
            "AICloudsIndustrialEnterpriseMember",
            "ComputeMember",
            "NetworkingMember",
        )
    } == {rows["DataCenterMember"]["member"]}
    assert block["warning"] is None


def test_uber_splits_geography_and_names_segment_ebitda() -> None:
    blocks = {b["title"]: b for b in build_segments(facts("UBER"), "1231")}
    for title, count in (("Umsatz nach Region", 4), ("Umsatz nach Land", 3)):
        block = blocks[title]
        assert len(block["rows"]) == count
        assert block["warning"] is None
        assert any(v["value"] == 52_017_000_000 for v in block["total"]["values"])
    ebitda = blocks["Adjusted EBITDA nach Segment"]
    mobility = next(r for r in ebitda["rows"] if r["member"].endswith(":MobilityMember"))
    assert any(
        v["fiscal_year"] == 2025 and v["period"] == "annual" and v["value"] == 7_899_000_000
        for v in mobility["values"]
    )


def test_nflx_uses_streaming_total_and_drops_redundant_blocks() -> None:
    blocks = build_segments(facts("NFLX"), "1231")
    (regional,) = [b for b in blocks if "nach Region" in b["title"]]
    assert regional["title"] == "Umsatz nach Region · Streaming"
    assert regional["total"]["member"] == "nflx:StreamingMember"
    assert regional["warning"] is None
    assert not any("Produkt/Plattform · " in b["title"] for b in blocks)
    assert not any(r["label"] == "Reportable Segment" for b in blocks for r in b["rows"])


def test_restatement_replaces_members_for_the_reported_period() -> None:
    raw = facts("NVDA")
    source = next(
        value
        for value in raw
        if value["member"] and value["member"].endswith(":GraphicsSegmentMember")
    )
    raw.append(
        {
            **source,
            "member": "nvda:RetiredSegmentMember",
            "label": "Retired Segment",
            "val": 0,
            "filed": "2000-01-01",
            "accn": "older",
        }
    )
    block = next(b for b in build_segments(raw) if b["title"] == "Umsatz nach Segment")
    assert all(row["label"] != "Retired Segment" for row in block["rows"])


def test_product_details_and_zero_rows_do_not_enter_reconciliation() -> None:
    raw = facts("UBER")
    template = next(
        value for value in raw if value["axis"] is None and value["metric"] == "revenue"
    )
    raw = [{**template, "val": 100}]
    for name, value in (("Main", 60), ("Second", 40), ("Fee", 5), ("Zero", 0)):
        raw.append(
            {
                **template,
                "axis": "srt:ProductOrServiceAxis",
                "member": f"uber:{name}Member",
                "label": name,
                "fixed_label": None,
                "parents": [],
                "val": value,
            }
        )
    block = build_segments(raw, "1231")[0]
    assert {row["label"] for row in block["rows"]} == {"Main", "Second"}
    assert block["warning"] is None


def test_uber_historical_operating_income_tag_is_adjusted_ebitda() -> None:
    blocks = build_segments(facts("UBER"), "1231")
    block = next(b for b in blocks if b["title"] == "Adjusted EBITDA nach Segment")
    rides = next(row for row in block["rows"] if row["label"] == "Rides")
    annual = next(
        value
        for value in rides["values"]
        if value["period"] == "annual" and value["end"] == "2019-12-31"
    )
    assert annual["value"] == 2_071_000_000
    assert annual["tag"] == "us-gaap:OperatingIncomeLoss"
    assert not any(row["label"] == "Überleitung" for row in block["rows"])


def test_nflx_historical_segments_and_streaming_total() -> None:
    blocks = build_segments(facts("NFLX"), "1231")
    business = next(block for block in blocks if block["title"] == "Umsatz nach Segment")
    year = {
        row["label"]: value["value"]
        for row in business["rows"]
        for value in row["values"]
        if value["period"] == "annual" and value["end"] == "2018-12-31"
    }
    assert len(year) == 3
    assert sum(year.values()) == 15_794_341_000
    streaming = next(
        block for block in blocks if block["title"] == "Umsatz nach Region · Streaming"
    )
    assert not any(
        value["period"] == "annual" and value["end"] == "2018-12-31"
        for value in streaming["total"]["values"]
    )


def test_uber_quarterly_segment_note_names_management_measure():
    facts = parse_segments(
        (FIXTURES / "uber-2019-03-31-note.xml").read_text(),
        {"accessionNumber": "0001628280-19-007524", "form": "10-Q", "filingDate": "2019-05-30"},
        presentation_xml=(FIXTURES / "uber-2019-03-31-note-pre.xml").read_text(),
    )
    assert any(
        fact["end"] == "2018-03-31"
        and fact["val"] == 427_000_000
        and fact["metric"] == "contribution profit"
        for fact in facts
    )


def test_segment_parser_prefers_more_precise_duplicate():
    xml = (FIXTURES / "uber-2019-03-31-note.xml").read_text()
    original = next(line for line in xml.splitlines() if ">427000000<" in line)
    rounded = original.replace("427000000", "400000000").replace('decimals="-6"', 'decimals="-8"')
    parsed = parse_segments(
        xml.replace(original, original + "\n" + rounded),
        {"accessionNumber": "test", "form": "10-Q", "filingDate": "2019-05-30"},
    )
    q1 = [fact for fact in parsed if fact["end"] == "2018-03-31"]
    assert [(fact["val"], fact["decimals"]) for fact in q1] == [(427_000_000, "-6")]


def test_nflx_rounded_dvd_is_too_imprecise_for_streaming_total():
    from fundterm.services.segments import _precise_enough

    raw = parse_segments(
        (FIXTURES / "nflx-2020-rounded.xml").read_text(),
        {"accessionNumber": "0001065280-21-000040", "form": "10-K", "filingDate": "2021-01-28"},
        include_totals=True,
    )
    annual = [fact for fact in raw if fact["start"] == "2020-01-01" and fact["end"] == "2020-12-31"]
    dvd = next(fact for fact in annual if fact["member"] == "nflx:DVDMember")
    consolidated = next(fact for fact in annual if fact["member"] is None)
    assert (dvd["decimals"], consolidated["decimals"]) == ("-8", "-3")
    assert not _precise_enough([dvd], consolidated)


def test_nflx_partial_annual_comparatives_keep_complete_quarterly_disclosure():
    raw = []
    for date, accn, form, filed in (
        ("20170331", "0001628280-17-003939", "10-Q", "2017-04-20"),
        ("20170630", "0001065280-17-000046", "10-Q", "2017-07-20"),
        ("20181231", "0001065280-19-000043", "10-K", "2019-01-29"),
    ):
        raw.extend(
            parse_segments(
                (FIXTURES / f"nflx-{date}-historical.xml").read_text(),
                {"accessionNumber": accn, "form": form, "filingDate": filed},
                include_totals=True,
            )
        )
    block = next(b for b in build_segments(raw, "1231") if b["title"] == "Umsatz nach Segment")
    dvd = next(row for row in block["rows"] if row["member"] == "nflx:DomesticDvdMember")
    assert {v["end"]: v["value"] for v in dvd["values"] if v["period"] == "quarter"} == {
        "2016-03-31": 144_747_000,
        "2016-06-30": 138_732_000,
        "2017-03-31": 120_394_000,
        "2017-06-30": 114_737_000,
    }
    assert block["mismatches"] == []


def test_restatement_drops_older_subtotal_when_components_replace_layout():
    raw = parse_segments(
        (FIXTURES / "uber-2019-03-31-note.xml").read_text(),
        {"accessionNumber": "0001628280-19-007524", "form": "10-Q", "filingDate": "2019-05-30"},
    )
    for subtotal in list(raw):
        for label, amount in (("Rides", 477_000_000), ("Eats", subtotal["val"] - 477_000_000)):
            raw.append(
                {
                    **subtotal,
                    "member": f"uber:{label}Member",
                    "label": label,
                    "accn": "0001543151-19-000017",
                    "filed": "2019-11-05",
                    "val": amount,
                }
            )
    block = next(b for b in build_segments(raw, "1231") if "Contribution Profit" in b["title"])
    rows = {r["label"]: r for r in block["rows"]}
    assert "Core Platform" not in rows
    assert rows["Rides"]["parent"] is None
    assert rows["Eats"]["parent"] is None
    assert block["total"]["values"] == []


def test_reconciliation_skips_each_incomplete_quarter_of_the_same_layout():
    from fundterm.services.segments import _complete

    quarters = [
        {
            "unit": "USD",
            "period": "quarter",
            "start": f"2017-0{start}-01",
            "end": f"2017-0{end}-{day}",
            "fiscal_year": 2017,
            "fiscal_quarter": q,
        }
        for q, start, end, day in ((1, 1, 3, 31), (2, 4, 6, 30), (3, 7, 9, 30))
    ]
    cells = {
        (q["unit"], q["period"], q["start"], q["end"]): [
            {**q, "row": row}
            for row in (
                ("domestic", "international", "dvd") if i == 2 else ("domestic", "international")
            )
        ]
        for i, q in enumerate(quarters)
    }
    assert [_complete(cells, q) for q in quarters] == [False, False, True]


def test_segment_rules_apply_to_custom_taxonomy():
    xml = (FIXTURES / "uber-2019-03-31-note.xml").read_text()
    xml = xml.replace("uber", "example").replace("Uber", "Example")
    xml = xml.replace("contribution profit", "portfolio margin")
    xml = xml.replace("CorePlatform", "PrimaryDivision").replace("OtherBets", "NewVentures")
    parsed = parse_segments(
        xml,
        {"accessionNumber": "example", "form": "10-Q", "filingDate": "2019-05-30"},
    )
    assert any(fact["metric"] == "portfolio margin" for fact in parsed)


def test_segment_rules_do_not_use_company_conditions():
    import ast

    companies = set(
        "NFLX UBER NVDA AAPL MSFT AMZN GOOGL META TSLA AVGO AMD INTC QCOM ADBE "
        "CSCO COST PEP JPM CAT PFE DIS ASML TSM".lower().split()
    )
    for source in (
        "src/fundterm/providers/sec/segments.py",
        "src/fundterm/services/segments.py",
    ):
        for node in ast.walk(ast.parse(Path(source).read_text())):
            if isinstance(node, ast.Compare) or isinstance(node, ast.Call):
                assert not any(
                    part.value.lower().split(":")[0] in companies
                    for part in ast.walk(node)
                    if isinstance(part, ast.Constant) and isinstance(part.value, str)
                )


def test_parent_validation_reports_discrepancy_without_consolidated_total():
    from fundterm.services.segments import _validate_hierarchy

    def value(amount):
        return dict(
            unit="USD", period="quarter", start="2020-01-01", end="2020-03-31", value=amount
        )

    rows = {
        "parent": dict(member="parent", parent=None, values=[value(-72)]),
        "detail": dict(member="detail", parent="parent", values=[value(-124)]),
    }
    assert _validate_hierarchy(rows, [])[0]["difference"] == -52


def test_parent_validation_hides_incomplete_detail_when_roots_reconcile():
    from fundterm.services.segments import _validate_hierarchy

    def value(amount):
        return dict(
            unit="USD", period="quarter", start="2020-01-01", end="2020-03-31", value=amount
        )

    rows = {
        "parent": dict(member="parent", parent=None, values=[value(25)]),
        "first": dict(member="first", parent="parent", values=[value(20)]),
        "second": dict(member="second", parent="parent", values=[value(2)]),
        "sibling": dict(member="sibling", parent=None, values=[value(5)]),
    }
    assert _validate_hierarchy(rows, [value(30)]) == []
    assert not rows["first"]["values"]
    assert not rows["second"]["values"]
    assert rows["parent"]["values"][0]["value"] == 25


def test_product_breakdown_includes_tagged_lease_revenue():
    for slug, accession, end, amount in (
        ("rides-2018q3", "0001543151-19-000017", "2018-09-30", 31_000_000),
        ("rides-2019q1", "0001543151-20-000022", "2019-03-31", 10_000_000),
    ):
        facts = parse_segments(
            (FIXTURES / f"u20-fourth-{slug}.xml").read_text(),
            {"accessionNumber": accession, "form": "10-Q", "filingDate": end},
            include_totals=True,
        )
        block = next(b for b in build_segments(facts, "1231") if "Produkt" in b["title"])
        rows = {r["label"]: r for r in block["rows"]}
        rides = rows["Rides"]
        detail = rows["Vehicle Solutions"]
        assert detail["parent"] == rides["member"]
        assert detail["values"][0]["value"] == amount
        assert block["mismatches"] == []


def test_separate_operating_segments_are_not_subtotals():
    facts = parse_segments(
        (FIXTURES / "u20-fourth-ebitda-2019q3.xml").read_text(),
        {"accessionNumber": "0001628280-20-015936", "form": "10-Q", "filingDate": "2020-11-06"},
    )
    block = next(b for b in build_segments(facts, "1231") if "EBITDA" in b["title"])
    rows = {r["member"]: r for r in block["rows"]}
    assert rows["us-gaap:AllOtherSegmentsMember"]["values"][0]["value"] == -72_000_000
    assert rows["uber:ATGAndOtherTechnologyProgramsMember"]["parent"] is None


def test_segment_note_measure_transition_does_not_name_a_new_metric():
    xml = (
        (FIXTURES / "uber-2019-03-31-note.xml")
        .read_text()
        .replace(
            "operating performance measure is contribution profit (loss).",
            "operating performance measure from Segment Adjusted EBITDA "
            "to Segment Operating Income.",
        )
    )
    facts = parse_segments(
        xml, {"accessionNumber": "example", "form": "10-Q", "filingDate": "2026-05-01"}
    )
    assert {fact["metric"] for fact in facts} == {"operating_income"}


def test_complete_older_layout_can_restore_a_custom_member():
    from fundterm.services.segments import _latest_layout

    def value(amount, filed):
        return dict(
            unit="USD",
            start="2020-01-01",
            end="2020-03-31",
            val=amount,
            filed=filed,
            accn=filed,
            form="10-Q",
        )

    old, new = "2020-05-01", "2021-05-01"
    members = {
        "harbor": [value(6, old), value(6, new)],
        "orchard": [value(4, old)],
    }
    assert _latest_layout(members, [value(10, new)]) == {
        "harbor": [value(6, old)],
        "orchard": [value(4, old)],
    }


def test_uber_historical_product_revenue_keeps_reported_components() -> None:
    block = next(
        block
        for block in build_segments(
            json.loads((FIXTURES / "uber-20191231-product-facts.json").read_text()), "1231"
        )
        if block["title"] == "Umsatz nach Produkt/Plattform"
    )
    for end, rides, other, vehicle in (
        ("2017-12-31", 6_888_000_000, 45_000_000, 345_000_000),
        ("2018-12-31", 9_182_000_000, 112_000_000, 143_000_000),
    ):
        reported = {
            row["label"]: (value["value"], value["accessions"])
            for row in block["rows"]
            for value in row["values"]
            if value["period"] == "annual" and value["end"] == end
        }
        for label, amount in (
            ("Ridesharing", rides),
            ("Other Revenue", other),
            ("Vehicle Solutions", vehicle),
        ):
            assert reported[label] == (amount, ["0001543151-20-000010"])


def test_nvda_segment_revenue_keeps_historical_businesses() -> None:
    block = next(
        block
        for block in build_segments(facts("NVDA"), "0128")
        if block["title"] == "Umsatz nach Segment"
    )
    reported = {
        row["label"]: value["value"]
        for row in block["rows"]
        for value in row["values"]
        if value["period"] == "annual" and value["end"] == "2022-01-30"
    }
    assert reported["Graphics"] == 15_868_000_000
    assert reported["Compute & Networking"] == 11_046_000_000


def test_nflx_dvd_is_reported_in_the_prior_year_quarter() -> None:
    raw = parse_segments(
        (FIXTURES / "nflx-20170331-historical.xml").read_text(),
        {"accessionNumber": "0001628280-17-003939", "form": "10-Q", "filingDate": "2017-04-20"},
        include_totals=True,
    )
    block = next(b for b in build_segments(raw, "1231") if b["title"] == "Umsatz nach Segment")
    row = next(r for r in block["rows"] if r["member"] == "nflx:DomesticDvdMember")
    value = next(v for v in row["values"] if v["end"] == "2016-03-31")
    assert value["value"] == 144_747_000
    assert value["accessions"] == ["0001628280-17-003939"]
    assert not value["derived"]
