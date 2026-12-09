from pathlib import Path

import pytest

from fundterm.kpi.documents import document_period, fiscal_year_end_period
from fundterm.kpi.text import parse
from fundterm.kpi.verify import CONFIRMED, UNCONFIRMED, verify

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"


def cost_document(name):
    return parse((FIXTURES / f"cost_{name}_ex991.htm").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("filing", "period", "end", "weeks", "value", "status"),
    [
        ("q4", "2025-Q4", "2025-08-31", "16 Weeks", 5.7, CONFIRMED),
        ("q4", "2025-Q4", "2025-08-31", "52 Weeks", 5.9, UNCONFIRMED),
        ("q3", "2026-Q3", "2026-05-10", "12 Weeks", 9.8, CONFIRMED),
        ("q3", "2026-Q3", "2026-05-10", "36 Weeks", 7.9, UNCONFIRMED),
        ("q3", "2026-Q3", "2026-05-10", "12 Weeks", 7.9, UNCONFIRMED),
        ("q3", "2026-Q3", "2026-05-10", "12 Weeks", 6.6, UNCONFIRMED),
        ("month", "2026-Q4", "2026-07-05", "5 Weeks", 8.8, UNCONFIRMED),
    ],
)
def test_comp_sales_in_sec_exhibits(filing, period, end, weeks, value, status):
    evidence = verify(
        cost_document(filing),
        row_label="Total Company",
        value=value,
        unit="%",
        period=period,
        period_end=end,
        column=weeks,
    )
    assert evidence.status == status, evidence.reason


def test_q4_exact_date_does_not_make_annual_column_quarterly():
    document = cost_document("q4")
    assert document_period(document) == ("2025-Q4", "", "2025-08-31")
    kwargs = dict(
        row_label="Membership fees",
        unit="USD",
        period="2025-Q4",
        period_end="2025-08-31",
        column="August 31,2025",
    )
    assert verify(document, value=1_724_000_000, **kwargs).status == CONFIRMED
    assert verify(document, value=5_323_000_000, **kwargs).status == UNCONFIRMED


@pytest.mark.parametrize(
    ("filing", "quote", "value", "unit", "status"),
    [
        ("q4", "914 warehouses", 914, "Anzahl", CONFIRMED),
        ("q4", "$84.4 billion", 84.4e9, "USD", CONFIRMED),
        ("q3", "$6.23 billion", 6.23e9, "USD", UNCONFIRMED),
        ("month", "$29.24 billion", 29.24e9, "USD", UNCONFIRMED),
    ],
)
def test_prose_in_sec_exhibits(filing, quote, value, unit, status):
    period = {"q4": "2025-Q4", "q3": "2026-Q3", "month": "2026-Q4"}[filing]
    evidence = verify(cost_document(filing), quote=quote, value=value, unit=unit, period=period)
    assert evidence.status == status, evidence.reason
    if status == UNCONFIRMED:
        assert "spanning multiple quarters" in evidence.reason


@pytest.mark.parametrize(
    ("duration", "value", "status"),
    [
        ("the quarter", "9.8", CONFIRMED),
        ("12 weeks", "9.8", CONFIRMED),
        ("16 weeks", "5.7", CONFIRMED),
        ("the first 24 weeks", "7.9", UNCONFIRMED),
        ("the first 36 weeks", "7.9", UNCONFIRMED),
        ("52 weeks", "5.9", UNCONFIRMED),
        ("year-to-date", "7.9", UNCONFIRMED),
        ("four weeks", "8.8", UNCONFIRMED),
        ("a retail month", "8.8", UNCONFIRMED),
    ],
)
def test_comp_sales_prose_with_costco_reporting_durations(duration, value, status):
    # The SEC exhibits show these comps in tables. Exercise the same values in prose.
    quote = f"comparable sales were {value}%"
    document = parse(f"<p>For {duration}, {quote}.</p>")
    assert (
        verify(document, quote=quote, value=float(value), unit="%", period="2025-Q4").status
        == status
    )


def test_cost_q3_ytd_comp_sales_prose_in_10q():
    # SEC 0000909832-26-000051, MD&A, Net Sales.
    document = parse(
        "<p>The improvement was primarily attributable to an increase in comparable "
        "sales of $6,055 or 10% and $14,553 or 8% during the third quarter and "
        "thirty-six weeks of 2026.</p>"
    )
    evidence = verify(document, quote="$14,553 or 8%", value=8, unit="%", period="2026-Q3")
    assert evidence.status == UNCONFIRMED
    assert "spanning multiple quarters" in evidence.reason


def test_compact_dated_week_headers():
    document = parse("""
        <table>
          <tr><td></td><td>12 Weeks Ended August 31, 2025</td>
          <td>24 Weeks Ended August 31, 2025</td><td>4 Weeks Ended August 31, 2025</td></tr>
          <tr><td>Total Company</td><td>5.7%</td><td>5.9%</td><td>8.8%</td></tr>
        </table>
    """)
    for weeks, value, status in [
        (12, 5.7, CONFIRMED),
        (24, 5.9, UNCONFIRMED),
        (4, 8.8, UNCONFIRMED),
    ]:
        evidence = verify(
            document,
            row_label="Total Company",
            value=value,
            unit="%",
            period="2025-Q4",
            period_end="2025-08-31",
            column=f"{weeks} Weeks Ended August 31, 2025",
        )
        assert evidence.status == status


def test_cost_fiscal_close_prefers_the_actual_annual_filing_date():
    assert fiscal_year_end_period("2025-08-31", "0830", {"2025-08-31"}) == "2025-Q4"
    assert fiscal_year_end_period("2025-08-31", "0830", set()) == ""
    assert fiscal_year_end_period("2026-05-10", "0830", {"2025-08-31"}) == ""


def test_cost_q3_reads_fiscal_year_from_exhibit_title():
    assert document_period(cost_document("q3")) == ("2026-Q3", "", "2026-05-10")


@pytest.mark.parametrize(
    ("title_year", "expected"),
    [(" FISCAL YEAR 2026", "2026-Q1"), (" FISCAL 2026", "2026-Q1"), ("", "")],
)
def test_cost_q1_fiscal_year_comes_from_title(title_year, expected):
    document = parse(
        f"<h1>COSTCO REPORTS FIRST QUARTER{title_year} OPERATING RESULTS</h1>"
        "<p>Costco announced results for the 12 weeks of fiscal 2026 "
        "ended November 23, 2025.</p>"
    )
    assert document_period(document) == (expected, "", "2025-11-23")


def test_annual_filing_near_new_year_uses_the_nominal_fiscal_close():
    annual_dates = {"2026-01-02"}
    assert fiscal_year_end_period("2026-01-02", "1231", annual_dates) == "2025-Q4"
    assert fiscal_year_end_period("2026-01-02", "", annual_dates) == "2026-Q4"
    assert fiscal_year_end_period("2026-01-02", "0830", annual_dates) == "2026-Q4"
