"""The deterministic evidence check (KTD9).

A model's number is trusted only when every step passes:

1. The quote is found in the normalized document text, exactly or with a fuzzy
   comparison of at least 95.
2. The number the model reported appears in that quote, read with the scale from
   its own suffix or the table heading.
3. a table value must sit in the column for the requested quarter.
   A year label requires a quarterly duration heading in the same table.
4. A value with a matching XBRL fact must agree with it within 0.5%.

Any failed step yields "unbestaetigt". Nothing here repairs a model value: the
check can only accept or reject.
"""

import re
from dataclasses import dataclass, replace

from rapidfuzz import fuzz, process

from fundterm.kpi.documents import YEAR, quarter_end_of, quarterly_year_end
from fundterm.kpi.numbers import Number, matches, numbers
from fundterm.kpi.text import (
    LABEL_FOOTNOTE,
    Document,
    Row,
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
SENTENCE_BREAK = re.compile(r"[.!?]\s+")
PER_SHARE = re.compile(r"\b(per share|eps|earnings per share)\b", re.IGNORECASE)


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


def _figures(text: str, start: int, end: int, per_share: bool) -> list[Number]:
    """The figures at a span, with a per-share row read at face value."""
    found = numbers(text, start=start, end=end)
    if not per_share:
        return found
    return [_at_face_value(number) for number in found]


def _column_matches(
    row: Row, document: Document, column: str, period: str, matching: list[Number], period_end: str
) -> str:
    """Tie the evidence number to a data cell and its quarterly header."""
    if not column:
        return "Die Tabellenzeile nennt keine Spalte."
    wanted = normalize_whitespace(column).casefold()
    if "forecast" in wanted or (
        not (period_end and YEAR.fullmatch(wanted)) and not header_names_period(column, period)
    ):
        return f"Der Spaltenkopf „{column}“ nennt nicht die Periode {period}."

    # Currency and percent signs can occupy their own cells in SEC HTML.
    data_cells = [
        index
        for index, cell in enumerate(row.cells)
        if index and cell.text.strip() not in {"$", "%", "€", "£"}
    ]
    matching_cells = [row.column_of(number.start) for number in matching]
    if len(set(matching_cells)) != len(matching_cells):
        return "Der Wert ist in der Tabellenzelle nicht eindeutig."
    for header in document.header_rows(row):
        labels = [cell for cell in header.cells if VALUE_COLUMN.fullmatch(cell.text)]
        years = [cell for cell in labels if YEAR.fullmatch(cell.text)]
        for index, label in enumerate(labels):
            if normalize_whitespace(label.text).casefold() != wanted:
                continue
            if label in years:
                end = quarterly_year_end(document, header, years, years.index(label))
                if not end or (end != period_end if period_end else quarter_end_of(end) != period):
                    continue
            if header.grid_width == row.grid_width:
                for cell in matching_cells:
                    if cell is not None and [
                        item for item in labels if item.overlaps(row.cells[cell])
                    ] == [label]:
                        return ""
            elif index < len(data_cells) and data_cells[index] in matching_cells:
                return ""
    return f"Der Wert steht nicht unter „{column}“ in der Periode {period}."


def _forecast_quote(document: Document, start: int, end: int) -> bool:
    """Check the source sentence even when the quote omits the forecast marker.

    A same-sentence comparison such as "above our guidance of $X" also
    rejects the reported value. This can lose a hit but cannot confirm a forecast.
    """
    sentence_start = 0
    for boundary in SENTENCE_BREAK.finditer(document.text, 0, start):
        sentence_start = boundary.end()
    boundary = SENTENCE_BREAK.search(document.text, max(start, end - 1))
    sentence_end = boundary.start() if boundary else len(document.text)
    return FORECAST.search(document.text, sentence_start, sentence_end) is not None


def _comparative_quote(document: Document, start: int, end: int, value: float) -> str:
    """The reason a prose figure is another period's, or an empty string.

    A quoted sentence prints the current figure next to a comparative one
    ("$12.9 billion, compared to $11.5 billion in the prior-year quarter"). The
    marker may follow the figure ("in the prior-year quarter") or precede it
    ("prior-year revenue of $11.5 billion"), so the text on both sides counts.
    """
    found = numbers(document.text, start=start, end=end)
    for index, number in enumerate(found):
        if not matches(value, number):
            continue
        previous_end = found[index - 1].end if index else start
        next_start = found[index + 1].start if index + 1 < len(found) else end
        lead = document.text[previous_end : number.start]
        trail = document.text[number.end : next_start]
        if COMPARATIVE.search(lead) or COMPARATIVE.search(trail):
            return "Die Zahl ist im Zitat als Vergleichsperiode gekennzeichnet."
    return ""


def _per_share(row: Row | None) -> bool:
    """Does the row label mark a per-share figure?

    "Diluted EPS" under a heading "in millions except per share data" is
    printed per share; scaling it by a million would make it unconfirmable.
    """
    if row is None or not row.cells:
        return False
    return PER_SHARE.search(row.cells[0].text) is not None


def _at_face_value(number: Number) -> Number:
    """The figure with the table's unit heading removed (a per-share amount)."""
    if number.scale == 1.0:
        return number
    return replace(number, scale=1.0, place=number.place / number.scale)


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
    period_end: str = "",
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

    row = document.row_at(start)
    per_share = _per_share(row)
    figure_start = max(start, row.cells[0].end) if row is not None else start
    found = _figures(document.text, figure_start, end, per_share)
    if not found:
        return Evidence(UNCONFIRMED, start, end, "An der Fundstelle steht keine Zahl.")
    matching = [number for number in found if matches(value, number)]
    if not matching:
        return Evidence(UNCONFIRMED, start, end, "Die Zahl steht nicht an der Fundstelle.")

    if row is not None:
        detail = _column_matches(row, document, column, period, matching, period_end)
        if detail:
            return Evidence(UNCONFIRMED, start, end, detail)
    elif _forecast_quote(document, start, end):
        return Evidence(UNCONFIRMED, start, end, "Die Zahl steht in einer Prognose.")
    elif len(found) > 1:
        # Prose with two figures ("$12.9 billion, compared to $11.5 billion"):
        # there is no column to name, so the sentence itself must separate the
        # current figure from the comparative one.
        detail = _comparative_quote(document, start, end, value)
        if detail:
            return Evidence(UNCONFIRMED, start, end, detail)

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
