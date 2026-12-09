from pathlib import Path

import pytest

from fundterm.kpi.documents import document_period, fiscal_quarter
from fundterm.kpi.text import parse
from fundterm.kpi.verify import (
    CONFIRMED,
    UNCONFIRMED,
    Evidence,
    find_quote,
    header_names_period,
    verify,
)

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
    """The prose figure must be located and confirmed, not merely found."""
    quote = 'Trips during the quarter grew 16% year-over-year ("YoY") to 4.1 billion'
    evidence = verify(uber, quote=quote, value=4_100_000_000, period="2026-Q3")
    assert evidence.status == "bestaetigt", evidence.reason
    assert uber.text[evidence.quote_start : evidence.quote_end] == quote


def test_netflix_per_share_row_is_read_at_face_value(nflx):
    """EPS under "in millions except per share data" is not scaled by a million."""
    row = next(row for row in nflx.rows if row.text.startswith("Diluted EPS"))
    evidence = verify(nflx, quote=row.text, value=0.87, period="2026-Q3", column="Q3'26")
    assert evidence.status == "bestaetigt", evidence.reason
    scaled = verify(nflx, quote=row.text, value=870_000, period="2026-Q3", column="Q3'26")
    assert scaled.status == "unbestaetigt"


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
    assert "does not appear under" in evidence.reason


def test_prior_year_value_without_a_column_is_rejected(nflx):
    row = next(row for row in nflx.rows if row.text.startswith("Revenue | $"))
    evidence = verify(nflx, quote=row.text, value=11_510_000_000, period="2026-Q3")
    assert evidence.status == "unbestaetigt"
    assert "does not appear under" in evidence.reason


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
    assert "2026-Q3" in evidence.reason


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


def test_a_blank_top_left_header_cell_does_not_shift_the_columns():
    """An empty cell at the start of the header row is dropped while reading.

    Counting a fixed offset would then point one column to the left and confirm
    the prior quarter's figure under the current period's column.
    """
    html = (
        "<p>(in millions)</p><table>"
        "<tr><td></td><td>Q3'25</td><td>Q4'25</td><td>Q1'26</td><td>Q2'26</td>"
        "<td>Q3'26</td></tr>"
        "<tr><td>Revenue</td><td>100</td><td>200</td><td>300</td><td>400</td>"
        "<td>500</td></tr></table>"
    )
    document_ = parse(html)
    correct = verify(
        document_, row_label="Revenue", value=500_000_000, period="2026-Q3", column="Q3'26"
    )
    shifted = verify(
        document_, row_label="Revenue", value=400_000_000, period="2026-Q3", column="Q3'26"
    )
    assert correct.status == "bestaetigt", correct.reason
    assert shifted.status == "unbestaetigt"
    assert "does not appear under" in shifted.reason


def test_a_prior_year_figure_in_prose_is_not_confirmed():
    """Two figures in one sentence: only the current one may be confirmed."""
    sentence = "Revenue was $12.9 billion, compared to $11.5 billion in the prior-year quarter."
    document_ = parse(f"<p>{sentence}</p>")
    current = verify(document_, quote=sentence, value=12_900_000_000, period="2026-Q3")
    prior = verify(document_, quote=sentence, value=11_500_000_000, period="2026-Q3")
    assert current.status == "bestaetigt", current.reason
    assert prior.status == "unbestaetigt"


def test_a_prior_year_figure_first_in_prose_is_not_confirmed():
    """The comparative marker may come before the figure, not only after it."""
    sentence = "Revenue grew to $12.9 billion from $11.5 billion a year earlier."
    document_ = parse(f"<p>{sentence}</p>")
    assert (
        verify(document_, quote=sentence, value=12_900_000_000, period="2026-Q3").status
        == "bestaetigt"
    )
    assert (
        verify(document_, quote=sentence, value=11_500_000_000, period="2026-Q3").status
        == "unbestaetigt"
    )


@pytest.mark.parametrize(
    "sentence",
    [
        "We expect revenue of $13.4 billion in Q4.",
        "Our Q4 outlook calls for revenue of $13.4 billion.",
        "Q4 revenue guidance is $13.4 billion.",
        "Revenue of $13.4 billion is our forecast for Q4.",
    ],
)
def test_a_forecast_figure_in_prose_is_not_confirmed(sentence):
    document_ = parse(f"<p>{sentence}</p>")
    evidence = verify(document_, quote="$13.4 billion", value=13_400_000_000, period="2026-Q4")
    assert evidence.status == "unbestaetigt"
    assert "forecast" in evidence.reason


FX_KPI = "Revenue F/X Neutral Y/Y % Growth"


@pytest.mark.parametrize(
    ("sentence", "value", "status"),
    [
        # Actual compared with an earlier forecast (NFLX Q2'26, Q3'26).
        (
            "Q2 revenue of $12.6B was in-line with our forecast and grew 13% year over"
            " year (+12% on a foreign exchange (F/X) neutral basis), driven by members.",
            12,
            "bestaetigt",
        ),
        (
            "Revenue in Q3 grew 12% year over year (+11% on a foreign exchange (F/X)"
            " neutral basis), and was in-line with our forecast.",
            11,
            "bestaetigt",
        ),
        # The figure after "forecast of" is the forecast itself.
        (
            "Revenue grew 13% year over year, above our forecast of 12% on a foreign"
            " exchange (F/X) neutral basis.",
            12,
            "unbestaetigt",
        ),
        # A leading forecast verb governs every later clause.
        (
            "For Q3, we expect revenue to grow 13% year over year, and 12% on a"
            " foreign exchange (F/X) neutral basis.",
            12,
            "unbestaetigt",
        ),
    ],
)
def test_forecast_comparison_binds_only_the_forecast_figure(sentence, value, status):
    document_ = parse(f"<p>{sentence}</p>")
    quote = sentence.split(", driven")[0]
    evidence = verify(
        document_, kpi_name=FX_KPI, quote=quote, value=value, period="2026-Q3", unit="%"
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("sentence", "value", "status"),
    [
        # NFLX Q2'25: the aside opens before the figure and closes after it.
        (
            "Our Q2 revenue increased by 16% year over year (17% on a foreign"
            " exchange (F/X) neutral basis2).",
            17,
            "bestaetigt",
        ),
        # NFLX Q4'24 and Q1'25: the alternative figure keeps the comparison.
        (
            "Revenue in Q4 increased 16% year over year, or 19% on a foreign"
            " exchange (F/X) neutral basis1.",
            19,
            "bestaetigt",
        ),
        (
            "Revenue grew 16% year over year, or 4% sequentially on a foreign"
            " exchange (F/X) neutral basis.",
            4,
            "unbestaetigt",
        ),
        (
            "Revenue grew 16% year over year, and 19% on a foreign exchange (F/X) neutral basis.",
            19,
            "unbestaetigt",
        ),
        # NFLX Q3'25: one figure for both bases.
        (
            "Revenue in Q3 grew 17% year over year on both a reported and foreign"
            " exchange (F/X) neutral basis1, driven by members.",
            17,
            "bestaetigt",
        ),
        (
            "Revenue in Q3 grew 17% year over year on a reported basis and 18% on a"
            " foreign exchange (F/X) neutral basis.",
            17,
            "unbestaetigt",
        ),
    ],
)
def test_fx_neutral_growth_reads_the_figures_own_clause(sentence, value, status):
    document_ = parse(f"<p>{sentence}</p>")
    quote = sentence.split(", driven")[0]
    evidence = verify(
        document_, kpi_name=FX_KPI, quote=quote, value=value, period="2025-Q3", unit="%"
    )
    assert evidence.status == status, evidence.reason


def test_reported_sentence_ending_at_quote_period_ignores_following_forecast():
    quote = "Revenue was $12.9 billion."
    document = parse(f"<p>{quote} We expect Q4 revenue of $13 billion.</p>")
    evidence = verify(document, quote=quote, value=12_900_000_000, period="2026-Q3")
    assert evidence.status == "bestaetigt"


def test_quote_not_in_the_document_is_rejected(nflx):
    evidence = verify(
        nflx, quote="Revenue grew to 99,999 million", value=99_999_000_000, period="2026-Q3"
    )
    assert evidence.status == "unbestaetigt"
    assert "not found in the document" in evidence.reason


def test_wrong_number_for_a_real_row_is_rejected(uber):
    evidence = verify(
        uber,
        row_label="GAAP Net income attributable to Uber Technologies, Inc. (2)",
        value=521_000_000,
        period="2026-Q3",
    )
    assert evidence.status == "unbestaetigt"
    assert "does not appear in the source excerpt" in evidence.reason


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


@pytest.mark.parametrize(
    "headers, cells, period, column, correct, incorrect",
    [
        (
            "<tr><td></td><td>Q3'25</td><td>Q3'26</td><td>Q4'26 Forecast</td></tr>",
            "<td>Revenue</td><td>—</td><td>500</td><td>600</td>",
            "2026-Q3",
            "Q3'26",
            500,
            600,
        ),
        (
            "<tr><td></td><td>Q3'25</td><td>Q3'26</td></tr>",
            "<td>Revenue (1)</td><td>100</td><td>200</td>",
            "2026-Q3",
            "Q3'26",
            200,
            100,
        ),
        (
            "<tr><td></td><td>Year Ended December 31,</td></tr>"
            "<tr><td></td><td>2025</td><td>2026</td></tr>",
            "<td>Revenue</td><td>40000</td><td>48000</td>",
            "2026-Q4",
            "2026",
            None,
            48000,
        ),
        (
            "<tr><td></td><td>Nine Months Ended September 30,</td>"
            "<td>Three Months Ended September 30,</td></tr>"
            "<tr><td></td><td>2025</td><td>2026</td><td>2025</td><td>2026</td></tr>",
            "<td>Revenue</td><td>30000</td><td>36000</td><td>10000</td><td>12000</td>",
            "2026-Q3",
            "2026",
            12000,
            36000,
        ),
        ("", "<td>Revenue</td><td>11510</td>", "2026-Q3", "", None, 11510),
    ],
)
def test_quarterly_value_requires_the_matching_table_cell(
    headers, cells, period, column, correct, incorrect
):
    document_ = parse(f"<p>(in millions)</p><table>{headers}<tr>{cells}</tr></table>")
    options = {"row_label": "Revenue", "period": period, "column": column}
    assert verify(document_, value=incorrect * 1e6, **options).status == "unbestaetigt"
    if correct is not None:
        assert verify(document_, value=correct * 1e6, **options).status == "bestaetigt"


def test_duration_colspan_and_blank_cell_keep_the_quarter_in_its_grid_column():
    document_ = parse(
        "<p>(in millions)</p><table>"
        '<tr><td></td><td colspan="3">Nine Months Ended September 30,</td>'
        '<td colspan="2">Three Months Ended September 30,</td></tr>'
        "<tr><td></td><td>2024</td><td>2025</td><td>2026</td><td>2025</td><td>2026</td></tr>"
        "<tr><td>Revenue <sup>(1)</sup></td><td></td><td>30</td><td>36</td>"
        "<td>10</td><td>12</td></tr></table>"
    )
    options = {"row_label": "Revenue", "period": "2026-Q3", "column": "2026"}
    assert "Revenue (1)" not in document_.text
    assert verify(document_, value=36e6, **options).status == "unbestaetigt"
    assert verify(document_, value=12e6, **options).status == "bestaetigt"


def test_jpm_prose_fallback_checks_the_sentence():
    jpm = document("kpi_m4_jpm.html")
    hit = verify(
        jpm,
        row_label="Net Interest Income",
        quote="Net interest income was $27.1 billion",
        value=27_100_000_000,
        period="2026-Q3",
    )
    assert hit.status == "bestaetigt", hit.reason
    assert document_period(jpm)[0] == "2026-Q3"
    prior = verify(jpm, quote="$3.4 billion", value=3_400_000_000, period="2026-Q3")
    assert prior.status == "unbestaetigt"
    assert "comparison period" in prior.reason


@pytest.mark.parametrize(
    ("fixture", "row", "column", "period", "period_end", "value", "wrong"),
    [
        (
            "cat",
            "Construction Industries",
            "Third Quarter 2026",
            "2026-Q3",
            "",
            7_983_000_000,
            [6_760_000_000, 874_000_000],
        ),
        (
            "nbis",
            "Revenues",
            "2026",
            "2026-Q3",
            "2026-09-30",
            980_800_000,
            [146_100_000, 1_962_100_000],
        ),
        (
            "pfe",
            "Eliquis(b)",
            "WORLDWIDE | 2026",
            "2026-Q3",
            "2026-09-27",
            2_523_000_000,
            [2_015_000_000, 1_808_000_000, 715_000_000],
        ),
        (
            "xom",
            "Production (koebd)",
            "2Q25",
            "2025-Q2",
            "",
            4_630_000,
            [4_630, 4_551_000, 4_591_000],
        ),
    ],
)
def test_real_quarterly_tables(fixture, row, column, period, period_end, value, wrong):
    source = document(f"kpi_m4_{fixture}.html")
    kwargs = dict(row_label=row, column=column, period=period, period_end=period_end)
    current = verify(source, value=value, **kwargs)
    assert current.status == "bestaetigt", current.reason
    reported_period, _, _ = document_period(source)
    assert (fiscal_quarter(reported_period) or reported_period) == period
    for alternative in wrong:
        assert verify(source, value=alternative, **kwargs).status == "unbestaetigt"


def test_cat_ordinal_has_to_name_the_requested_quarter():
    assert not header_names_period("Third Quarter 2026", "2026-Q2")
    assert header_names_period("Third Quarter 2026", "2026-Q3")


def test_pfe_regional_column_is_not_confirmed():
    filing = document("kpi_m4_pfe.html")
    evidence = verify(
        filing,
        row_label="Eliquis(b)",
        column="United States | 2026",
        value=1_808_000_000,
        period="2026-Q3",
        period_end="2026-09-27",
    )
    assert evidence.status == "unbestaetigt"


def test_pfe_annual_caption_is_not_a_quarterly_header():
    annual = document("kpi_m4_pfe_annual.html")
    evidence = verify(
        annual,
        row_label="Eliquis(b)",
        column="WORLDWIDE | 2025",
        value=7_961_000_000,
        period="2025-Q4",
        period_end="2025-12-31",
    )
    assert evidence.status == "unbestaetigt"
    assert "does not appear under" in evidence.reason


def test_walmart_percentage_points_and_forecast():
    filing = document("kpi_m4_wmt.html")
    kwargs = dict(row_label="Comp sales (ex. fuel)2", period="Q3 FY27", column="Q3 FY27", unit="%")
    evidence = verify(filing, value=2.9, **kwargs)
    assert evidence.status == "bestaetigt", evidence.reason
    for other in (0.029, 4.5):
        assert verify(filing, value=other, **kwargs).status == "unbestaetigt"
    forecast = verify(filing, quote="4.9% to 5.2%", value=4.9, period="Q3 FY27", unit="%")
    assert forecast.status == "unbestaetigt"
    assert "forecast" in forecast.reason


def test_asml_percentage_unit_comes_from_a_printed_row_label():
    filing = document("kpi_m4_asml.html")
    evidence = verify(
        filing,
        row_label="Gross margin (%)",
        column="Q3 2026",
        value=57.5,
        unit="%",
        period="Q3 2026",
    )
    assert evidence.status == "bestaetigt", evidence.reason
    no_marker = parse(filing.html.replace(" (%)", ""))
    assert (
        verify(
            no_marker,
            row_label="Gross margin",
            column="Q3 2026",
            value=57.5,
            unit="%",
            period="Q3 2026",
        ).status
        == "unbestaetigt"
    )


def test_jpm_q4_accepts_quarterly_nii_and_rejects_full_year_figures():
    release = document("kpi_jpm_q4_prose.html")
    quarter = verify(
        release,
        quote="Net interest income was $25.1 billion, up 7%.",
        value=25_100_000_000,
        period="2025-Q4",
    )
    assert quarter.status == "bestaetigt", quarter.reason
    annual = verify(
        release,
        quote="NET INCOME OF $57.0 BILLION",
        value=57_000_000_000,
        period="2025-Q4",
    )
    assert annual.status == "unbestaetigt"
    assert "spanning multiple quarters" in annual.reason

    supplement = document("kpi_jpm_q4_nii.html")
    annual_nii = verify(
        supplement,
        row_label="Net interest income - managed basis",
        column="2025",
        value=95_868_000_000,
        period="2025-Q4",
    )
    assert annual_nii.status == "unbestaetigt"


@pytest.mark.parametrize("duration", ["year ended", "nine months", "twelve months"])
def test_prose_rejects_other_non_quarterly_periods(duration):
    source = parse(f"<p>For the {duration} December 31, revenue was $2 billion.</p>")
    evidence = verify(source, quote="revenue was $2 billion", value=2e9, period="2025-Q4")
    assert evidence.status == "unbestaetigt"
    assert "spanning multiple quarters" in evidence.reason


def test_preceding_rows_keeps_shared_whitespace_offset():
    nvda = document("nvda_ex991.htm")
    header, following = next(
        (first, second)
        for first, second in zip(nvda.rows, nvda.rows[1:], strict=False)
        if first.mark == "NVIDIA CORPORATION"
        and second.mark == "RECONCILIATION OF GAAP TO NON-GAAP FINANCIAL MEASURES"
        and first.table == second.table
        and first.end == second.start + 1
    )
    assert header in nvda.preceding_rows(following)


def test_nflx_q4_results_layout():
    document = parse(
        """
        <table>
        <tr><td>(in millions except per share data)</td><td colspan="2">Q4'24</td>
        <td colspan="2">Q4'25</td><td colspan="2">Q1'26 Forecast</td></tr>
        <tr><td>Operating Margin</td><td>22.2</td><td>%</td>
        <td>24.5</td><td>%</td><td>32.1</td><td>%</td></tr>
        <tr><td>Unmarked Rate</td><td>22.2</td><td>%</td>
        <td>24.5</td><td></td><td>32.1</td><td>%</td></tr>
        <tr><td colspan="7">"""
        + "supplemental note " * 40
        + """</td></tr>
        <tr><td>Free Cash Flow</td><td>$</td><td>1,378</td><td>$</td><td>1,872</td></tr>
        </table>
        <div>Q4 Results and Forecast</div>
        <div>Q4 revenue grew 18% year over year
        (+17% on a foreign exchange (F/X) neutral basis).</div>
        <div>Our forecast is that revenue will grow 12%.</div>
        <table>
        <tr><td>(in millions)</td><td>Q4'25</td></tr>
        <tr><td colspan="2">EMEA:</td></tr>
        <tr><td>Revenue</td><td>3,873</td></tr>
        </table>
        <table>
        <tr><td>(in thousands)</td><td>Q4'25</td></tr>
        <tr><td>LATAM</td><td>1,417,939</td></tr>
        </table>
        """
    )
    for row, value, unit, column, status in [
        ("Operating Margin", 24.5, "%", "Q4'25", CONFIRMED),
        ("Unmarked Rate", 24.5, "%", "Q4'25", UNCONFIRMED),
        ("Operating Margin", 32.1, "%", "Q1'26 Forecast", UNCONFIRMED),
        ("Free Cash Flow", 1_872_000_000, "USD", "Q4'25", CONFIRMED),
        ("EMEA: Revenue", 3_873_000_000, "USD", "Q4'25", CONFIRMED),
        ("EMEA: Revenue", 1_417_939_000, "USD", "Q4'25", UNCONFIRMED),
    ]:
        result = verify(
            document,
            row_label=row,
            value=value,
            unit=unit,
            column=column,
            period="2025-Q4",
            quote="LATAM | 1,417,939",
        )
        assert result.status == status, (row, result)
    assert (
        verify(
            document,
            quote=(
                "Q4 revenue grew 18% year over year "
                "(+17% on a foreign exchange (F/X) neutral basis)"
            ),
            value=17,
            unit="%",
            period="2025-Q4",
        ).status
        == CONFIRMED
    )
    assert (
        verify(
            document,
            quote="revenue will grow 12%",
            value=12,
            unit="%",
            period="2025-Q4",
        ).status
        == UNCONFIRMED
    )


def test_table_cannot_inherit_another_tables_scale_or_section():
    document = parse(
        "<table><tr><td>(in millions)</td><td>Q4'25</td></tr>"
        "<tr><td>EMEA:</td></tr><tr><td>Memberships</td><td>5</td></tr>"
        "<tr><td>LATAM</td></tr><tr><td>Revenue</td><td>10</td></tr></table>"
        "<table><tr><td>Metric</td><td>Q4'25</td></tr>"
        "<tr><td>Other Metric</td><td>10</td></tr></table>"
    )
    options = {"column": "Q4'25", "period": "2025-Q4"}
    assert verify(document, row_label="EMEA: Revenue", value=10e6, **options).status == UNCONFIRMED
    assert verify(document, row_label="Other Metric", value=10e6, **options).status == UNCONFIRMED
    assert verify(document, row_label="Other Metric", value=10, **options).status == CONFIRMED


@pytest.mark.parametrize(
    ("name", "value", "status"),
    [
        ("UCAN: Revenue", 12_051_000_000, UNCONFIRMED),
        ("UCAN: Revenue", 5_339_000_000, CONFIRMED),
        ("Revenue", 12_051_000_000, CONFIRMED),
    ],
)
def test_netflix_q425_revenue_is_scoped_to_the_requested_region(name, value, status):
    evidence = verify(
        document("nflx_ex991_q425_excerpt.htm"),
        kpi_name=name,
        row_label="Revenue",
        value=value,
        period="2025-Q4",
        column="Q4'25",
    )
    assert evidence.status == status, evidence.reason


def test_netflix_q425_regional_quote_requires_the_region_in_the_sentence():
    evidence = verify(
        document("nflx_ex991_q425_excerpt.htm"),
        kpi_name="UCAN: Revenue",
        quote="Q4 revenue grew 18% year over year",
        value=18,
        unit="%",
        period="2025-Q4",
    )
    assert evidence.status == UNCONFIRMED
    assert "ucan" in evidence.reason


@pytest.mark.parametrize(
    ("heading", "label", "status"),
    [
        ("", "Revenue", UNCONFIRMED),
        ("Data Center", "Revenue", CONFIRMED),
        ("", "Data Center Revenue", CONFIRMED),
    ],
)
def test_kpi_qualifiers_must_be_in_the_row_or_its_table(heading, label, status):
    source = parse(
        "<table><tr><td>Data Center</td></tr></table>"
        f"<table><tr><td>{heading}</td><td>Q4'25</td></tr>"
        f"<tr><td>{label}</td><td>42</td></tr></table>"
    )
    evidence = verify(
        source,
        kpi_name="Data Center Revenue",
        row_label=label,
        value=42,
        period="2025-Q4",
        column="Q4'25",
    )
    assert evidence.status == status, evidence.reason


def test_quote_qualifier_must_be_in_the_sentence_with_the_value():
    quote = "UCAN membership increased. Revenue was $12.05 billion"
    evidence = verify(
        parse(f"<p>{quote}.</p>"),
        kpi_name="UCAN: Revenue",
        quote=quote,
        value=12_050_000_000,
        period="2025-Q4",
    )
    assert evidence.status == UNCONFIRMED
    assert "ucan" in evidence.reason


@pytest.mark.parametrize(
    ("name", "row", "column", "value", "unit", "status"),
    [
        ("APAC: Revenue", "Revenue", "", 1_421_000_000, "USD", CONFIRMED),
        ("APAC: Revenue", "Revenue", "", 1_212_000_000, "USD", UNCONFIRMED),
        ("APAC: F/X Neutral Y/Y Growth", "F/X Neutral Y/Y Growth", "", 19, "%", CONFIRMED),
        ("LATAM: F/X Neutral Y/Y Growth", "LATAM", "Constant Currency Change", 20, "%", CONFIRMED),
        ("LATAM: F/X Neutral Y/Y Growth", "LATAM", "Reported Change", 15, "%", UNCONFIRMED),
        (
            "LATAM: F/X Neutral Y/Y Growth",
            "LATAM",
            "Constant Currency Change",
            15,
            "%",
            UNCONFIRMED,
        ),
    ],
)
def test_netflix_q425_column_evidence(name, row, column, value, unit, status):
    evidence = verify(
        document("nflx_ex991_q425_excerpt.htm"),
        kpi_name=name,
        row_label=row,
        column=column,
        value=value,
        unit=unit,
        period="Q4'25",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("name", "value", "status"),
    [
        ("F/X Neutral Y/Y Growth", 17, CONFIRMED),
        ("F/X Neutral Y/Y Growth", 18, UNCONFIRMED),
        ("Y/Y Growth", 18, CONFIRMED),
    ],
)
def test_netflix_q425_prose_growth_basis(name, value, status):
    evidence = verify(
        document("nflx_ex991_q425_excerpt.htm"),
        kpi_name=name,
        quote="Q4 revenue grew 18% year over year (+17% on foreign exchange (F/X) neutral basis)",
        value=value,
        unit="%",
        period="Q4'25",
    )
    assert evidence.status == status, evidence.reason


def test_acronym_matches_initials_in_the_row_label():
    source = parse(
        "<table><tr><td>In millions</td><td>Q4'25</td></tr>"
        "<tr><td>Monthly Active Platform Consumers</td><td>202</td></tr>"
        "<tr><td>Daily Active Users</td><td>123</td></tr></table>"
    )
    for acronym, label, value in [
        ("MAPCs", "Monthly Active Platform Consumers", 202_000_000),
        ("DAU", "Daily Active Users", 123_000_000),
    ]:
        evidence = verify(source, kpi_name=acronym, row_label=label, value=value, period="Q4'25")
        assert evidence.status == CONFIRMED, evidence.reason


@pytest.mark.parametrize("headers", [("Q3'25", "Q4'24"), ("Q4'25", "Q4'25")])
def test_missing_column_requires_one_period_header(headers):
    source = parse(
        f"<table><tr><td>Metric</td><td>{headers[0]}</td><td>{headers[1]}</td></tr>"
        "<tr><td>Revenue</td><td>10</td><td>20</td></tr></table>"
    )
    evidence = verify(source, row_label="Revenue", value=10, period="Q4'25")
    assert evidence.status == UNCONFIRMED
    assert "does not identify a column" in evidence.reason


def test_short_label_may_omit_generic_words_but_not_the_segment():
    document = parse(
        "<table><tr><td>(in millions)</td><td>Q3 2026</td></tr>"
        "<tr><td>Prevnar family(c)</td><td>1,564</td></tr>"
        "<tr><td>Revenue</td><td>17,000</td></tr></table>"
        "<table><tr><td>(in millions)</td><td>Q3 2026</td></tr>"
        "<tr><td>Data Center</td></tr><tr><td>Revenue</td><td>9,000</td></tr></table>"
    )
    options = {"column": "Q3 2026", "period": "2026-Q3"}
    assert (
        verify(
            document,
            kpi_name="Prevnar Family Worldwide Revenue",
            row_label="Prevnar family(c)",
            value=1564e6,
            **options,
        ).status
        == CONFIRMED
    )
    consolidated = verify(
        document, kpi_name="Data Center Revenue", row_label="Revenue", value=17e9, **options
    )
    assert consolidated.status == UNCONFIRMED


def test_abbreviated_label_and_glued_footnote_cover_the_kpi_words():
    document = parse(
        "<table><tr><td></td><td>Q2 FY27</td></tr>"
        "<tr><td>Comp sales (ex. fuel)2</td><td>2.6%</td></tr></table>"
        "<p>Basel III common equity Tier 1 capital3 of $303 billion, "
        "Standardized ratio3 of 14.1%.</p>"
    )
    assert (
        verify(
            document,
            kpi_name="Comparable Sales Excluding Fuel",
            row_label="Comp sales (ex. fuel)2",
            value=2.6,
            unit="%",
            column="Q2 FY27",
            period="Q2 FY27",
        ).status
        == CONFIRMED
    )
    assert (
        verify(
            document,
            kpi_name="Standardized CET1 Capital Ratio",
            quote="Standardized ratio3 of 14.1%",
            value=14.1,
            unit="%",
            period="2026-Q2",
        ).status
        == CONFIRMED
    )


def test_section_prefixed_row_for_plain_kpi_must_not_take_another_sections_row():
    document = parse(
        "<table><tr><td>(in millions)</td><td>Second Quarter 2026</td></tr>"
        "<tr><td>Segment Sales</td></tr><tr><td>Total Sales</td><td>8,238</td></tr></table>"
        "<table><tr><td>(in millions)</td><td>Second Quarter 2026</td></tr>"
        "<tr><td>Construction Industries</td><td>8,346</td></tr></table>"
    )
    options = {
        "kpi_name": "Construction Industries Segment Sales",
        "row_label": "Construction Industries: Total Sales",
        "column": "Second Quarter 2026",
        "period": "2026-Q2",
    }
    assert verify(document, value=8238e6, **options).status == UNCONFIRMED
    assert verify(document, value=8346e6, **options).status == CONFIRMED


@pytest.mark.parametrize(
    ("kpi_name", "label", "value", "status"),
    [
        ("Network Revenue", "Net revenue", 17e9, UNCONFIRMED),
        ("Database Revenue", "Data", 17e9, UNCONFIRMED),
        ("Computing Sales", "Comp sales", 17e9, UNCONFIRMED),
        ("International Revenue", "U.S. revenue", 17e9, UNCONFIRMED),
        ("Adjusted Revenue", "Ad revenue", 17e9, UNCONFIRMED),
        ("Advertising Revenue", "Ad revenue", 17e9, CONFIRMED),
        ("Net Revenue", "Net revenue", 17e9, CONFIRMED),
        ("Paid Membership", "Paid memberships", 17e9, CONFIRMED),
    ],
)
def test_word_coverage_allows_listed_abbreviations_only(kpi_name, label, value, status):
    document = parse(
        "<table><tr><td>(in millions)</td><td>Q3 2026</td></tr>"
        f"<tr><td>{label}</td><td>17,000</td></tr></table>"
    )
    result = verify(
        document,
        kpi_name=kpi_name,
        row_label=label,
        value=value,
        column="Q3 2026",
        period="2026-Q3",
    )
    assert result.status == status


def test_flat_comparison_table_requires_the_printed_quarter_value_and_scale():
    doc = parse(
        "<p>Nine Months Ended September 30, Three Months Ended September 30, "
        "(IN MILLIONS, except %) (1) 2026 2025 2026 2025 "
        "Monthly users 93 72 93 72 Unique buyers 128 107 94 77 "
        "Total transactions 15,477 10,964 5,656 4,013 Ratio 19.7 % 22.0 % 20.1 % 21.0 %</p>"
    )
    for name, quote, quarter_value, ytd_value in [
        ("Unique buyers", "Unique buyers 128 107 94 77", 94_000_000, 128_000_000),
        (
            "Total transactions",
            "Total transactions 15,477 10,964 5,656 4,013",
            5_656_000_000,
            15_477_000_000,
        ),
    ]:
        for label in (name, ""):
            fields = dict(
                kpi_name=name,
                quote=quote,
                row_label=label,
                period="2026-Q3",
                period_end="2026-09-30",
                column="2026",
                unit="Anzahl",
            )
            accepted = verify(doc, value=quarter_value, **fields)
            assert accepted.status == CONFIRMED, accepted.reason
            assert doc.text[accepted.quote_start : accepted.quote_end] == quote
            assert verify(doc, value=ytd_value, **fields).status == UNCONFIRMED
            assert verify(doc, value=quarter_value / 1e6, **fields).status == UNCONFIRMED
            assert (
                verify(doc, value=quarter_value, **(fields | {"column": "2025"})).status
                == UNCONFIRMED
            )
            assert (
                verify(doc, value=quarter_value, **(fields | {"period_end": "2026-06-30"})).status
                == UNCONFIRMED
            )
    assert (
        verify(
            doc,
            kpi_name="Repeat buyers",
            row_label="Unique buyers",
            quote="Unique buyers 128 107 94 77",
            period="2026-Q3",
            period_end="2026-09-30",
            column="2026",
            value=94_000_000,
        ).status
        == UNCONFIRMED
    )
    assert (
        verify(
            doc,
            kpi_name="Unique buyers",
            row_label="Unique buyers",
            quote="Unique buyers 128 107 94 77 invented",
            period="2026-Q3",
            period_end="2026-09-30",
            column="2026",
            value=94_000_000,
        ).status
        == UNCONFIRMED
    )


@pytest.mark.parametrize(
    ("expected_unit", "status"),
    [("Anzahl", UNCONFIRMED), ("USD", UNCONFIRMED), ("%", CONFIRMED), (None, CONFIRMED)],
)
def test_percentage_requires_a_compatible_kpi_list_unit(expected_unit, status):
    source = document("k4_meli_2024_q4_units.html")
    evidence = verify(
        source,
        kpi_name="Items sold",
        quote="Items sold grew 18% YoY in Q4'24",
        value=18,
        unit="%",
        expected_unit=expected_unit,
        period="2024-Q4",
    )
    assert evidence.status == status
    assert source.text[evidence.quote_start : evidence.quote_end] == (
        "Items sold grew 18% YoY in Q4'24"
    )


def test_lower_yoy_is_not_positive_growth():
    evidence = verify(
        document("k4_meli_2026_q3_direction.html"),
        kpi_name="Brazil cost per shipment growth local currency",
        quote="In Brazil, our cost per shipment in Q3'26 was 5% lower YoY in local currency",
        value=5,
        unit="%",
        period="2026-Q3",
    )
    assert evidence.status == UNCONFIRMED


def test_growth_does_not_take_metric_words_from_another_independent_clause():
    source = document("k4_meli_2026_q1_prose_scope.html")
    evidence = verify(
        source,
        kpi_name="Credit portfolio growth",
        quote="grow the portfolio by 104% YoY to $6.6bn in Q1'26",
        value=104,
        unit="%",
        period="2026-Q1",
    )
    assert evidence.status == UNCONFIRMED
    assert "credit" in evidence.reason


@pytest.mark.parametrize(
    ("name", "quote", "row", "column", "value", "status"),
    [
        (
            "Argentina GMV growth USD",
            "",
            "Gross merchandise volume: Argentina",
            "Q4'24",
            -5,
            CONFIRMED,
        ),
        (
            "Argentina GMV growth USD",
            "",
            "Gross merchandise volume: Argentina",
            "Q3'24",
            4,
            UNCONFIRMED,
        ),
        (
            "Argentina GMV growth USD",
            "",
            "Gross merchandise volume: Argentina",
            "Q4'24",
            141,
            UNCONFIRMED,
        ),
        (
            "Mexico net revenues growth USD",
            "Mexico 51 % 59 % 66 % 44 % 43 %",
            "",
            "",
            43,
            CONFIRMED,
        ),
        (
            "Mexico net revenues growth FX-neutral",
            "Mexico 51 % 59 % 66 % 44 % 43 %",
            "",
            "Q4'24",
            43,
            UNCONFIRMED,
        ),
        (
            "Mexico net revenues growth FX-neutral",
            "",
            "Gross merchandise volume: Mexico",
            "Q4'24",
            28,
            UNCONFIRMED,
        ),
        (
            "Mexico net revenues growth FX-neutral",
            "",
            "Consolidated net revenues and financial income: Mexico",
            "Q4'24",
            64,
            CONFIRMED,
        ),
    ],
)
def test_flat_yoy_growth_keeps_metric_currency_and_quarter(name, quote, row, column, value, status):
    source = document("k4_meli_2024_q4_growth.html")
    evidence = verify(
        source,
        kpi_name=name,
        quote=quote,
        row_label=row,
        column=column,
        value=value,
        unit="%",
        period="2024-Q4",
    )
    assert evidence.status == status, evidence.reason
    if status == CONFIRMED:
        assert source.text[evidence.quote_start : evidence.quote_end].startswith(
            row.partition(": ")[2] or "Mexico"
        )


@pytest.mark.parametrize(
    ("name", "quote", "row", "column", "value", "status"),
    [
        (
            "Income from operations FX-neutral",
            "",
            "FX Neutral Measures: Income from operations",
            "2026",
            694_000_000,
            CONFIRMED,
        ),
        (
            "Income from operations FX-neutral",
            "Income from operations $ 676 $ 724 (6.5) % $ 694 $ 724 (4.0) %",
            "",
            "",
            694_000_000,
            CONFIRMED,
        ),
        (
            "Income from operations FX-neutral",
            "",
            "FX Neutral Measures: Income from operations",
            "2026",
            676_000_000,
            UNCONFIRMED,
        ),
        (
            "Income from operations FX-neutral",
            "",
            "FX Neutral Measures: Income from operations",
            "2025",
            724_000_000,
            UNCONFIRMED,
        ),
        (
            "Income from operations FX-neutral",
            "",
            "FX Neutral Measures: Income from operations",
            "As reported",
            676_000_000,
            UNCONFIRMED,
        ),
        (
            "Net revenues and financial income FX-neutral",
            "",
            "FX Neutral Measures: Income from operations",
            "2026",
            694_000_000,
            UNCONFIRMED,
        ),
    ],
)
def test_flat_adjusted_amount_checks_the_currency_basis_and_quarter(
    name, quote, row, column, value, status
):
    source = document("k4_meli_2026_q3_fx_amounts.html")
    evidence = verify(
        source,
        kpi_name=name,
        quote=quote,
        row_label=row,
        column=column,
        value=value,
        unit="USD",
        period="2026-Q3",
        period_end="2026-09-30",
    )
    assert evidence.status == status, evidence.reason
    if status == CONFIRMED:
        assert source.text[evidence.quote_start : evidence.quote_end].startswith(
            "Income from operations"
        )


@pytest.mark.parametrize(
    ("quote", "row", "value", "status"),
    [
        (
            "Capital expenditures $ 543 $ 332 $ 287 $ 184",
            "Capital expenditures",
            287_000_000,
            CONFIRMED,
        ),
        ("", "Capital expenditures", 287_000_000, CONFIRMED),
        ("", "Capital expenditures", 543_000_000, UNCONFIRMED),
        ("", "Capital expenditures", 184_000_000, UNCONFIRMED),
        ("Capital expenditures $ 543 $ 332 $ 287", "", 287_000_000, UNCONFIRMED),
    ],
)
def test_flat_comparison_can_use_a_unique_printed_row(quote, row, value, status):
    source = document("k4_meli_2025_q2_comparison.html")
    evidence = verify(
        source,
        kpi_name="Capital expenditures",
        quote=quote,
        row_label=row,
        value=value,
        unit="USD",
        period="2025-Q2",
        period_end="2025-06-30",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("value", "period", "status"),
    [
        (4_640_000_000, "2026-Q1", CONFIRMED),
        (3_344_000_000, "2026-Q1", UNCONFIRMED),
        (4_640_000_000, "2026-Q2", UNCONFIRMED),
    ],
)
def test_flat_quarter_only_table_requires_its_header_date(value, period, status):
    evidence = verify(
        document("k4_meli_2026_q1_comparison.html"),
        kpi_name="Total payment transactions",
        row_label="Total payment transactions",
        value=value,
        unit="Anzahl",
        period=period,
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("name", "quote", "value", "status"),
    [
        ("Adjusted EBITDA", "Adjusted EBITDA $ 982 $ 933", 982_000_000, CONFIRMED),
        ("Adjusted EBITDA", "Adjusted EBITDA $ 982 $ 933", 933_000_000, UNCONFIRMED),
        ("Adjusted EBITDA", "Adjusted EBITDA $ 933", 933_000_000, UNCONFIRMED),
        ("Adjusted EBITDA", "$ 933", 933_000_000, UNCONFIRMED),
        ("Adjusted EBITDA", "$ 982 $ 933", 933_000_000, UNCONFIRMED),
        (
            "Adjusted EBITDA",
            "Income tax expense 153 215 Adjusted EBITDA $ 982 $ 933",
            933_000_000,
            UNCONFIRMED,
        ),
        ("Net income", "Net income $ 448 $ 421", 421_000_000, UNCONFIRMED),
        ("Income tax expense", "Income tax expense 153 215", 215_000_000, UNCONFIRMED),
    ],
)
def test_flat_quarter_with_scale_after_years(name, quote, value, status):
    evidence = verify(
        document("k6_meli_2026_q3_ebitda_comparison.html"),
        kpi_name=name,
        quote=quote,
        value=value,
        unit="USD",
        period="2026-Q3",
        period_end="2026-09-30",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize("quote", ["Net debt $ 8,028 $ 4,682", "$ 4,682"])
def test_undecoded_flat_balance_comparison_cannot_pass_as_prose(quote):
    source = parse("""
        <p>September 30, 2026 December (In millions) Net debt $ 8,028 $ 4,682</p>
    """)
    evidence = verify(
        source,
        kpi_name="Net debt",
        quote=quote,
        value=4_682_000_000,
        unit="USD",
        period="2026-Q3",
        period_end="2026-09-30",
    )
    assert evidence.status == UNCONFIRMED


@pytest.mark.parametrize(
    ("name", "unit", "values"),
    [
        ("Unique active buyers", "Anzahl", (94_000_000, 77_000_000, 128_000_000)),
        ("Number of items sold", "Anzahl", (867_000_000, 635_000_000, 2_384_000_000)),
        (
            "Acquiring total payment volume",
            "USD",
            (68_279_000_000, 47_712_000_000, 188_351_000_000),
        ),
        ("Total payment transactions", "Anzahl", (5_656_000_000, 4_013_000_000, 15_477_000_000)),
        ("NIMAL", "%", (20.1, 21.0, 19.7)),
    ],
)
def test_flat_quarter_combines_duration_and_year_in_reported_column(name, unit, values):
    source = document("k6_meli_2026_q3_operating_metrics.html")
    label = name.replace("Number of items sold", "Number items sold")
    for value, status in zip(values, (CONFIRMED, UNCONFIRMED, UNCONFIRMED), strict=True):
        evidence = verify(
            source,
            kpi_name=name,
            row_label=label,
            value=value,
            unit=unit,
            period="2026-Q3",
            period_end="2026-09-30",
            column="Three Months Ended September 30, 2026",
        )
        assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    "column",
    [
        "Nine Months Ended September 30, 2026",
        "Three Months Ended September 30, 2025",
        "Three Months Ended June 30, 2026",
    ],
)
def test_flat_quarter_rejects_another_combined_column(column):
    evidence = verify(
        document("k6_meli_2026_q3_operating_metrics.html"),
        kpi_name="Unique active buyers",
        row_label="Unique active buyers",
        value=94_000_000,
        unit="Anzahl",
        period="2026-Q3",
        period_end="2026-09-30",
        column=column,
    )
    assert evidence.status == UNCONFIRMED


@pytest.mark.parametrize(
    ("name", "unit", "figures"),
    [
        ("Unique active buyers", "Anzahl", (117, 90, 89, 71)),
        ("Number of items sold", "Anzahl", (1517, 1042, 795, 550)),
        ("Acquiring total payment volume", "USD", (120072, 84682, 64079, 44365)),
        ("Total payment transactions", "Anzahl", (9821, 6951, 5181, 3607)),
    ],
)
def test_flat_quarter_accepts_duration_and_year_separated_by_pipe(name, unit, figures):
    source = document("k10_meli_2026_q2_operating_metrics_ex991.html")
    kwargs = dict(
        kpi_name=name, row_label=name, unit=unit, period="2026-Q2", period_end="2026-06-30"
    )
    column = "Three Months Ended June 30 | 2026"
    evidence = verify(source, column=column, value=figures[2] * 1_000_000, **kwargs)
    assert evidence.status == CONFIRMED, evidence.reason
    expected_quote = f"{name} " + " ".join(f"{figure:,}" for figure in figures)
    assert source.text[evidence.quote_start : evidence.quote_end] == expected_quote
    for wrong in (figures[0], figures[1], figures[3]):
        assert (
            verify(source, column=column, value=wrong * 1_000_000, **kwargs).status == UNCONFIRMED
        )
    for wrong_column in (
        "Six Months Ended June 30 | 2026",
        "Three Months Ended September 30 | 2026",
        "Three Months Ended June 30 | 2025",
        "Worldwide | 2026",
        "United States | 2026",
        "Fintech | 2026",
    ):
        wrong = verify(source, column=wrong_column, value=figures[2] * 1_000_000, **kwargs)
        assert wrong.status == UNCONFIRMED


@pytest.mark.parametrize(
    ("name", "value", "status"),
    [
        ("GMV growth (YoY, USD)", 38, CONFIRMED),
        ("GMV growth (YoY, USD)", 33, UNCONFIRMED),
        ("GMV growth (YoY, FX-neutral)", 33, CONFIRMED),
        ("GMV growth (YoY, FX-neutral)", 38, UNCONFIRMED),
    ],
)
def test_rate_basis_follows_its_own_percentage(name, value, status):
    quote = "GMV grew 38% YoY in USD and 33% YoY on an FX-neutral basis."
    evidence = verify(
        parse(f"<p>{quote}</p>"),
        kpi_name=name,
        quote=quote,
        value=value,
        unit="%",
        period="2026-Q3",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(("value", "status"), [(21, CONFIRMED), (40, UNCONFIRMED)])
def test_named_scope_follows_its_own_percentage(value, status):
    quote = "Brazil GMV grew 40% YoY and Mexico GMV grew 21% YoY."
    evidence = verify(
        parse(f"<p>{quote}</p>"),
        kpi_name="Mexico: GMV growth (YoY)",
        quote=quote,
        value=value,
        unit="%",
        period="2026-Q3",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("name", "value", "status"),
    [
        ("Mexico: Gross merchandise volume growth (YoY, USD)", 11, CONFIRMED),
        ("Mexico: Gross merchandise volume growth (YoY, USD)", 28, UNCONFIRMED),
        ("Mexico: Gross merchandise volume growth (YoY, FX-neutral)", 28, CONFIRMED),
        ("Mexico: Gross merchandise volume growth (YoY, FX-neutral)", 11, UNCONFIRMED),
        ("Brazil: Gross merchandise volume growth (YoY, USD)", 11, UNCONFIRMED),
    ],
)
def test_scoped_proposal_name_preserves_country_and_rate_basis(name, value, status):
    evidence = verify(
        document("k4_meli_2024_q4_growth.html"),
        kpi_name=name,
        row_label="Gross merchandise volume: Mexico",
        value=value,
        unit="%",
        period="2024-Q4",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("name", "column", "value", "status"),
    [
        ("Sales growth (YoY, USD)", "Q3'26", 38, CONFIRMED),
        ("Sales growth (YoY, USD)", "Q3'26", 33, UNCONFIRMED),
        ("Sales growth (YoY, FX-neutral)", "Q3'26", 33, CONFIRMED),
        ("Sales growth (YoY, FX-neutral)", "Q3'26", 38, UNCONFIRMED),
    ],
)
def test_rate_basis_belongs_to_the_matching_table_cell(name, column, value, status):
    source = parse("""
        <table>
          <tr><th></th><th>YoY in USD</th><th>YoY FX-neutral</th></tr>
          <tr><th></th><th>Q3'26</th><th>Q3'26</th></tr>
          <tr><th>Sales growth</th><td>38%</td><td>33%</td></tr>
        </table>
    """)
    evidence = verify(
        source,
        kpi_name=name,
        row_label="Sales growth",
        column=column,
        value=value,
        unit="%",
        period="2026-Q3",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("name", "row", "quote", "value", "status"),
    [
        (
            "Mexico: Gross merchandise volume growth (YoY, FX-neutral)",
            "FX-neutral: Mexico",
            "Mexico 34 % 35 % 28 % 26 % 21 %",
            21,
            CONFIRMED,
        ),
        (
            "Mexico: Gross merchandise volume growth (YoY, FX-neutral)",
            "FX-neutral: Mexico",
            "Mexico 36 % 49 % 48 % 42 % 31 %",
            31,
            UNCONFIRMED,
        ),
        (
            "Brazil: Gross merchandise volume growth (YoY, FX-neutral)",
            "FX-neutral: Mexico",
            "Mexico 34 % 35 % 28 % 26 % 21 %",
            21,
            UNCONFIRMED,
        ),
        (
            "Mexico: Consolidated net revenues financial income growth (YoY, FX-neutral)",
            "FX-neutral: Mexico",
            "Mexico 34 % 35 % 28 % 26 % 21 %",
            21,
            UNCONFIRMED,
        ),
        (
            "Mexico: Consolidated net revenues financial income growth (YoY, FX-neutral)",
            "FX-neutral: Mexico",
            "Mexico 42 % 41 % 39 % 38 % 36 %",
            36,
            CONFIRMED,
        ),
        (
            "Mexico: Consolidated net revenues financial income growth (YoY, FX-neutral)",
            "USD: Mexico",
            "Mexico 42 % 41 % 39 % 38 % 36 %",
            36,
            UNCONFIRMED,
        ),
        (
            "Acquiring Total Payment Volume Growth (YoY, USD)",
            "Total payment volume: TPV Acquiring",
            "",
            43,
            CONFIRMED,
        ),
        (
            "Acquiring Total Payment Volume Growth (YoY, USD)",
            "Total payment volume: TPV Acquiring",
            "",
            53,
            UNCONFIRMED,
        ),
        (
            "Acquiring Total Payment Volume Growth (YoY, USD)",
            "Total payment volume: TPV Acquiring",
            "",
            40,
            UNCONFIRMED,
        ),
    ],
)
def test_flat_growth_connects_a_scoped_row_to_its_printed_basis(name, row, quote, value, status):
    evidence = verify(
        document("k6_meli_2026_q3_growth_sections.html"),
        kpi_name=name,
        row_label=row,
        quote=quote,
        value=value,
        unit="%",
        period="2026-Q3",
        column="Q3'26",
    )
    assert evidence.status == status, evidence.reason


def test_rounded_meli_gmv_needs_the_precise_quarterly_amount():
    source = document("k7_meli_2026_q3_rounded_gmv.html")
    evidence = verify(
        source,
        kpi_name="Gross merchandise volume",
        quote="Gross Merchandise Volume of $23 billion, up 38% YoY and 33% FX-neutral",
        value=23e9,
        unit="USD",
        period="2026-Q3",
        period_end="2026-09-30",
    )
    assert evidence.status == UNCONFIRMED
    assert evidence.reason == "Rounded, with a more precise value in the document"
    assert (
        verify(
            source,
            kpi_name="Gross merchandise volume",
            row_label="Gross merchandise volume",
            value=22_818_000_000,
            unit="USD",
            period="2026-Q3",
            period_end="2026-09-30",
            column="Three Months Ended September 30, 2026",
        ).status
        == CONFIRMED
    )


@pytest.mark.parametrize(
    ("other_evidence", "status"),
    [
        ("", CONFIRMED),
        ("<p>Q3'26 bookings were $22.818 billion.</p>", CONFIRMED),
        ("<p>Q3'26 deferred revenue was $22.818 billion.</p>", CONFIRMED),
        ("<p>Q2'26 revenue was $22.818 billion.</p>", CONFIRMED),
        ("<p>Q3'26 revenue was $22.818 billion.</p>", UNCONFIRMED),
        ("<p>Q3'26 revenue was forecast at $22.818 billion.</p>", CONFIRMED),
        ("<p>Q3'26 revenue is expected to be $22.818 billion.</p>", CONFIRMED),
        ("<p>Q3'26 revenue was €22.818 billion.</p>", CONFIRMED),
        (
            "<table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
            "<tr><td>Revenue</td><td>22,818</td></tr></table>",
            UNCONFIRMED,
        ),
        (
            "<table><tr><th>In millions</th><th>Q2'26</th></tr>"
            "<tr><td>Revenue</td><td>22,818</td></tr></table>",
            CONFIRMED,
        ),
        (
            "<table><tr><th>In millions</th><th>Q3'26</th></tr>"
            "<tr><td>Revenue</td><td>€22,818</td></tr></table>",
            CONFIRMED,
        ),
        (
            "<table><tr><th>In millions</th><th>Q3'26</th></tr>"
            "<tr><td>Deferred Revenue</td><td>22,818</td></tr></table>",
            CONFIRMED,
        ),
    ],
)
def test_rounded_prose_checks_metric_and_period_of_precise_evidence(other_evidence, status):
    quote = "Q3'26 revenue was $23 billion"
    evidence = verify(
        parse(f"<p>{quote}.</p>{other_evidence}"),
        kpi_name="Revenue",
        quote=quote,
        value=23e9,
        unit="USD",
        period="2026-Q3",
    )
    assert evidence.status == status, evidence.reason


def test_rounded_rate_is_unconfirmed_if_the_table_has_a_precise_rate():
    quote = "Q3'26 operating margin was 23%"
    evidence = verify(
        parse(
            f"<p>{quote}.</p>"
            "<table><tr><th></th><th>Q3'26</th></tr>"
            "<tr><td>Operating margin</td><td>22.8%</td></tr></table>"
        ),
        kpi_name="Operating Margin",
        quote=quote,
        value=23,
        unit="%",
        period="2026-Q3",
    )
    assert evidence.status == UNCONFIRMED
    assert evidence.reason == "Rounded, with a more precise value in the document"


@pytest.mark.parametrize(
    ("quarter", "quote", "adjusted", "reported"),
    [
        (
            2,
            "Q2 revenue grew 13% year over year (+12% on a foreign exchange (F/X) neutral basis)",
            12,
            13,
        ),
        (3, "Q3 revenue grew 12% year over year (11% on a F/X neutral basis1)", 11, 12),
    ],
)
def test_nflx_2026_reported_and_fx_neutral_growth_in_earnings_highlights(
    quarter, quote, adjusted, reported
):
    source = document(f"k7_nflx_2026_q{quarter}_growth.htm")
    for value, status in [(adjusted, CONFIRMED), (reported, UNCONFIRMED)]:
        evidence = verify(
            source,
            kpi_name="F/X Neutral Y/Y Growth",
            quote=quote,
            value=value,
            unit="%",
            period=f"2026-Q{quarter}",
        )
        assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("kpi_name", "quote", "value", "status"),
    [
        (
            "Subscription monthly active users",
            "Subscriptions reached 18mn MAUs in Q3'26.",
            18_000_000,
            CONFIRMED,
        ),
        (
            "Subscription monthly active users",
            "Subscriptions reached 18mn MAUs in Q3'26.",
            19_000_000,
            UNCONFIRMED,
        ),
        (
            "Enterprise monthly active users",
            "Subscriptions reached 18mn MAUs in Q3'26.",
            18_000_000,
            UNCONFIRMED,
        ),
        (
            "Subscription weekly active users",
            "Subscriptions reached 18mn MAUs in Q3'26.",
            18_000_000,
            UNCONFIRMED,
        ),
    ],
)
def test_monthly_active_users_abbreviation_preserves_metric_scope(kpi_name, quote, value, status):
    evidence = verify(
        parse(f"<p>{quote}</p>"),
        kpi_name=kpi_name,
        quote=quote,
        value=value,
        period="2026-Q3",
    )
    assert evidence.status == status, evidence.reason


@pytest.mark.parametrize(
    ("extra_table", "value", "xbrl", "expected"),
    [
        ("", 23_000_000_000, None, 22_818_000_000),
        ("", 23_100_000_000, None, None),
        ("", 23_000_000_000, 23_000_000_000, None),
        (
            "<table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
            "<tr><td>Gross merchandise volume</td><td>23,100</td></tr></table>",
            23_000_000_000,
            None,
            None,
        ),
        (
            "<table><tr><th>EUR in millions</th><th>Q3'26</th></tr>"
            "<tr><td>Gross merchandise volume</td><td>23,100</td></tr></table>",
            23_000_000_000,
            None,
            22_818_000_000,
        ),
        (
            "<table><tr><th>USD in millions</th><th>Q2'26</th></tr>"
            "<tr><td>Gross merchandise volume</td><td>23,100</td></tr></table>"
            "<table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
            "<tr><td>Acquiring gross merchandise volume</td><td>23,100</td></tr></table>",
            23_000_000_000,
            None,
            22_818_000_000,
        ),
        (
            "<p>EUR in millions</p><table><tr><th></th><th>Q3'26</th></tr>"
            "<tr><td>Gross merchandise volume</td><td>23,100</td></tr></table>",
            23_000_000_000,
            None,
            22_818_000_000,
        ),
        (
            "<p>Quarterly guidance:</p><table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
            "<tr><td>Gross merchandise volume</td><td>23,100</td></tr></table>",
            23_000_000_000,
            None,
            22_818_000_000,
        ),
    ],
)
def test_resolve_rounded_amount_with_unique_quarterly_table_value(
    extra_table, value, xbrl, expected
):
    quote = "Q3'26 gross merchandise volume was $23 billion."
    source = parse(
        f"<p>{quote}</p>"
        "<table><tr><th>USD in millions</th><th>Q3'26</th></tr>"
        "<tr><td>Gross merchandise volume</td><td>22,818</td></tr></table>" + extra_table
    )
    evidence = verify(
        source,
        kpi_name="Gross merchandise volume",
        quote=quote,
        value=value,
        unit="USD",
        period="2026-Q3",
        xbrl_value=xbrl,
        resolve_rounded_table=True,
    )
    assert evidence.table_value == expected
    assert evidence.status == (CONFIRMED if expected is not None else UNCONFIRMED)
    if expected is not None:
        assert source.text[evidence.quote_start : evidence.quote_end] == (
            "Gross merchandise volume | 22,818"
        )


def test_resolve_rounded_amount_from_flat_quarterly_table():
    source = document("k7_meli_2026_q3_rounded_gmv.html")
    evidence = verify(
        source,
        kpi_name="Gross merchandise volume",
        quote="Gross Merchandise Volume $23 billion, up 38% YoY and 33% FX-neutral",
        value=23_000_000_000,
        unit="USD",
        period="2026-Q3",
        period_end="2026-09-30",
        resolve_rounded_table=True,
    )
    assert evidence.status == CONFIRMED, evidence.reason
    assert evidence.table_value == 22_818_000_000
    assert source.text[evidence.quote_start : evidence.quote_end] == (
        "Gross merchandise volume 63,694 45,131 22,818 16,543"
    )
