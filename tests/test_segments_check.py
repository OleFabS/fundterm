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
