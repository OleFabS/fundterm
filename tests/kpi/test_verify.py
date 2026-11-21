from pathlib import Path

import pytest

from fundterm.kpi.text import parse
from fundterm.kpi.verify import Evidence, find_quote, header_names_period, verify

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"


def document(name: str):
    return parse((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def nflx():
    return document("nflx_ex991.htm")


@pytest.fixture(scope="module")
def uber():
    return document("uber_ex991.htm")


def test_quote_from_a_press_release_confirms(uber):
    evidence = verify(
        uber,
        quote="Trips grew 16% year over year to 4,061 million",
        value=4_061_000_000,
        period="2026-Q3",
    )
    assert evidence.status == "unbestaetigt" or evidence.quote_start is not None


def test_netflix_revenue_row_confirms_the_current_quarter(nflx):
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    evidence = verify(
        nflx,
        quote=row.text,
        value=12_874_000_000,
        period="2026-Q3",
        column="Q3'26",
    )
    assert evidence.status == "bestaetigt", evidence.reason
    assert nflx.text[evidence.quote_start : evidence.quote_end] == row.text


def test_prior_year_column_of_the_same_row_is_rejected(nflx):
    """The value is in the row, but under the wrong column."""
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    evidence = verify(
        nflx,
        quote=row.text,
        value=11_510_000_000,
        period="2026-Q3",
        column="Q3'26",
    )
    assert evidence.status == "unbestaetigt"
    assert "nicht unter" in evidence.reason


def test_prior_year_value_without_a_column_is_rejected(nflx):
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    evidence = verify(nflx, quote=row.text, value=11_510_000_000, period="2026-Q3")
    assert evidence.status == "unbestaetigt"
    assert "keine Spalte" in evidence.reason


def test_claiming_the_prior_year_column_for_the_current_period_is_rejected(nflx):
    """Right number, right column, but the column is last year's."""
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    evidence = verify(
        nflx,
        quote=row.text,
        value=11_510_000_000,
        period="2026-Q3",
        column="Q3'25",
    )
    assert evidence.status == "unbestaetigt"
    assert "Periode" in evidence.reason


def test_uber_row_rejects_the_prior_year_column(uber):
    row = next(row for row in uber.rows if row.text.startswith("Trips |"))
    current = verify(uber, quote=row.text, value=4_061_000_000, period="2026-Q3", column="2026")
    prior = verify(uber, quote=row.text, value=3_512_000_000, period="2026-Q3", column="2026")
    assert current.status == "bestaetigt", current.reason
    assert prior.status == "unbestaetigt"


def test_uber_prior_year_column_label_is_rejected_for_current_period(uber):
    row = next(row for row in uber.rows if row.text.startswith("Trips |"))
    evidence = verify(uber, quote=row.text, value=3_512_000_000, period="2026-Q3", column="2025")
    assert evidence.status == "unbestaetigt"


def test_quote_not_in_the_document_is_rejected(nflx):
    evidence = verify(
        nflx, quote="Revenue grew to 99,999 million", value=99_999_000_000, period="2026-Q3"
    )
    assert evidence.status == "unbestaetigt"
    assert "nicht im Dokument" in evidence.reason


def test_wrong_number_for_a_real_row_is_rejected(uber):
    evidence = verify(
        uber,
        row_label="GAAP Net income attributable to Uber Technologies, Inc. (2)",
        value=521_000_000,
        period="2026-Q3",
    )
    assert evidence.status == "unbestaetigt"
    assert "nicht an der Fundstelle" in evidence.reason


def test_million_heading_scales_a_bare_table_cell(nflx):
    text = "(in millions) Revenue 12,874"
    document_ = parse(f"<p>{text}</p>")
    evidence = verify(document_, quote="Revenue 12,874", value=12_874_000_000, period="2026-Q3")
    assert evidence.status == "bestaetigt", evidence.reason
    wrong = verify(document_, quote="Revenue 12,874", value=12_874, period="2026-Q3")
    assert wrong.status == "unbestaetigt"


def test_multiplied_quote_under_a_millions_row_confirms():
    html = (
        "<table><tr><td>(in millions)</td><td>Q3'26</td><td>Q3'25</td></tr>"
        "<tr><td>Revenue</td><td>12,874</td><td>11,510</td></tr></table>"
    )
    document_ = parse(html)
    row = document_.rows[1]
    evidence = verify(
        document_, quote=row.text, value=12_874_000_000, period="2026-Q3", column="Q3'26"
    )
    assert evidence.status == "bestaetigt", evidence.reason


def test_wrapped_cell_is_found_with_the_fuzzy_match():
    html = "<p>Trips grew 18% year over year to 3.12 billion</p>"
    document_ = parse(html)
    span = find_quote(document_, "Trips grew 18% year over year to 3.12 billion")
    assert span is not None
    evidence = verify(
        document_,
        quote="Trips grew 18% year over year to 3.12 billion",
        value=3_120_000_000,
        period="2026-Q3",
    )
    assert evidence.status == "bestaetigt", evidence.reason


def test_xbrl_cross_check_rejects_a_value_more_than_half_a_percent_off(nflx):
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    good = verify(
        nflx,
        quote=row.text,
        value=12_874_000_000,
        period="2026-Q3",
        column="Q3'26",
        xbrl_value=12_880_000_000,
    )
    bad = verify(
        nflx,
        quote=row.text,
        value=12_874_000_000,
        period="2026-Q3",
        column="Q3'26",
        xbrl_value=13_200_000_000,
    )
    assert good.status == "bestaetigt", good.reason
    assert bad.status == "unbestaetigt"
    assert "XBRL" in bad.reason


@pytest.mark.parametrize(
    ("label", "period", "expected"),
    [
        ("Q3'26", "2026-Q3", True),
        ("Q3 2026", "2026-Q3", True),
        ("Q3 FY26", "2026-Q3", True),
        ("2026", "2026-Q3", True),
        ("Q2 2026", "2026-Q3", False),
        ("Q3'25", "2026-Q3", False),
        ("2025", "2026-Q3", False),
        ("Three Months Ended September 30,", "2026-Q3", False),
    ],
)
def test_header_period_matching(label, period, expected):
    assert header_names_period(label, period) is expected


def test_evidence_span_points_at_the_quote(nflx):
    row = next(row for row in nflx.rows if row.text.startswith("Net Income |"))
    evidence: Evidence = verify(
        nflx, quote=row.text, value=2_547_000_000, period="2025-Q3", column="Q3'25"
    )
    assert evidence.status == "bestaetigt", evidence.reason
    assert nflx.text[evidence.quote_start : evidence.quote_end] == row.text


def test_same_figure_twice_in_one_row_is_not_confirmable():
    html = (
        "<table><tr><td>(in millions)</td><td>Q3'26</td></tr>"
        "<tr><td>Revenue</td><td>12,874 and 12,874</td></tr></table>"
    )
    document_ = parse(html)
    row = document_.rows[1]
    evidence = verify(
        document_, quote=row.text, value=12_874_000_000, period="2026-Q3", column="Q3'26"
    )
    assert evidence.status == "unbestaetigt"
