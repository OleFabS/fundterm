import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "eval"))

from segments_check import inspect_block  # noqa: E402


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
