"""The deterministic evidence check (KTD9).

A model's number is trusted only when every step passes:

1. The quote is found in the normalized document text, exactly or with a fuzzy
   comparison of at least 95.
2. The number the model reported appears in that quote, read with the scale from
   its own suffix or the table heading.
3. When the quote holds more than one number (a table row with the prior period
   next to the current one), the model must name the column. The named column
   must be a real column of that row, its header must name the requested period,
   and the value must sit in that same column.
4. A value with a matching XBRL fact must agree with it within 0.5%.

Any failed step yields "unbestaetigt". Nothing here repairs a model value: the
check can only accept or reject.
"""

import re
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from fundterm.kpi.numbers import Number, matches, numbers
from fundterm.kpi.text import Cell, Document, Row, normalize_whitespace

FUZZY_THRESHOLD = 95
XBRL_TOLERANCE = 0.005
PERIOD = re.compile(r"(?P<year>\d{4})-Q(?P<quarter>[1-4])")


@dataclass(frozen=True)
class Evidence:
    status: str
    quote_start: int | None = None
    quote_end: int | None = None
    reason: str = ""


CONFIRMED = "bestaetigt"
UNCONFIRMED = "unbestaetigt"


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
    if not re.search(rf"(?<!\d)(?:{year}|'?{short})(?!\d)", folded):
        return False
    stated = re.search(r"\bq([1-4])(?![0-9])", folded)
    return stated is None or stated.group(1) == quarter


def _label_cell(label: str, cells: list[Cell]) -> int | None:
    wanted = normalize_whitespace(label).casefold()
    for index, cell in enumerate(cells):
        if normalize_whitespace(cell.text).casefold() == wanted:
            return index
    return None


def _ordinal(cells: list[Cell], index: int) -> int:
    """How many cells before `index` carry a figure or a word.

    The header row merges the currency symbol into the amount ("$ 11,510" in one
    cell) while the data row splits it ("$", "11,510"). Counting only cells with
    content on both sides lines the columns up without guessing spans.
    """
    return sum(1 for cell in cells[:index] if _meaningful(cell.text))


def _meaningful(text: str) -> bool:
    cleaned = normalize_whitespace(text).strip("$%\u20ac\u00a3()")
    return bool(cleaned) and (
        any(char.isdigit() for char in cleaned) or any(char.isalpha() for char in cleaned)
    )


def _numbers_of(row: Row, document: Document) -> list[Number]:
    """The figures of a row, scaled by the table's unit heading.

    The scan runs over the document at the row's own span, because the unit
    line ("in millions") sits above the row, outside its cells.
    """
    return numbers(document.text, start=row.start, end=row.end)


def _value_ordinal(row: Row, document: Document, value: float) -> int | None:
    """Position of the claimed value among the figures of the row."""
    found = _numbers_of(row, document)
    indexes = [index for index, number in enumerate(found) if matches(value, number)]
    if len(indexes) != 1:
        return None
    return indexes[0]


def _column(row: Row, document: Document, column: str, period: str) -> tuple[bool, str]:
    """Check the named column: it exists in the header and names the period.

    The second element is the column's ordinal among the row's figures, so the
    caller can compare it with where the value actually sits.
    """
    for header in document.header_rows(row):
        index = _label_cell(column, header.cells)
        if index is None:
            continue
        if not header_names_period(column, period):
            return False, f"Der Spaltenkopf „{column}“ nennt nicht die Periode {period}."
        if len(header.cells) <= 1:
            # A merged header cell names the period for the whole table.
            return True, ""
        # The label cell itself is a column name, not a figure. Ordinals count
        # the figures before it on the data row, so the label cell's own
        # position is not subtracted twice.
        return True, str(_ordinal(header.cells, index) - 1)
    return False, f"Spalte „{column}“ steht nicht im Tabellenkopf."


def locate_row(document: Document, label: str) -> Row | None:
    """The table row whose first cell is `label`.

    A model naming the row is more trustworthy than one copying a quote: small
    models reflow table text and drop the separator cells, which produces a
    quote string that never occurs in the document. Locating the row here keeps
    the comparison anchored in the real table.
    """
    wanted = normalize_whitespace(label).casefold()
    if not wanted:
        return None
    candidates = [
        row
        for row in document.rows
        if row.cells and normalize_whitespace(row.cells[0].text).casefold() == wanted
    ]
    if not candidates:
        # "Revenue" also matches "Total revenue" and "Revenue, net" when the
        # prepared label is a prefix; take the shortest such label.
        candidates = [
            row
            for row in document.rows
            if row.cells and normalize_whitespace(row.cells[0].text).casefold().startswith(wanted)
        ]
        candidates.sort(key=lambda row: len(row.cells[0].text))
    return candidates[0] if candidates else None


def verify(
    document: Document,
    *,
    quote: str = "",
    row_label: str = "",
    value: float,
    period: str,
    column: str = "",
    xbrl_value: float | None = None,
) -> Evidence:
    if row_label:
        located = locate_row(document, row_label)
        if located is None:
            return Evidence(UNCONFIRMED, reason="Die Zeile steht nicht im Dokument.")
        start, end = located.start, located.end
    else:
        span = find_quote(document, quote)
        if span is None:
            return Evidence(UNCONFIRMED, reason="Zitat nicht im Dokument gefunden.")
        start, end = span

    found = numbers(document.text, start=start, end=end)
    if not found:
        return Evidence(UNCONFIRMED, start, end, "An der Fundstelle steht keine Zahl.")
    matching = [number for number in found if matches(value, number)]
    if not matching:
        return Evidence(UNCONFIRMED, start, end, "Die Zahl steht nicht an der Fundstelle.")

    row = document.row_at(start)
    if row is not None and len(found) > 1:
        # A table row prints several periods side by side. Without the column
        # the model could be quoting the prior period.
        if not column:
            return Evidence(
                UNCONFIRMED,
                start,
                end,
                "Zitat nennt mehrere Zahlen, aber keine Spalte.",
            )
        ordinals = _value_ordinal(row, document, value)
        if ordinals is None:
            return Evidence(
                UNCONFIRMED,
                start,
                end,
                "Der Wert ist in der Tabellenzeile nicht eindeutig einer Spalte zuzuordnen.",
            )
        ok, detail = _column(row, document, column, period)
        if not ok:
            return Evidence(UNCONFIRMED, start, end, detail)
        if detail and int(detail) != ordinals:
            return Evidence(
                UNCONFIRMED,
                start,
                end,
                f"Der Wert steht nicht unter „{column}“.",
            )
    elif column and row is not None:
        ok, _ = _column(row, document, column, period)
        if not ok:
            return Evidence(
                UNCONFIRMED, start, end, f"Spalte „{column}“ passt nicht zur Periode {period}."
            )

    if xbrl_value is not None and not _close(value, xbrl_value):
        return Evidence(
            UNCONFIRMED,
            start,
            end,
            "Der Wert weicht um mehr als 0,5 % vom XBRL-Wert ab.",
        )
    return Evidence(CONFIRMED, start, end)


def _close(actual: float, expected: float) -> bool:
    if expected == 0:
        return actual == 0
    return abs(actual - expected) / abs(expected) <= XBRL_TOLERANCE
