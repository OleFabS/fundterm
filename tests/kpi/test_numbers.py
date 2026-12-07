import pytest

from fundterm.kpi.numbers import as_base, matches, numbers, parse_body, scale_from


def one(text: str, start: int = 0):
    found = numbers(text, start=start)
    assert found, text
    return found[0]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("1,234", 1234.0),
        ("49,740", 49740.0),
        ("980.8", 980.8),
        ("1.962,1", 1962.1),
        ("1.234,5", 1234.5),
        ("11.510", 11510.0),
        ("0,45", 0.45),
    ],
)
def test_number_body_formats(body, expected):
    assert parse_body(body) == expected


def test_scale_comes_from_the_nearest_heading():
    text = "Consolidated statements (in millions, except per share data) Revenue 11,510"
    number = one(text)
    assert scale_from(text, number.start) == 1e6
    assert as_base(number) == 11_510_000_000


def test_later_heading_overrides_an_earlier_one():
    text = "Q2 (in millions) Revenue 100 Then (in billions) Revenue 3.5"
    later = numbers(text)[-1]
    assert as_base(later) == 3_500_000_000


def test_parentheses_mean_negative():
    assert one("Net loss (45)").value == -45.0


def test_percent_opening_a_prose_aside_is_positive():
    assert one("revenue grew 16% (17% on a neutral basis)", start=17).value == pytest.approx(0.17)


@pytest.mark.parametrize("text", ["(1,234 | )", "(17 | %)", "(17% | )", "($5 billion)"])
def test_unclosed_table_figure_stays_unread(text):
    assert numbers(text) == []


def test_unicode_minus_means_negative():
    assert one("Change −1,234").value == -1234.0


def test_percent_becomes_a_fraction():
    number = one("Gross margin 57.5%")
    assert number.value == pytest.approx(0.575)
    assert number.unit == "%"


def test_basis_points_keep_their_own_unit():
    number = one("Margin improved 250 bps")
    assert number.unit == "bps"
    assert number.value == 250.0
    assert as_base(number) == 250.0


def test_multiplied_quote_under_millions_heading():
    text = "(in millions) Revenue $ 11,510 and 12,874"
    revenues = numbers(text)
    assert [as_base(number) for number in revenues] == [11_510_000_000, 12_874_000_000]


def test_exact_value_matches_and_a_different_value_does_not():
    text = "(in millions) Revenue $ 3,120"
    number = one(text)
    assert matches(3_120_000_000, number)
    assert not matches(3_210_000_000, number)


def test_rounded_quote_matches_within_its_own_precision():
    text = "ASML reports €11.7 billion total net sales in Q3 2026"
    number = next(item for item in numbers(text) if item.scale == 1e9)
    assert matches(11_662_000_000, number)


def test_a_table_figure_is_compared_at_its_printed_precision():
    """An exact table cell may only be claimed exactly as printed.

    "11,510" under "in millions" shows five digits; 11,550,000,000 is a
    different figure and must not pass a blanket 0.5 % window.
    """
    number = one("(in millions) Revenue 11,510")
    assert matches(11_510_000_000, number)
    assert not matches(11_550_000_000, number)


def test_a_form_type_is_not_a_scale_heading():
    found = numbers("Report on Form 6-K Revenue 1,234")[-1]
    assert as_base(found) == 1234.0


def test_a_time_of_day_is_not_a_scale_heading():
    found = numbers("Conference call at 5:00 p.m. ET Revenue 1,234")[-1]
    assert as_base(found) == 1234.0


def test_a_percent_claim_does_not_match_the_underlying_dollar_figure():
    text = "Gross margin 57.5%"
    number = one(text)
    assert matches(0.575, number)
    assert not matches(57_500_000, number)


def test_thousands_text_does_not_match_a_percentage_claim():
    assert not matches(0.117, one("11,662"))


@pytest.mark.parametrize(
    ("text", "expected", "place"),
    [
        ("Reached 88mn MAUs", 88_000_000, 1_000_000),
        ("Portfolio surpassed $16bn", 16_000_000_000, 1_000_000_000),
        ("Portfolio reached $1.234bn", 1_234_000_000, 1_000_000),
        ("Label 16bns", 16, 1),
        ("Label 16 mn", 16, 1),
    ],
)
def test_attached_financial_scale_abbreviations(text, expected, place):
    figure = one(text)
    assert as_base(figure) == expected
    assert figure.place == place
