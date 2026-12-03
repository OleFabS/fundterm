import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "eval"))

from segments_check import inspect_block, summarize  # noqa: E402


def test_audit_finds_overlapping_layout_bad_parent_and_total_only_column():
    def value(end, amount, accession="new"):
        return dict(unit="USD", period="quarter", end=end, value=amount, accessions=[accession])

    def row(member, amount, parent=None, accession="new"):
        return dict(member=member, parent=parent, values=[value("2020-03-31", amount, accession)])

    block = dict(
        warning=None,
        mismatches=[],
        fixed_member=None,
        rows=[
            row("older", 10, accession="old"),
            row("a", 4),
            row("b", 6),
            row("detail", 3, "a"),
        ],
        total={"values": [value("2020-06-30", 10)]},
    )
    assert {finding["kind"] for finding in inspect_block(block)} == {
        "mixed_layout",
        "parent_difference",
        "total_only",
    }
    block["rows"] = [row("a", 4), row("b", 6)]
    block["total"]["values"] = [value("2020-03-31", 10)]
    assert inspect_block(block) == []


def test_audit_reports_only_consolidated_fallback_for_fixed_total():
    period = dict(unit="USD", period="annual", end="2023-12-31", accessions=["filing"])

    def value(amount):
        return {**period, "value": amount}

    block = dict(
        warning=None,
        mismatches=[],
        fixed_member="product",
        rows=[
            dict(member="a", parent=None, values=[value(6)]),
            dict(member="b", parent=None, values=[value(4)]),
        ],
        total={"values": [{**value(10), "member": "product"}]},
    )
    assert not inspect_block(block, [value(10)])
    block["total"]["values"] = [value(10)]
    assert [finding["kind"] for finding in inspect_block(block, [value(10)])] == [
        "fixed_total_equals_consolidated"
    ]


def test_audit_detects_two_complete_partitions_from_same_filing():
    period = dict(unit="USD", period="annual", end="2023-12-31", accessions=["filing"])
    block = dict(
        warning=None,
        mismatches=[],
        fixed_member=None,
        rows=[
            dict(member=name, parent=None, values=[{**period, "value": value}])
            for name, value in (("a", 7), ("b", 3), ("c", 6), ("d", 4))
        ],
        total={"values": [{**period, "value": 10}]},
    )
    assert {finding["kind"] for finding in inspect_block(block)} == {
        "mixed_layout",
        "total_difference",
    }


@pytest.mark.parametrize("detail", [{"parent": "parent"}, {"excluded_from_total": True}])
def test_audit_uses_period_roles_for_root_and_parent_checks(detail):
    def value(end, amount, **relationship):
        return dict(
            unit="USD",
            period="annual",
            end=end,
            value=amount,
            accessions=["filing"],
            **relationship,
        )

    first, second = "2021-12-31", "2022-12-31"
    block = dict(
        warning=False,
        mismatches=[],
        fixed_member=None,
        total={"values": [value(first, 100), value(second, 100)]},
        rows=[
            dict(member="parent", parent=None, values=[value(first, 90), value(second, 60)]),
            dict(
                member="detail", parent=None, values=[value(first, 40, **detail), value(second, 30)]
            ),
            dict(
                member="other_child",
                parent="parent",
                values=[value(first, 50 if "parent" in detail else 90)],
            ),
            dict(member="separate", parent=None, values=[value(first, 10), value(second, 10)]),
        ],
    )
    assert inspect_block(block) == []
    block["rows"][1]["values"][1]["value"] = 20
    assert [f["kind"] for f in inspect_block(block)] == ["total_difference"]
    if "parent" in detail:
        block["rows"][1]["values"][0]["value"] = 39
        assert [f["kind"] for f in inspect_block(block)] == [
            "parent_difference",
            "total_difference",
        ]


def test_audit_explicit_root_overrides_row_defaults():
    period = dict(unit="USD", period="annual", end="2023-12-31", accessions=["filing"])
    block = dict(
        warning=False,
        mismatches=[],
        fixed_member=None,
        total={"values": [dict(period, value=10)]},
        rows=[
            dict(member="parent", parent=None, values=[dict(period, value=6)]),
            dict(
                member="root",
                parent="parent",
                excluded_from_total=True,
                values=[dict(period, value=4, parent=None, excluded_from_total=False)],
            ),
        ],
    )
    assert inspect_block(block) == []


def test_audit_counts_service_warning_once_even_with_other_findings():
    from segments_check import count_blocks

    finding = {"kind": "total_difference"}
    blocks = [
        {"warning": False, "findings": []},
        {"warning": True, "findings": [{"kind": "warning"}, finding, finding]},
        {"warning": False, "findings": [finding]},
    ]
    company = {**count_blocks(blocks), "blocks": blocks}
    group = summarize({"AAA": company, "BBB": company, "CCC": {"error": "SecError"}})
    assert (company["clean"], company["with_warning"], company["silently_wrong"]) == (1, 1, 1)
    assert (group["clean"], group["with_warning"], group["silently_wrong"], group["total"]) == (
        2,
        2,
        2,
        6,
    )


def test_audit_prefers_filed_value_to_hidden_derived_duplicate():
    period = dict(unit="USD", period="annual", end="2023-12-31", accessions=["filing"])
    found = dict(period, value=-20, derived=False, filed="2024-01-15")
    derived = dict(period, value=-1, derived=True, filed="2024-02-15")
    block = dict(
        warning=False,
        mismatches=[],
        fixed_member=None,
        total={"values": [dict(period, value=100)]},
        rows=[
            dict(member="segment", parent=None, values=[dict(period, value=120)]),
            dict(member="reconciliation", parent=None, values=[found, derived]),
        ],
    )
    assert inspect_block(block) == []
    block["rows"][1]["values"].reverse()
    assert inspect_block(block) == []
    found["value"] = -15
    derived["value"] = -20
    assert [f["kind"] for f in inspect_block(block)] == ["total_difference"]


def test_audit_prefers_newer_filing_when_both_values_are_reported():
    period = dict(unit="USD", period="annual", end="2023-12-31", accessions=["filing"])
    block = dict(
        warning=False,
        mismatches=[],
        fixed_member=None,
        total={"values": [dict(period, value=100)]},
        rows=[
            dict(
                member="segment",
                parent=None,
                values=[
                    dict(period, value=100, derived=False, filed="2024-02-01"),
                    dict(period, value=90, derived=False, filed="2024-01-01"),
                ],
            ),
        ],
    )
    assert inspect_block(block) == []
