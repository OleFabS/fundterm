from pathlib import Path

from fundterm.kpi.text import fold, parse, table_lines

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_document_keeps_hyphenated_numbers_and_cell_separators():
    html = read("nflx_ex991.htm")
    document = parse(html)
    assert "Revenue | $ | 11,510" in document.text
    assert "Q3'26" in document.text


def test_table_row_with_prior_year_is_one_line():
    lines = table_lines(read("nflx_ex991.htm"))
    revenue = next(line for line in lines if line.startswith("Revenue | $"))
    assert "11,510" in revenue and "12,874" in revenue


def test_negative_in_parentheses_is_preserved():
    document = parse("<table><tr><td>Net income</td><td>(1,234)</td></tr></table>")
    assert document.rows[0].text == "Net income | (1,234)"
    assert "(1,234)" in document.text


def test_unicode_minus_and_nbsp_are_folded():
    text = fold("−1,234 — 5")
    assert text == "-1,234 - 5"
    assert len(fold("a​b﻿c")) == len("a​b﻿c")


def test_offsets_map_back_to_the_source_document():
    html = "<p>Revenue was <b>$11,510</b> million.</p><p>Net income 2,547.</p>"
    document = parse(html)
    start = document.text.index("$11,510")
    raw_start, raw_end = document.raw_span(start, start + len("$11,510"))
    assert html[raw_start:raw_end] == "$11,510"
    assert document.text[document.text.index("2,547") :][:5] == "2,547"


def test_surrounding_rows_include_the_column_header():
    document = parse(read("nflx_ex991.htm"))
    row = next(row for row in document.rows if row.text.startswith("Revenue | $"))
    headers = document.header_rows(row)
    assert headers
    assert "Q3'25" in headers[0].text


def test_uber_row_header_holds_the_two_periods():
    document = parse(read("uber_ex991.htm"))
    row = next(row for row in document.rows if row.text.startswith("Trips |"))
    headers = [header.text for header in document.header_rows(row)]
    joined = " ".join(headers)
    assert "2025" in joined and "2026" in joined and "% Change" in joined


def test_script_content_is_not_part_of_the_text():
    document = parse("<p>Visible</p><script>var hidden = 1;</script>")
    assert "hidden" not in document.text
    assert "Visible" in document.text
