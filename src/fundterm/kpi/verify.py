"""The deterministic evidence check (KTD9).

A model's number is trusted only when every step passes:

1. The quote is found in the normalized document text, exactly or with a fuzzy
   comparison of at least 95.
2. The number the model reported appears in that quote, read with the scale from
   its own suffix or the table heading.
3. a table value must sit in the column for the requested quarter.
   A year label requires a quarterly duration heading in the same table.
4. A value with a matching XBRL fact must agree with it within 0.5%.

Any failed step yields "unbestaetigt". Extraction callers can request an exact
table value with its own evidence when the rounded claim stays unconfirmed.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import takewhile

from rapidfuzz import fuzz, process

from fundterm import text as messages
from fundterm.kpi.documents import (
    DURATION,
    PERIOD_END,
    QUARTER_DURATION,
    YEAR,
    dated_end,
    document_period,
    fiscal_quarter,
    quarter_end_of,
    quarterly_year_end,
    weekly_quarter_end,
)
from fundterm.kpi.numbers import (
    OIL_THOUSANDS,
    Number,
    as_base,
    heading_scale,
    matches,
    numbers,
    parse_body,
    printed_place,
)
from fundterm.kpi.text import (
    LABEL_FOOTNOTE,
    ORDINAL_QUARTER,
    ORDINAL_QUARTERS,
    QUARTER_WEEKS,
    WEEK_DURATION,
    Cell,
    Document,
    Row,
    is_header_row,
    is_number_cell,
    normalize_whitespace,
)
from fundterm.kpi.text import (
    PERIOD as PERIOD_LABEL,
)

FUZZY_THRESHOLD = 95
XBRL_TOLERANCE = 0.005
PERIOD = re.compile(r"(?P<year>\d{4})-Q(?P<quarter>[1-4])")
# A header cell names a value column only when it names a period. Counting the
# cells instead would shift every column when a leading unit cell is present or
# when the top-left cell is empty and therefore dropped while reading.
VALUE_COLUMN = PERIOD_LABEL
COMBINED_QUARTER_COLUMN = re.compile(
    rf"(?P<duration>{QUARTER_DURATION.pattern}\s+{PERIOD_END.pattern})"
    r"(?:\s*\|\s*|\s+)"
    rf"(?P<year>{YEAR.pattern})",
    re.IGNORECASE,
)
# A figure the sentence itself marks as another period ("prior-year", "last
# year", "year ago") must not stand in for the current quarter. The marker may
# sit before the number ("prior-year $11.5 billion") or after it ("$11.5
# billion in the prior-year quarter"), so both neighbours are searched.
# "compared to" is left out: it is a direction word and says nothing about
# which side is the current period.
COMPARATIVE = re.compile(
    r"\b(prior|prior-year|prior year|previous|last year|year-ago|year ago|"
    r"a year earlier|earlier quarter)\b",
    re.IGNORECASE,
)
FORECAST = re.compile(r"\b(?:expect(?:s|ed|ing)?|outlook|guidance|forecasts?)\b", re.IGNORECASE)
NON_QUARTERLY = re.compile(
    r"\b(?:full[ -]year|(?:fiscal )?year ended|(?:six|nine|twelve|6|9|12)[ -]months?"
    r"|year[ -]to[ -]date|ytd|retail month)\b",
    re.IGNORECASE,
)
DECLINE_AFTER_PERCENT = re.compile(
    r"\s*(?:lower|less)\s+(?:yoy|qoq|year[- ]over[- ]year|quarter[- ]over[- ]quarter)\b",
    re.IGNORECASE,
)
SENTENCE_BREAK = re.compile(r"[.!?]\s+")
PER_SHARE = re.compile(r"\b(per (?:common )?share|eps)\b", re.IGNORECASE)

# Searchable text layers may flatten a two-period, two-year comparison into one block.
FLAT_DURATION = rf"{DURATION.pattern}\s+{PERIOD_END.pattern},?"
FLAT_HEADER = re.compile(
    rf"(?P<first>{FLAT_DURATION})\s+(?P<second>{FLAT_DURATION})\s+"
    rf"(?P<scale>\(in [^()]+\))(?:\s+\(\d+\))?"
    rf"\s+(?P<year>{YEAR.pattern})\s+(?P<prior>{YEAR.pattern})"
    r"\s+(?P=year)\s+(?P=prior)(?=\s)",
    re.IGNORECASE,
)
FLAT_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
FLAT_AMOUNT = rf"(?:[$€£]\s*)?(?:[+-]?{FLAT_NUMBER}|\({FLAT_NUMBER}\))"
FLAT_VALUE = rf"{FLAT_AMOUNT}(?:\s*%)?"
FLAT_ROW = re.compile(
    rf"\s*(?P<label>[^\W\d_][^\d:;]*?)\s+"
    rf"(?P<values>{FLAT_VALUE}(?:\s+{FLAT_VALUE}){{3}})(?=\s|$)(?!\s+[+$€£(\-]?\d)"
)


FLAT_QUARTER_HEADER = re.compile(
    rf"(?P<first>\b(?:three months|3 months|quarter) ended\s+{PERIOD_END.pattern},?)\s+"
    rf"(?P<scale>\(in [^()]+\))(?:\s+\(\d+\))?"
    rf"\s+(?P<year>{YEAR.pattern})\s+(?P<prior>{YEAR.pattern})(?=\s)(?!\s+\d)",
    re.IGNORECASE,
)
FLAT_RECONCILIATION_HEADER = re.compile(
    rf"(?P<first>\b(?:three months|3 months|quarter) ended\s+{PERIOD_END.pattern},?)"
    rf"\s+(?P<year>{YEAR.pattern})\s+(?P<prior>{YEAR.pattern})"
    r"\s+(?P<scale>\(in [^()]+\))(?=\s)",
    re.IGNORECASE,
)
FLAT_SECTION = re.compile(r"\s+[A-Za-z][A-Za-z -]*:\s*(?=[A-Za-z])")
FLAT_QUARTER_ROW = re.compile(
    rf"\s*(?P<label>[^\W\d_][^\d:;]*?)\s+"
    rf"(?P<values>{FLAT_VALUE}\s+{FLAT_VALUE})(?=\s|$)(?!\s+[+$€£(\-]?\d)"
)
FLAT_GROWTH_TITLE = re.compile(
    r"\byear-over-year (?P<basis>FX-neutral|constant currency|[A-Z]{3}) growth rates by quarter\b",
    re.IGNORECASE,
)
FLAT_GROWTH_LABEL = r"[A-Za-z][A-Za-z &,./'-]{0,119}?"
FLAT_GROWTH_HEADER = re.compile(
    rf"\s+(?P<label>{FLAT_GROWTH_LABEL})(?: \(\d+\))?"
    r"\s+(?P<quarters>Q[1-4]'\d{2}(?: Q[1-4]'\d{2}){1,15})(?=\s|$)",
    re.IGNORECASE,
)
FLAT_GROWTH_PERCENT = rf"(?P<body>[+-]?{FLAT_NUMBER}|\({FLAT_NUMBER}\))\s*%"


FLAT_PERCENT = rf"(?:[+-]?{FLAT_NUMBER}|\({FLAT_NUMBER}\))\s*%"
FLAT_REPORTED = r"(?:as reported|as recast(?: \(\d+\))?)"
FLAT_FX_HEADER = re.compile(
    rf"\bthree months ended\s+(?P<date>{PERIOD_END.pattern}),?\s+as reported"
    rf"(?:\s+{FLAT_REPORTED})?\s+percentage change\s+(?P<basis>FX[- ]neutral measures)"
    rf"\s+{FLAT_REPORTED}\s+percentage change(?:\s*\(unaudited\))?"
    rf"\s+(?P<year>{YEAR.pattern})\s+(?P<prior>{YEAR.pattern})\s+(?P=year)\s+(?P=prior)"
    r"\s+(?P<scale>\(in [^()]+\))(?:\s+(?P=scale))?(?=\s)",
    re.IGNORECASE,
)
FLAT_FX_ROW = re.compile(
    rf"\s+(?P<label>{FLAT_GROWTH_LABEL})\s+{FLAT_AMOUNT}\s+{FLAT_AMOUNT}\s+{FLAT_PERCENT}"
    rf"\s+(?P<adjusted>{FLAT_AMOUNT})\s+{FLAT_AMOUNT}\s+{FLAT_PERCENT}"
    r"(?:(?=\s|$)(?!\s+[$€£+\-(]?\d)|(?=\s+\(\d+\)\s+[A-Za-z]))"
)


@dataclass(frozen=True)
class Evidence:
    status: str
    quote_start: int | None = None
    quote_end: int | None = None
    reason: str = ""
    table_value: float | None = None


CONFIRMED = "bestaetigt"
UNCONFIRMED = "unbestaetigt"
FX_NEUTRAL = (
    r"\b(?:f\s*/\s*x|fx|foreign[ -]+exchange(?:\s*\(f\s*/\s*x\))?)"
    r"[ -]+neutral\b"
)
FX_BASIS = re.compile(rf"\bon\s+(?:an?\s+)?{FX_NEUTRAL}\s+basis\d*\b", re.IGNORECASE)


def find_quote(document: Document, quote: str) -> tuple[int, int] | None:
    """Locate the quote in the document text.

    The exact match is tried first. A fuzzy match is allowed because a model
    often rejoins table cells that the HTML splits; it is accepted only when the
    window scores at least 95 and its boundaries can be trimmed to real text.
    """
    normalized = normalize_whitespace(quote)
    if not normalized:
        return None
    exact = document.text.find(normalized)
    if exact != -1:
        return (exact, exact + len(normalized))
    # The same FX basis is sometimes expanded in a quote from the filing.
    if basis := FX_BASIS.search(normalized):
        pattern = (
            re.escape(normalized[: basis.start()])
            + FX_BASIS.pattern
            + re.escape(normalized[basis.end() :])
        )
        if match := re.search(pattern, document.text, re.IGNORECASE):
            return match.span()
    return _fuzzy(document.text, normalized)


def _fuzzy(text: str, quote: str) -> tuple[int, int] | None:
    result = process.extractOne(quote, [text], scorer=fuzz.partial_ratio)
    if result is None or result[1] < FUZZY_THRESHOLD:
        return None
    start = result[2]
    end = min(len(text), start + len(quote))
    window = text[start:end]
    if fuzz.partial_ratio(quote, window) < FUZZY_THRESHOLD:
        return None
    if not window.strip():
        return None
    return (start + len(window) - len(window.lstrip()), start + len(window.rstrip()))


def header_names_period(label: str, period: str) -> bool:
    """Does a column header name `period`?

    Filings write the same quarter as "Q3'26", "Q3 2026", "Q3 FY2026" or, under a
    "Three Months Ended September 30," line, as a bare "2026". A label the
    document itself printed is compared token by token; an ISO quarter
    ("2026-Q3") is compared by year and quarter number.
    """
    folded = normalize_whitespace(label).casefold()
    printed = normalize_whitespace(period).casefold()
    match = PERIOD.fullmatch(period)
    if match is None:
        return printed in folded or folded in printed
    year, quarter = match.group("year"), match.group("quarter")
    short = year[2:]
    compact_quarter = re.fullmatch(r"([1-4])q(\d{2})", folded)
    if compact_quarter:
        return compact_quarter.groups() == (quarter, short)
    if not re.search(rf"(?<!\d)(?:{year}|'?{short})(?!\d)", folded):
        return False
    ordinal = re.fullmatch(rf"({ORDINAL_QUARTER}) (\d{{4}})", folded)
    if ordinal:
        return ORDINAL_QUARTERS[int(quarter) - 1] == re.split(r"[ -]", ordinal[1])[0]
    stated = re.search(r"\bq([1-4])(?![0-9])", folded)
    return stated is None or stated.group(1) == quarter


def _figures(text: str, start: int, end: int, per_share: bool, scale: float) -> list[Number]:
    """The figures at a span, with a per-share row read at face value."""
    found = numbers(text, start=start, end=end, table_scale=scale)
    if not per_share:
        return found
    return [_at_face_value(number) for number in found]


def _table_scale(document: Document, row: Row, label: Cell) -> float:
    scale = heading_scale(label.text)
    if scale is not None:
        return scale
    above = document.preceding_rows(row)
    for header in reversed(above):
        if is_header_row(header) and (scale := heading_scale(header.text)) is not None:
            return scale
    caption = _table_caption(document, above[0] if above else row)
    if re.match(r"^\(?\s*(?:(?:[A-Za-z]+\s+)?in\s+|[$€£])", caption, re.IGNORECASE):
        return heading_scale(caption) or 1.0
    return 1.0


def _table_caption(document: Document, first_row: Row) -> str:
    before = bisect_right(document.block_starts, first_row.start) - 1
    if before > 0:
        start, end = document.block_starts[before - 1 : before + 1]
        return document.text[start:end].strip()
    return ""


def _weekly_columns(
    document: Document, row: Row, matching_cells: list[int | None], column: str, period_end: str
) -> bool | None:
    """Check the duration and date covering each particular value cell."""
    above = document.preceding_rows(row)[-40:]
    for index in range(len(above) - 1, -1, -1):
        header = above[index]
        durations = [
            (cell, match) for cell in header.cells if (match := WEEK_DURATION.search(cell.text))
        ]
        if not durations or not all(match.start() == 0 for _, match in durations):
            continue
        if not period_end or header.grid_width != row.grid_width:
            return False
        for cell_index in matching_cells:
            if cell_index is None:
                continue
            value_cell = row.cells[cell_index]
            covering = [(cell, match) for cell, match in durations if cell.overlaps(value_cell)]
            if len(covering) != 1:
                continue
            duration, match = covering[0]
            if match["weeks"].casefold() not in QUARTER_WEEKS:
                continue
            labels = [duration.text]
            end = dated_end(duration.text)
            for date_row in above[index + 1 :]:
                if date_row.grid_width != row.grid_width:
                    continue
                dates = [
                    cell
                    for cell in date_row.cells
                    if dated_end(cell.text) and cell.overlaps(value_cell)
                ]
                if not end and len(dates) == 1:
                    labels.append(dates[0].text)
                    end = dated_end(dates[0].text)
                    break
            if not end and "ended" not in duration.text.casefold():
                # Costco's comparable-sales summary uses bare week counts.
                # Its quarterly announcement supplies the exact reporting date.
                labels.extend(
                    cell.text
                    for qualifier in above[index + 1 : index + 2]
                    if qualifier.grid_width == row.grid_width and is_header_row(qualifier)
                    for cell in qualifier.cells
                    if cell.overlaps(value_cell)
                )
                end = weekly_quarter_end(document)
            wanted = normalize_whitespace(column).casefold()
            individual = {normalize_whitespace(label).casefold() for label in labels}
            combined = " ".join(normalize_whitespace(label).casefold() for label in labels)
            qualified = len(labels) > 1 and not dated_end(labels[-1])
            column_matches = wanted == combined or (not qualified and wanted in individual)
            if end == period_end and column_matches:
                return True
        return False
    return None


def _column_matches(
    row: Row, document: Document, column: str, period: str, matching: list[Number], period_end: str
) -> str:
    """Tie the evidence number to a data cell and its quarterly header."""
    if not column:
        candidates = [
            cell.text
            for header in document.header_rows(row)
            for cell in header.cells
            if VALUE_COLUMN.fullmatch(cell.text)
            and (
                (end == period_end if period_end else quarter_end_of(end) == period)
                if (end := dated_end(cell.text))
                else header_names_period(cell.text, period)
            )
        ]
        if len(candidates) != 1:
            return messages.THE_TABLE_ROW_DOES_NOT_IDENTIFY_A_COLUMN
        column = candidates[0]
    matching_cells = [row.column_of(number.start) for number in matching]
    if len(set(matching_cells)) != len(matching_cells):
        return messages.THE_VALUE_IS_AMBIGUOUS_IN_THE_TABLE_CELL
    weekly = _weekly_columns(document, row, matching_cells, column, period_end)
    if weekly is not None:
        return "" if weekly else messages.THE_VALUE_IS_OUTSIDE_THE_REQUESTED_QUARTER_COLUMN

    wanted = normalize_whitespace(column).casefold()
    region = ""
    duration_label = ""
    if combined := COMBINED_QUARTER_COLUMN.fullmatch(wanted):
        duration_label = combined["duration"].rstrip(",")
        wanted = combined["year"]
    elif wanted.startswith("worldwide | ") and YEAR.fullmatch(wanted.removeprefix("worldwide | ")):
        # quarterly_year_end checks that the filing places this year under Worldwide.
        region, _, wanted = wanted.partition(" | ")
    if re.fullmatch(r"fy\s*\d{2,4}", wanted):
        return messages.THE_COLUMN_HEADER_REFERS_TO_A_FISCAL_YEAR
    if "forecast" in wanted or (
        not (period_end and YEAR.fullmatch(wanted)) and not header_names_period(column, period)
    ):
        return messages.KPI_COLUMN_PERIOD_MISMATCH.format(column, period)

    # Currency and percent signs can occupy their own cells in SEC HTML.
    data_cells = [
        index
        for index, cell in enumerate(row.cells)
        if index and cell.text.strip() not in {"$", "%", "€", "£"}
    ]
    for header in document.header_rows(row):
        labels = [cell for cell in header.cells if VALUE_COLUMN.fullmatch(cell.text)]
        years = [cell for cell in labels if YEAR.fullmatch(cell.text)]
        for index, label in enumerate(labels):
            if normalize_whitespace(label.text).casefold() != wanted:
                continue
            if label in years:
                end = quarterly_year_end(
                    document,
                    header,
                    years,
                    years.index(label),
                    region=region,
                    period_end=period_end,
                    duration_label=duration_label,
                )
                if not end or (end != period_end if period_end else quarter_end_of(end) != period):
                    continue
            if header.grid_width == row.grid_width:
                for cell in matching_cells:
                    if cell is not None and [
                        item for item in labels if item.overlaps(row.cells[cell])
                    ] == [label]:
                        return ""
            elif not region and index < len(data_cells) and data_cells[index] in matching_cells:
                return ""
    return messages.KPI_VALUE_COLUMN_MISMATCH.format(column, period)


def _source_sentence(document: Document, start: int, end: int) -> tuple[int, int]:
    blocks = document.block_starts
    left = bisect_right(blocks, start)
    right = bisect_right(blocks, max(start, end - 1))
    sentence_start = blocks[left - 1] if left else 0
    block_end = blocks[right] if right < len(blocks) else len(document.text)
    for preceding_break in SENTENCE_BREAK.finditer(document.text, sentence_start, start):
        sentence_start = preceding_break.end()
    boundary = SENTENCE_BREAK.search(document.text, max(start, end - 1), block_end)
    sentence_end = boundary.start() if boundary else block_end
    return sentence_start, sentence_end


def _comparative_quote(
    document: Document, start: int, end: int, value: float, unit: str | None
) -> str:
    """The reason a prose figure is another period's, or an empty string.

    A quoted sentence prints the current figure next to a comparative one
    ("$12.9 billion, compared to $11.5 billion in the prior-year quarter"). The
    marker may follow the figure ("in the prior-year quarter") or precede it
    ("prior-year revenue of $11.5 billion"), so the text on both sides counts.
    """
    found = numbers(document.text, start=start, end=end, heading_start=start)
    for index, number in enumerate(found):
        if (unit == "%" and number.unit != "%") or not matches(value, number):
            continue
        previous_end = found[index - 1].end if index else start
        next_start = found[index + 1].start if index + 1 < len(found) else end
        lead = document.text[previous_end : number.start]
        trail = document.text[number.end : next_start]
        if COMPARATIVE.search(lead) or COMPARATIVE.search(trail):
            return messages.THE_QUOTE_IDENTIFIES_THE_NUMBER_AS_BELONGING_TO_A_COMPARISON
        # A run of adjacent figures needs columns even when the quote clips the run.
        if (index and found[index - 1].unit == number.unit and not lead.strip(" $€£(")) or (
            index + 1 < len(found)
            and found[index + 1].unit == number.unit
            and not trail.strip(" $€£(")
        ):
            return messages.THERE_IS_NO_COLUMN_EVIDENCE_FOR_THE_ADJACENT_NUMBERS
    return ""


def _at_face_value(number: Number) -> Number:
    """The figure with the table's unit heading removed (a per-share amount)."""
    if number.scale == 1.0:
        return number
    return replace(number, scale=1.0, place=number.place / number.scale)


def _label_cell(row: Row) -> Cell:
    # Some volume tables place the units and row name between quarter and YTD values.
    for cell in row.cells[1:]:
        if (OIL_THOUSANDS.search(cell.text) or PER_SHARE.search(cell.text)) and is_number_cell(
            row.cells[0].text
        ):
            return cell
    return row.cells[0]


def locate_row(document: Document, label: str) -> Row | None:
    """The table row whose first cell is `label`.

    A model naming the row is more trustworthy than one copying a quote: small
    models reflow table text and drop the separator cells, which produces a
    quote string that never occurs in the document. Locating the row here keeps
    the comparison anchored in the real table.
    """
    wanted = LABEL_FOOTNOTE.sub("", normalize_whitespace(label)).casefold()
    if not wanted:
        return None
    candidates = [
        row
        for row in document.rows
        if row.cells and normalize_whitespace(_label_cell(row).text).casefold() == wanted
    ]
    section, separator, item = wanted.partition(":")
    if separator and not candidates:
        active_table = None
        item_words = item.replace("%", "").split()
        for row in document.rows:
            if row.table != active_table:
                active_table = None
            printed = normalize_whitespace(_label_cell(row).text).casefold()
            if len(row.cells) == 1:
                active_table = row.table if printed.rstrip(":").strip() == section.strip() else None
            elif active_table is not None and printed.replace("%", "").split() == item_words:
                return row
        return None
    if not candidates:
        # "Revenue" also matches "Total revenue" and "Revenue, net" when the
        # prepared label is a prefix; take the shortest such label.
        candidates = [
            row
            for row in document.rows
            if row.cells
            and normalize_whitespace(_label_cell(row).text).casefold().startswith(wanted)
        ]
        candidates.sort(key=lambda row: len(_label_cell(row).text))
    return candidates[0] if candidates else None


def _flat_comparison_matches(
    document: Document,
) -> Iterator[tuple[re.Match[str], re.Match[str]]]:
    text = document.text
    layouts = (
        (FLAT_HEADER, FLAT_ROW),
        (FLAT_QUARTER_HEADER, FLAT_QUARTER_ROW),
        (FLAT_RECONCILIATION_HEADER, FLAT_QUARTER_ROW),
    )
    for header_pattern, row_pattern in layouts:
        for header in header_pattern.finditer(text):
            if header["year"] == header["prior"]:
                continue
            offset = header.end()
            right = _block_end(document, header.start())
            while offset < right:
                if header_pattern is FLAT_RECONCILIATION_HEADER and (
                    section := FLAT_SECTION.match(text, offset, right)
                ):
                    offset = section.end()
                match = row_pattern.match(text, offset, right)
                if match is None:
                    break
                offset = match.end()
                if document.row_at(match.start("label")) is None:
                    yield header, match


def _flat_comparison_rows(document: Document, quote: str, lookup: str) -> list[Row]:
    """Recover a uniquely named row under a printed comparison header."""
    text = document.text
    quoted = normalize_whitespace(quote)
    named_row = normalize_whitespace(lookup).casefold()
    if not (quoted or named_row):
        return []
    label_only = bool(named_row and (not quoted or quoted.casefold() == named_row))
    if not label_only and text.count(quoted) != 1:
        return []
    candidates = [
        (header, row)
        for header, row in _flat_comparison_matches(document)
        if (not named_row or named_row == row["label"].casefold())
        and (label_only or text[row.start("label") : row.end()] == quoted)
    ]
    if len(candidates) != 1:
        return []
    return _flat_row_group(document, *candidates[0])


def _flat_row_group(document: Document, header: re.Match[str], match: re.Match[str]) -> list[Row]:
    text = document.text

    def cell(span: tuple[int, int], column: int, colspan: int = 1) -> Cell:
        first, last = span
        return Cell(text[first:last], first, last, grid_start=column, colspan=colspan)

    def row(cells: list[Cell]) -> Row:
        return Row(
            cells, cells[0].start, cells[-1].end, table=header.start(), grid_width=len(years) + 1
        )

    year_end = header.end("prior") if header.re is FLAT_RECONCILIATION_HEADER else header.end()
    years = list(YEAR.finditer(text, header.start("year"), year_end))
    duration_cells = [cell(header.span("first"), 1, 2)]
    if header.re is FLAT_HEADER:
        duration_cells.append(cell(header.span("second"), 3, 2))
    values = list(re.finditer(FLAT_VALUE, match["values"]))
    value_start = match.start("values")
    return [
        row(duration_cells),
        row(
            [
                cell(header.span("scale"), 0),
                *[cell(year.span(), i) for i, year in enumerate(years, 1)],
            ]
        ),
        row(
            [
                cell(match.span("label"), 0),
                *[
                    cell((value_start + value.start(), value_start + value.end()), i)
                    for i, value in enumerate(values, 1)
                ],
            ]
        ),
    ]


def _metric_tokens(text: str) -> list[str]:
    text = re.sub(r"\beps\b", "earnings per share", text.casefold())
    text = re.sub(r"\b(?:y\s*/\s*y|yoy|year[ -]+over[ -]+year)\b", "yoy", text)
    text = re.sub(r"\b(?:q\s*/\s*q|qoq|quarter[ -]+over[ -]+quarter)\b", "qoq", text)
    text = re.sub(r"\b(?:f\s*/\s*x|fx|foreign[ -]+exchange)\b", "fx", text)
    text = re.sub(r"\b(?:fx(?:\s*\(fx\))?[ -]+neutral|constant currency)\b", "fxneutral", text)
    text = re.sub(r"\bgrew\b", "growth", text)
    # A footnote marker glued to a word ("ratio3") is not part of the word.
    text = re.sub(r"\b([^\W\d_]{4,})\d+\b", r"\1", text)
    text = re.sub(r"\(\s*[a-z]\s*\)", " ", text)  # footnote "(c)"
    return re.findall(r"[^\W_]+", text)


def _metric_words(text: str, acronym: str = "") -> set[str]:
    tokens = _metric_tokens(text)
    words = set(tokens) - {"a", "an", "the", "of", "and"}
    if words & {"mau", "maus"}:
        words.update(("monthly", "active", "users"))
    initials = acronym.removesuffix("s") if acronym.endswith("s") and len(acronym) > 3 else acronym
    for spelling in {acronym, initials} - {""}:
        for index in range(len(tokens) - len(spelling) + 1):
            phrase = tokens[index : index + len(spelling)]
            if "".join(word[0] for word in phrase) == spelling:
                words.add(acronym)
                return words
    return words


# Words that change what a figure measures. They must stand at the evidence.
RATE_BASES = frozenset({"fxneutral", "usd"})
QUALIFIERS = RATE_BASES | {"fx", "yoy", "qoq"}
# Words that name the kind of figure but not which one. A printed label may
# leave them out ("Prevnar family" for "Prevnar Family Worldwide Revenue").
GENERIC_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "and",
        "in",
        "on",
        "for",
        "to",
        "by",
        "per",
        "revenue",
        "revenues",
        "sales",
        "net",
        "total",
        "worldwide",
        "gaap",
        "reported",
        "growth",
        "change",
        "amount",
        "segment",
        "segments",
    }
)


# Printed abbreviations and the word they stand for. Only these: a general
# prefix rule lets "net" cover "network" and "ad" cover "adjusted".
ABBREVIATIONS = {
    "comp": "comparable",
    "comps": "comparable",
    "ex": "excluding",
    "excl": "excluding",
    "incl": "including",
    "intl": "international",
    "ad": "advertising",
    "ads": "advertising",
    "rev": "revenue",
    "avg": "average",
    "approx": "approximately",
}


def _covers(printed: str, wanted: str) -> bool:
    """A printed word stands for a wanted word: same word, plural or abbreviation."""
    if printed == wanted or ABBREVIATIONS.get(printed) == wanted:
        return True
    return any(printed == wanted + end or wanted == printed + end for end in ("s", "es"))


def _uncovered(wanted: set[str], printed: set[str]) -> set[str]:
    return {word for word in wanted if not any(_covers(item, word) for item in printed)}


def _required_words(kpi_name: str) -> set[str]:
    """The words of a KPI name that the evidence itself must carry.

    Generic words may be left out ("Prevnar family" for "Prevnar Family
    Worldwide Revenue"). Every other word, the section ("UCAN: Revenue") and
    any qualifier (F/X neutral, Y/Y) must stand in the label, its section,
    heading or column header, or the quoted sentence.
    """
    return _metric_words(kpi_name) - (GENERIC_WORDS - QUALIFIERS)


def _block_end(document: Document, offset: int) -> int:
    index = bisect_right(document.block_starts, offset)
    return (
        document.block_starts[index] if index < len(document.block_starts) else len(document.text)
    )


def _flat_adjusted_amount(
    document: Document,
    kpi_name: str,
    quote: str,
    row_label: str,
    column: str,
    period: str,
    period_end: str,
    value: float,
) -> Evidence | None:
    """Read the current amount under an explicit FX-neutral column group."""
    words = _metric_words(kpi_name)
    if "fxneutral" not in words or words & {"growth", "yoy", "qoq", "change"}:
        return None
    text = document.text
    quoted = normalize_whitespace(quote)
    named_row = normalize_whitespace(row_label)
    candidates = []
    for header in FLAT_FX_HEADER.finditer(text):
        if int(header["year"]) - int(header["prior"]) != 1:
            continue
        end = _block_end(document, header.start())
        offset = header.end()
        while row := FLAT_FX_ROW.match(text, offset, end):
            offset = row.end()
            if _metric_words(row["label"]) != words - {"fxneutral"}:
                continue
            start = row.start("label")
            row_text = text[start:offset]
            scoped = f"{header['basis']}: {row['label']}"
            if named_row and named_row.casefold() not in {
                row["label"].casefold(),
                scoped.casefold(),
            }:
                continue
            if quoted and quoted.casefold() not in {
                scoped.casefold(),
                row["label"].casefold(),
                row_text.casefold(),
            }:
                lead, separator, tail = quoted.partition(" ... ")
                if (
                    not separator
                    or lead.casefold() != header["basis"].casefold()
                    or tail != row_text
                ):
                    continue
            if not (named_row or quoted):
                continue
            candidates.append((header, row, start, offset))
    if len(candidates) != 1:
        return None
    header, row, start, end = candidates[0]
    date = dated_end(f"{header['date']} {header['year']}")
    if not date or (
        date != period_end
        if period_end
        else quarter_end_of(date) != (fiscal_quarter(period) or period)
    ):
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_TABLE_DOES_NOT_IDENTIFY_THE_REQUESTED_QUARTER
        )
    if column and normalize_whitespace(column).casefold() not in {
        header["basis"].casefold(),
        header["year"],
        f"{header['basis'].casefold()} {header['year']}",
    }:
        return Evidence(
            UNCONFIRMED,
            start,
            end,
            messages.THE_HEADER_DOES_NOT_IDENTIFY_THE_FX_NEUTRAL_QUARTER_COLUMN,
        )
    scale = heading_scale(header["scale"])
    if scale is None:
        return Evidence(UNCONFIRMED, start, end, "Der Tabellenkopf nennt keine Skala.")
    left, right = row.span("adjusted")
    figures = numbers(text, start=left, end=right, table_scale=scale)
    if len(figures) != 1 or not matches(value, figures[0]):
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_NUMBER_IS_OUTSIDE_THE_FX_NEUTRAL_QUARTER_COLUMN
        )
    return Evidence(CONFIRMED, start, end)


def _flat_growth_evidence(
    document: Document,
    kpi_name: str,
    quote: str,
    row_label: str,
    column: str,
    period: str,
    value: float,
) -> Evidence | None:
    """Bind a flattened growth row to its printed metric, basis and quarter."""
    text = document.text
    quoted = normalize_whitespace(quote)
    named_row = normalize_whitespace(row_label)
    kpi_words = _metric_words(kpi_name)
    required = _required_words(kpi_name) | (kpi_words & {"revenue", "revenues", "sales", "total"})
    if "growth" not in kpi_words or not (quoted or named_row):
        return None

    acronym = _kpi_acronym(kpi_name)
    current = fiscal_quarter(period) or period
    candidates = []
    for title in FLAT_GROWTH_TITLE.finditer(text):
        basis = _metric_words(title["basis"])
        if not basis <= kpi_words or (kpi_words & RATE_BASES) - basis:
            continue
        end = _block_end(document, title.start())
        offset = title.end()
        while header := FLAT_GROWTH_HEADER.match(text, offset, end):
            columns = header["quarters"].split()
            periods = [fiscal_quarter(label) for label in columns]
            if periods != sorted(set(periods)):
                break
            row_pattern = re.compile(
                rf"\s+(?P<label>{FLAT_GROWTH_LABEL})"
                rf"(?P<values>(?:\s+{FLAT_GROWTH_PERCENT}){{{len(columns)}}})"
                r"(?=\s|$)(?!\s+[+\-(]?\d)"
            )
            heading = _metric_words(header["label"], acronym)
            initials = "".join(word[0] for word in _metric_tokens(header["label"]))
            offset = header.end()
            while row := row_pattern.match(text, offset, end):
                offset = row.end()
                scoped_labels = {
                    row["label"].casefold(),
                    f"{header['label']}: {row['label']}".casefold(),
                    f"{title['basis']}: {row['label']}".casefold(),
                }
                start = row.start("label")
                row_text = text[start:offset]
                if named_row and named_row.casefold() not in scoped_labels:
                    continue
                if (
                    quoted
                    and quoted.casefold() not in scoped_labels
                    and quoted != row_text
                    and not (
                        quoted.endswith(row_text)
                        and offset - len(quoted) >= title.start()
                        and text[offset - len(quoted) : offset] == quoted
                    )
                ):
                    continue
                row_words = _metric_words(row["label"], acronym)
                # A row acronym can repeat the name of its parent metric.
                # "TPV Total" still cannot prove an acquiring rate.
                row_scope = row_words - heading - {initials}
                if _uncovered(required, basis | heading | row_words | {"yoy"}):
                    continue
                if _uncovered(row_scope, kpi_words) or (
                    "total" in kpi_words and "total" not in heading | row_words
                ):
                    continue
                candidates.append((start, offset, columns, periods, row["values"]))
    if len(candidates) != 1:
        return None
    start, end, columns, periods, figures = candidates[0]
    if current not in periods:
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_TABLE_DOES_NOT_IDENTIFY_THE_REQUESTED_QUARTER
        )
    index = periods.index(current)
    if column and normalize_whitespace(column).casefold() not in {
        columns[index].casefold(),
        current.casefold(),
    }:
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_COLUMN_HEADER_REFERS_TO_ANOTHER_QUARTER
        )

    figure = list(re.finditer(FLAT_GROWTH_PERCENT, figures))[index]
    body = figure["body"].strip("()+-")
    sign = -1 if figure["body"].startswith(("(", "-")) else 1
    printed = Number(sign * parse_body(body) / 100, "%", 0, 0, place=printed_place(body, "%"))
    if not matches(value / 100, printed):
        return Evidence(UNCONFIRMED, start, end, messages.THE_NUMBER_IS_OUTSIDE_THE_QUARTER_COLUMN)
    return Evidence(CONFIRMED, start, end)


def _kpi_acronym(kpi_name: str) -> str:
    """An acronym in the KPI name ("CET1", "MAPCs") may be spelled out in the filing."""
    match = re.search(r"\b[A-Z][A-Z0-9]{2,}s?\b", kpi_name)
    return match.group(0).casefold() if match else ""


def _section_columns(
    document: Document, row: Row, column: str, period: str, metric: str
) -> list[Cell]:
    """Find the named metric column under the requested quarter."""
    wanted = normalize_whitespace(column).casefold()
    if not wanted:
        return []
    headers = document.header_rows(row)
    metric_words = _metric_words(metric)
    comparison = metric_words == {"fxneutral", "yoy", "growth"}
    if comparison:
        metric_words = {"fxneutral", "change"}
    prior_period = ""
    if comparison:
        quarter = PERIOD.fullmatch(period)
        printed = re.fullmatch(r"Q([1-4])'(\d{2})", period, re.IGNORECASE)
        if quarter:
            prior_period = f"{int(quarter['year']) - 1}-Q{quarter['quarter']}"
        elif printed:
            prior_period = f"{1999 + int(printed[2])}-Q{printed[1]}"
        else:
            return []
    result = []
    for index, header in enumerate(headers):
        if header.grid_width != row.grid_width:
            continue
        for cell in header.cells:
            if normalize_whitespace(cell.text).casefold() != wanted:
                continue
            if metric_words != _metric_words(cell.text):
                continue
            if not comparison and header_names_period(cell.text, period):
                result.append(cell)
                continue
            for parent in headers[:index]:
                if parent.grid_width != row.grid_width:
                    continue
                for group in parent.cells:
                    if not group.overlaps(cell):
                        continue
                    current, separator, prior = group.text.partition(" vs. ")
                    if comparison:
                        if (
                            separator
                            and header_names_period(current, period)
                            and header_names_period(prior, prior_period)
                        ):
                            result.append(cell)
                    elif not separator and header_names_period(current, period):
                        result.append(cell)
    return result


PROSE_CLAUSE = re.compile(r";|,(?!\d)|\b(?:and|but|while|whereas)\b", re.IGNORECASE)
PERCENT_FIGURE = re.compile(r"\d\s*%")
SEQUENTIAL = re.compile(
    r"\b(?:sequential(?:ly)?|quarter[- ]over[- ]quarter|q/q|qoq)\b", re.IGNORECASE
)
# An actual figure may be compared with an earlier forecast later in the
# sentence: "grew 12% (...), and was in-line with our forecast".
FORECAST_COMPARISON = re.compile(
    r"\b(?:in[- ]line\s+with|above|below|ahead\s+of|short\s+of|exceed(?:ed|ing)?|beat"
    r"|versus|vs\.?|compared\s+(?:to|with)|consistent(?:\s+with)?|than|relative\s+to)"
    r"\s+(?:our\s+|the\s+|its\s+)?(?:prior\s+|previous\s+|original\s+|own\s+)?$",
    re.IGNORECASE,
)


def _forecast_governs(text: str, start: int, end: int, figure_start: int) -> bool:
    """Does a forecast word in the sentence `text[start:end]` govern the figure?

    Any forecast word does, except one in an actual-versus-forecast comparison
    ("was in-line with our forecast"). Such a comparison still governs a figure
    that follows it in the same clause: "above our forecast of 11%".
    """
    for match in FORECAST.finditer(text, start, end):
        if not FORECAST_COMPARISON.search(text, max(start, match.start() - 40), match.start()):
            return True
        if match.end() <= figure_start and not PROSE_CLAUSE.search(text, match.end(), figure_start):
            return True
    return False


def _prose_metric_words(text: str, offset: int, acronym: str, scope: set[str]) -> set[str]:
    """Keep percentage qualifiers within the clause or parenthesis of the figure."""
    local_words = QUALIFIERS | scope
    words = _metric_words(text, acronym) - local_words
    openings: list[int] = []
    groups = []
    for index, char in enumerate(text):
        if char == "(":
            openings.append(index)
        elif char == ")" and openings:
            left = openings.pop()
            if PERCENT_FIGURE.search(text, left, index):
                groups.append((left, index))

    # Hide each percentage-bearing aside while reading the containing clause.
    # A qualifier-only parenthesis such as "(F/X)" stays with its clause.
    scopes = [(left + 1, right) for left, right in groups if left < offset < right]
    scopes.append((0, len(text)))
    for index, (left, right) in enumerate(scopes):
        masked = list(text[left:right])
        for opening, closing in groups:
            if left <= opening < closing < right:
                masked[opening - left : closing - left + 1] = " " * (closing - opening + 1)
        clause = "".join(masked)
        relative = offset - left
        start, end, previous = 0, len(clause), None
        for separator in PROSE_CLAUSE.finditer(clause):
            # "on both a reported and F/X neutral basis" is one clause.
            if separator[0].casefold() == "and" and re.search(
                r"\bboth\b", clause[start : separator.start()], re.IGNORECASE
            ):
                continue
            if separator.end() <= relative:
                previous = (start, separator)
                start = separator.end()
            elif separator.start() > relative:
                end = separator.start()
                break
        before = clause
        clause = clause[start:end]
        if len(PERCENT_FIGURE.findall(clause)) > 1:
            break
        qualifiers = _metric_words(clause)
        if index == 0:
            words.update(qualifiers & local_words)
            if (
                "fxneutral" in words
                and "yoy" not in words
                and previous is not None
                and previous[1][0] == ","
                and re.match(r"\s*or\b", clause, re.IGNORECASE)
                and not SEQUENTIAL.search(clause)
                and "yoy" in _metric_words(before[previous[0] : previous[1].start()])
            ):
                # "grew 13% year over year, or 16% on a F/X neutral basis":
                # the alternative figure restates the same comparison.
                words.add("yoy")
            if "fxneutral" not in words:
                break
        elif "yoy" in qualifiers:
            # The adjusted figure can share the comparison interval of the
            # reported figure it qualifies, while keeping its own F/X basis.
            words.add("yoy")
            break
    return words


def _row_context(
    document: Document, row: Row, label: Cell, acronym: str, value_cell: Cell | None = None
) -> set[str]:
    above = document.preceding_rows(row)
    section = next((item.text for item in reversed(above) if len(item.cells) == 1), "")
    headers = [*takewhile(is_header_row, above), *document.header_rows(row)]
    first = above[0] if above else row
    block = bisect_right(document.block_starts, first.start) - 1
    heading = ""
    if block > 0:
        start, end = document.block_starts[block - 1 : block + 1]
        preceding = document.text[start:end].strip()
        if preceding.endswith(":") and not any(
            item.start < end and start < item.end for item in document.rows
        ):
            heading = preceding
    header_text = [
        cell.text
        for header in headers
        if len(header.cells) > 1
        for cell in header.cells
        if value_cell is None or (header.grid_width == row.grid_width and cell.overlaps(value_cell))
    ]
    return _metric_words(" ".join([label.text, section, heading, *header_text])) | _metric_words(
        label.text, acronym
    )


def _row_figures(document: Document, row: Row, label: Cell, start: int, end: int) -> list[Number]:
    scale = _table_scale(document, row, label)
    found = _figures(
        document.text, start, min(end, label.start), bool(PER_SHARE.search(label.text)), scale
    )
    found += _figures(
        document.text, max(start, label.end), end, bool(PER_SHARE.search(label.text)), scale
    )
    if OIL_THOUSANDS.search(label.text):
        found = [
            replace(number, scale=1e3, place=number.place / number.scale * 1e3)
            if not number.unit
            else number
            for number in found
        ]
    return found


def _figures_for_unit(
    document: Document,
    found: list[Number],
    unit: str | None,
    row: Row | None = None,
    label: Cell | None = None,
) -> list[Number]:
    if unit == "%":
        printed = [
            number
            for number in found
            if number.unit == "%" and "%" in document.text[number.start : number.end]
        ]
        if row is not None:
            for number in found:
                index = row.column_of(number.start)
                if (
                    not number.unit
                    and index is not None
                    and index + 1 < len(row.cells)
                    and row.cells[index + 1].text == "%"
                    and row.cells[index].grid_start + row.cells[index].colspan
                    == row.cells[index + 1].grid_start
                ):
                    printed.append(
                        replace(
                            number,
                            unit="%",
                            value=number.value / 100,
                            place=number.place / number.scale / 100,
                            scale=1.0,
                        )
                    )
        if label is not None and re.search(r"\(\s*%\s*\)$", label.text):
            printed.extend(
                replace(
                    number,
                    unit="%",
                    value=number.value / 100,
                    place=number.place / number.scale / 100,
                )
                for number in found
                if not number.unit
            )
        found = printed
    elif unit is not None:
        found = [number for number in found if number.unit != "%"]
    return found


def _refines(precise: Number, rough: Number) -> bool:
    exact = as_base(precise)
    return (
        precise.unit == rough.unit
        and precise.place < rough.place
        and exact != as_base(rough)
        and matches(exact, rough)
    )


def _currency_symbol(document: Document, number: Number) -> str:
    prefix = document.text[max(0, number.start - 6) : number.start]
    symbol = re.search(r"[$€£]\s*$", prefix)
    return symbol[0].strip() if symbol else ""


def _same_metric(label: str, kpi_name: str) -> bool:
    # Period and basis may be in the column, so compare the row's metric itself here.
    qualifiers = QUALIFIERS | {"growth", "change"}
    printed = _metric_words(re.sub(r"\(\s*%\s*\)$", "", label)) - qualifiers
    _, separator, item = kpi_name.partition(":")
    wanted = _metric_words(item if separator else kpi_name) - qualifiers
    return bool(printed) and not (_uncovered(printed, wanted) or _uncovered(wanted, printed))


def _precise_row_figures(
    document: Document,
    row: Row,
    kpi_name: str,
    unit: str | None,
    period: str,
    period_end: str,
    rough: Number,
) -> Iterator[Number]:
    label = _label_cell(row)
    if not _same_metric(label.text, kpi_name):
        return
    headers = {
        cell.text
        for header in document.header_rows(row)
        for cell in header.cells
        if VALUE_COLUMN.fullmatch(cell.text)
    }
    found = _row_figures(document, row, label, row.start, row.end)
    required = _metric_words(kpi_name)
    for number in _figures_for_unit(document, found, unit, row, label):
        if not _refines(number, rough) or (index := row.column_of(number.start)) is None:
            continue
        printed = _row_context(document, row, label, _kpi_acronym(kpi_name), row.cells[index])
        if _uncovered(required, printed) or (
            unit == "%" and required & RATE_BASES != printed & RATE_BASES
        ):
            continue
        rough_currency = _currency_symbol(document, rough)
        precise_currency = _currency_symbol(document, number)
        if rough_currency and precise_currency and rough_currency != precise_currency:
            continue
        if any(
            not _column_matches(row, document, column, period, [number], period_end)
            for column in headers
        ):
            yield number


PROSE_QUARTER = re.compile(
    rf"\b(?:Q[1-4]\s*(?:FY\s*)?'?\s*\d{{2,4}}|{ORDINAL_QUARTER}\s+\d{{4}})\b",
    re.IGNORECASE,
)
PROSE_LABEL_PREFIX = re.compile(
    rf"\W*(?:(?:(?:in|for)\s+)?{PROSE_QUARTER.pattern}[\s,:-]+)?(?:(?:the|our)\s+)?",
    re.IGNORECASE,
)
PROSE_AMOUNT = re.compile(
    rf"\s*(?:(?:in|for)\s+{PROSE_QUARTER.pattern}[\s,:-]+)?"
    r"(?:of\s+|was\s+|were\s+|reached\s+|totaled\s+|stood at\s+|:\s*)?"
    r"(?=[+−–($€£\d-])",
    re.IGNORECASE,
)


def _precise_prose_value(
    document: Document, kpi_name: str, period: str, period_end: str, rough: Number
) -> bool:
    name = re.compile(rf"(?<!\w){re.escape(kpi_name)}(?!\w)", re.IGNORECASE)
    target = fiscal_quarter(period) or period
    for label in name.finditer(document.text):
        amount = PROSE_AMOUNT.match(document.text, label.end())
        if not amount or document.row_at(label.start()) is not None:
            continue
        start, end = _source_sentence(document, label.start(), amount.end() + 1)
        if not PROSE_LABEL_PREFIX.fullmatch(document.text, start, label.start()):
            continue
        found = numbers(document.text, start=amount.end(), end=end, heading_start=start)
        if not found or not _refines(precise := found[0], rough):
            continue
        if _currency_symbol(document, precise) != _currency_symbol(document, rough):
            continue
        quarters = {
            fiscal_quarter(match[0]) for match in PROSE_QUARTER.finditer(document.text, start, end)
        }
        if quarters:
            if quarters != {target}:
                continue
        else:
            doc_period, _, doc_end = document_period(document)
            if doc_period != target and (not period_end or doc_end != period_end):
                continue
        if (
            _forecast_governs(document.text, start, end, precise.start)
            or NON_QUARTERLY.search(document.text, start, end)
            or _comparative_quote(document, start, end, as_base(precise), precise.unit)
        ):
            continue
        return True
    return False


def _precise_table_figures(
    document: Document,
    kpi_name: str,
    unit: str | None,
    period: str,
    period_end: str,
    rough: Number,
) -> Iterator[tuple[Document, Row, Number]]:
    for row in document.rows:
        if len(row.cells) > 1:
            for number in _precise_row_figures(
                document, row, kpi_name, unit, period, period_end, rough
            ):
                yield document, row, number
    for header, match in _flat_comparison_matches(document):
        if not _same_metric(match["label"], kpi_name):
            continue
        rows = _flat_row_group(document, header, match)
        table = replace(document, rows=rows)
        for number in _precise_row_figures(
            table, rows[-1], kpi_name, unit, period, period_end, rough
        ):
            yield table, rows[-1], number


CURRENCY_SCALE = re.compile(
    r"\b([A-Z]{3})\s+(?:in\s+)?(?i:trillions?|billions?|millions?|thousands?)\b"
    r"|\b(?i:in\s+(?:trillions?|billions?|millions?|thousands?)\s+of)\s+([A-Z]{3})\b"
)


def _resolved_table_evidence(
    document: Document,
    figures: list[tuple[Document, Row, Number]],
    unit: str | None,
    xbrl_value: float | None,
) -> Evidence | None:
    candidates: dict[float, Row] = {}
    for table, row, number in figures:
        context = " ".join(header.text for header in table.header_rows(row))
        if table is document:
            preceding = table.preceding_rows(row)
            caption = _table_caption(table, preceding[0] if preceding else row)
            context = f"{caption} {context}"
        if FORECAST.search(context):
            continue
        currencies = {match[1] or match[2] for match in CURRENCY_SCALE.finditer(context)}
        if currencies and currencies != {unit}:
            continue
        candidates.setdefault(as_base(number), row)
    if len(candidates) != 1:
        return None
    value, row = next(iter(candidates.items()))
    if xbrl_value is not None and not _close(value, xbrl_value):
        return None
    return Evidence(CONFIRMED, row.start, row.end, table_value=value)


def verify(
    document: Document,
    *,
    kpi_name: str = "",
    quote: str = "",
    row_label: str = "",
    value: float,
    period: str,
    column: str = "",
    period_end: str = "",
    xbrl_value: float | None = None,
    unit: str | None = None,
    expected_unit: str | None = None,
    require_quarterly_prose: bool = False,
    resolve_rounded_table: bool = False,
) -> Evidence:
    if (
        not document.rows
        and unit == "%"
        and expected_unit in {None, "%"}
        and xbrl_value is None
        and (
            growth := _flat_growth_evidence(
                document, kpi_name, quote, row_label, column, period, value
            )
        )
    ):
        return growth
    if (
        not document.rows
        and unit not in {"%", "bps"}
        and expected_unit not in {"%", "bps"}
        and xbrl_value is None
        and (
            adjusted := _flat_adjusted_amount(
                document, kpi_name, quote, row_label, column, period, period_end, value
            )
        )
    ):
        return adjusted
    section, separator, metric = kpi_name.partition(":")
    section_row = bool(separator and row_label.strip().casefold() == section.strip().casefold())
    lookup = row_label
    metric_columns: list[Cell] = []
    located: Row | None
    if section_row:
        scoped_rows = []
        for candidate in document.rows:
            if (
                not candidate.cells
                or normalize_whitespace(_label_cell(candidate).text).casefold()
                != section.strip().casefold()
            ):
                continue
            columns = _section_columns(document, candidate, column, period, metric)
            if len(columns) == 1:
                scoped_rows.append((candidate, columns))
        if len(scoped_rows) != 1:
            return Evidence(
                UNCONFIRMED,
                reason=messages.THE_SOURCE_DOES_NOT_IDENTIFY_A_UNIQUE_SECTION_AND_KPI_COLUMN,
            )
        located, metric_columns = scoped_rows[0]
    else:
        if row_label and separator and ":" not in row_label:
            lookup = f"{section}: {row_label}"
        located = locate_row(document, lookup) if lookup else None
    if located is None and not separator and ":" in lookup:
        # The model wrote "Section: Row" for a KPI without a section. Read the
        # row alone or the section as a row; the KPI words still have to stand
        # in the row's context below.
        named_section, _, item = lookup.partition(":")
        for fallback_label, under_section in ((item.strip(), True), (named_section.strip(), False)):
            row_found = locate_row(document, fallback_label) if fallback_label else None
            if row_found is None:
                continue
            printed_section = next(
                (
                    previous.text
                    for previous in reversed(document.preceding_rows(row_found))
                    if len(previous.cells) == 1
                ),
                "",
            )
            if (
                under_section
                and printed_section
                and _uncovered(_metric_words(named_section), _metric_words(printed_section))
            ):
                continue  # the row stands under another section
            if not _uncovered(
                _required_words(kpi_name),
                _row_context(document, row_found, _label_cell(row_found), _kpi_acronym(kpi_name)),
            ):
                located, lookup = row_found, fallback_label
                break
    if located is None and (flat_rows := _flat_comparison_rows(document, quote, lookup)):
        located = flat_rows[-1]
        document = replace(document, rows=flat_rows)
        if not column:
            column = (period_end or fiscal_quarter(period) or period)[:4]
    if located is not None:
        start, end = located.start, located.end
    elif ":" in lookup:
        return Evidence(
            UNCONFIRMED, reason="Abschnitt und Zeile stehen nicht zusammen im Dokument."
        )
    else:
        span = find_quote(document, quote)
        if span is None:
            return Evidence(
                UNCONFIRMED,
                reason=messages.QUOTE_NOT_FOUND_IN_THE_DOCUMENT
                if quote
                else messages.THE_ROW_WAS_NOT_FOUND_IN_THE_DOCUMENT,
            )
        start, end = span

    row = located or document.row_at(start)
    if row is None and any(
        candidate.start("label") < end and start < candidate.end()
        for _, candidate in _flat_comparison_matches(document)
    ):
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_QUOTE_DOES_NOT_IDENTIFY_A_UNIQUE_TABLE_ROW
        )
    if located is None and any(
        item.start < end and start < item.end and item is not row for item in document.rows
    ):
        return Evidence(UNCONFIRMED, start, end, messages.THE_QUOTE_SPANS_MORE_THAN_ONE_TABLE_ROW)
    label = _label_cell(row) if row is not None else None
    sentence = _source_sentence(document, start, end) if row is None else (start, end)
    acronym = _kpi_acronym(kpi_name)
    required = _required_words(kpi_name)
    rate_basis = required & RATE_BASES if unit == "%" else set()
    scope = required & _metric_words(section) if unit == "%" and separator else set()
    if located is not None and label is not None and required and not section_row:
        missing = _uncovered(required, _row_context(document, located, label, acronym))
        if missing:
            words = ", ".join(sorted(missing))
            return Evidence(UNCONFIRMED, start, end, messages.KPI_EVIDENCE_MISSING.format(words))
    rate_units = {"%", "bps"}
    if (
        expected_unit
        and unit != expected_unit
        and (unit in rate_units or expected_unit in rate_units)
    ):
        return Evidence(UNCONFIRMED, start, end, messages.THE_UNIT_DIFFERS_FROM_THE_KPI_LIST)
    if label is None:
        found = numbers(document.text, start=start, end=end, heading_start=sentence[0])
    else:
        assert row is not None
        found = _row_figures(document, row, label, start, end)
    if not found:
        return Evidence(UNCONFIRMED, start, end, messages.THE_SOURCE_EXCERPT_CONTAINS_NO_NUMBER)
    if unit == "%":
        value /= 100
    found = _figures_for_unit(document, found, unit, row, label)
    matching = [number for number in found if matches(value, number)]
    if not matching:
        return Evidence(
            UNCONFIRMED, start, end, messages.THE_NUMBER_DOES_NOT_APPEAR_IN_THE_SOURCE_EXCERPT
        )

    if row is not None and label is not None and (rate_basis or scope):
        matching = [
            number
            for number in matching
            if (index := row.column_of(number.start)) is not None
            and not _uncovered(
                scope, context := _row_context(document, row, label, acronym, row.cells[index])
            )
            and (not rate_basis or context & RATE_BASES == rate_basis)
        ]
        if not matching:
            return Evidence(
                UNCONFIRMED, start, end, messages.THE_SECTION_OR_CURRENCY_BASIS_DOES_NOT_MATCH
            )

    if located is None and required:
        contexts = []
        for number in matching:
            left, right = (
                _source_sentence(document, number.start, number.end)
                if row is None
                else (start, end)
            )
            if row is None and unit == "%" and "growth" in _metric_words(kpi_name):
                # A semicolon can introduce another metric with its own scope.
                following = document.text.find(";", number.end, right)
                right = following if following >= 0 else right
            text = document.text[left:right]
            context = (
                _prose_metric_words(text, number.start - left, acronym, scope)
                if row is None and (required & QUALIFIERS or scope)
                else _metric_words(text, acronym)
            )
            if row is None and rate_basis and context & RATE_BASES != rate_basis:
                continue
            contexts.append(context)
        if not contexts:
            return Evidence(
                UNCONFIRMED, start, end, messages.THE_RATE_USES_A_DIFFERENT_CURRENCY_BASIS
            )
        missing = min((_uncovered(required, context) for context in contexts), key=len)
        if missing:
            words = ", ".join(sorted(missing))
            return Evidence(UNCONFIRMED, start, end, messages.KPI_EVIDENCE_MISSING.format(words))
    if row is not None:
        if section_row:
            cells = [row.column_of(number.start) for number in matching]
            detail = (
                ""
                if len(cells) == 1
                and cells[0] is not None
                and metric_columns[0].overlaps(row.cells[cells[0]])
                else messages.THE_VALUE_IS_OUTSIDE_THE_REQUESTED_KPI_COLUMN
            )
        else:
            detail = _column_matches(row, document, column, period, matching, period_end)
        if detail:
            return Evidence(UNCONFIRMED, start, end, detail)
    else:
        if (
            unit == "%"
            and value > 0
            and "growth" in _metric_words(kpi_name)
            and all(
                DECLINE_AFTER_PERCENT.match(document.text, number.end, sentence[1])
                for number in matching
            )
        ):
            return Evidence(
                UNCONFIRMED, start, end, messages.THE_SOURCE_EXCERPT_DESCRIBES_A_DECLINE
            )
        # Also rejects actuals in sentences such as "above our guidance of $X".
        if all(_forecast_governs(document.text, *sentence, number.start) for number in matching):
            return Evidence(UNCONFIRMED, start, end, messages.THE_NUMBER_APPEARS_IN_A_FORECAST)
        if NON_QUARTERLY.search(document.text, *sentence) or any(
            match["weeks"].casefold() not in QUARTER_WEEKS
            for match in WEEK_DURATION.finditer(document.text, *sentence)
        ):
            return Evidence(
                UNCONFIRMED,
                start,
                end,
                messages.THE_NUMBER_REFERS_TO_A_FULL_YEAR_OR_A_PERIOD_SPANNING,
            )
        if require_quarterly_prose and not (
            re.search(
                r"\b(?:fourth[ -]quarter|q4|(?:16|sixteen)[ -]weeks?)\b",
                document.text[sentence[0] : sentence[1]],
                re.IGNORECASE,
            )
        ):
            return Evidence(
                UNCONFIRMED, start, end, messages.THE_ANNUAL_REPORT_DOES_NOT_IDENTIFY_THE_QUARTER
            )
        detail = _comparative_quote(document, *sentence, value, unit)
        if detail:
            return Evidence(UNCONFIRMED, start, end, detail)

    if xbrl_value is not None and not _close(value, xbrl_value):
        return Evidence(
            UNCONFIRMED,
            start,
            end,
            messages.THE_VALUE_DIFFERS_FROM_THE_XBRL_VALUE_BY_MORE_THAN_0_5,
        )
    if row is None and kpi_name:
        for number in matching:
            tables = _precise_table_figures(document, kpi_name, unit, period, period_end, number)
            if (
                resolve_rounded_table
                and unit not in rate_units
                and (expected_unit is None or unit == expected_unit)
                and len(matching) == 1
                and value == as_base(number)
            ):
                candidates = list(tables)
                if resolved := _resolved_table_evidence(document, candidates, unit, xbrl_value):
                    return resolved
                has_precise_table = bool(candidates)
            else:
                has_precise_table = next(tables, None) is not None
            if has_precise_table or _precise_prose_value(
                document, kpi_name, period, period_end, number
            ):
                return Evidence(
                    UNCONFIRMED,
                    start,
                    end,
                    messages.ROUNDED_WITH_A_MORE_PRECISE_VALUE_IN_THE_DOCUMENT,
                )
    return Evidence(CONFIRMED, start, end)


def _close(actual: float, expected: float) -> bool:
    if expected == 0:
        return actual == 0
    return abs(actual - expected) / abs(expected) <= XBRL_TOLERANCE
