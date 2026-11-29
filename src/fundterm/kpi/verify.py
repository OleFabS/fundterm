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
from bisect import bisect_right
from dataclasses import dataclass, replace
from itertools import takewhile

from rapidfuzz import fuzz, process

from fundterm.kpi.documents import (
    YEAR,
    dated_end,
    quarter_end_of,
    quarterly_year_end,
    weekly_quarter_end,
)
from fundterm.kpi.numbers import OIL_THOUSANDS, Number, heading_scale, matches, numbers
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
SENTENCE_BREAK = re.compile(r"[.!?]\s+")
PER_SHARE = re.compile(r"\b(per (?:common )?share|eps)\b", re.IGNORECASE)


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
    first = above[0] if above else row
    before = bisect_right(document.block_starts, first.start) - 1
    if before > 0:
        start, end = document.block_starts[before - 1 : before + 1]
        caption = document.text[start:end].strip()
        if re.match(r"^\(?\s*(?:(?:[A-Za-z]+\s+)?in\s+|[$€£])", caption, re.IGNORECASE):
            return heading_scale(caption) or 1.0
    return 1.0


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
        return "Die Tabellenzeile nennt keine Spalte."
    matching_cells = [row.column_of(number.start) for number in matching]
    if len(set(matching_cells)) != len(matching_cells):
        return "Der Wert ist in der Tabellenzelle nicht eindeutig."
    weekly = _weekly_columns(document, row, matching_cells, column, period_end)
    if weekly is not None:
        return "" if weekly else "Der Wert steht nicht in der angeforderten Quartalsspalte."

    wanted = normalize_whitespace(column).casefold()
    region, separator, label_text = wanted.partition(" | ")
    if separator:
        wanted = label_text
        if region != "worldwide" or not YEAR.fullmatch(wanted):
            return "Der regionale Spaltenkopf nennt keine weltweite Jahresspalte."
    else:
        region = ""
    if re.fullmatch(r"fy\s*\d{2,4}", wanted):
        return "Der Spaltenkopf bezeichnet ein Geschäftsjahr."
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
    return f"Der Wert steht nicht unter „{column}“ in der Periode {period}."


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
            return "Die Zahl ist im Zitat als Vergleichsperiode gekennzeichnet."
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


def _metric_words(text: str) -> set[str]:
    text = re.sub(r"\beps\b", "earnings per share", text.casefold())
    text = re.sub(r"\bmonthly active platform consumers\b", "mapcs", text)
    return set(re.findall(r"[^\W_]+", text)) - {"a", "an", "the", "of", "and"}


def _row_context(document: Document, row: Row, label: Cell) -> set[str]:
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
    return _metric_words(
        " ".join([label.text, section, heading, *(h.text for h in headers if len(h.cells) > 1)])
    )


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
    require_quarterly_prose: bool = False,
) -> Evidence:
    section, separator, _ = kpi_name.partition(":")
    lookup = row_label
    if row_label and separator and ":" not in row_label:
        lookup = f"{section}: {row_label}"
    located = locate_row(document, lookup) if lookup else None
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
                reason="Zitat nicht im Dokument gefunden."
                if quote
                else "Die Zeile steht nicht im Dokument.",
            )
        start, end = span

    row = located or document.row_at(start)
    if located is None and any(
        item.start < end and start < item.end and item is not row for item in document.rows
    ):
        return Evidence(UNCONFIRMED, start, end, "Das Zitat überschreitet eine Tabellenzeile.")
    label = _label_cell(row) if row is not None else None
    sentence = _source_sentence(document, start, end) if row is None else (start, end)
    required = _metric_words(kpi_name)
    if located is not None and label is not None and required:
        missing = required - _row_context(document, located, label)
        if missing:
            words = ", ".join(sorted(missing))
            return Evidence(UNCONFIRMED, start, end, f"Im KPI-Beleg fehlen: {words}.")
    if label is None:
        found = numbers(document.text, start=start, end=end, heading_start=sentence[0])
    else:
        assert row is not None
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
    if not found:
        return Evidence(UNCONFIRMED, start, end, "An der Fundstelle steht keine Zahl.")
    if unit == "%":
        value /= 100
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
    matching = [number for number in found if matches(value, number)]
    if not matching:
        return Evidence(UNCONFIRMED, start, end, "Die Zahl steht nicht an der Fundstelle.")

    if located is None and required:
        contexts = []
        for number in matching:
            left, right = (
                _source_sentence(document, number.start, number.end)
                if row is None
                else (start, end)
            )
            contexts.append(_metric_words(document.text[left:right]))
        missing = min((required - context for context in contexts), key=len)
        if missing:
            words = ", ".join(sorted(missing))
            return Evidence(UNCONFIRMED, start, end, f"Im KPI-Beleg fehlen: {words}.")
    if row is not None:
        detail = _column_matches(row, document, column, period, matching, period_end)
        if detail:
            return Evidence(UNCONFIRMED, start, end, detail)
    else:
        # Also rejects actuals in sentences such as "above our guidance of $X".
        if FORECAST.search(document.text, *sentence):
            return Evidence(UNCONFIRMED, start, end, "Die Zahl steht in einer Prognose.")
        if NON_QUARTERLY.search(document.text, *sentence) or any(
            match["weeks"].casefold() not in QUARTER_WEEKS
            for match in WEEK_DURATION.finditer(document.text, *sentence)
        ):
            return Evidence(
                UNCONFIRMED,
                start,
                end,
                "Die Zahl steht in einem Jahres- oder Mehrquartalszeitraum.",
            )
        if require_quarterly_prose and not (
            re.search(
                r"\b(?:fourth[ -]quarter|q4|(?:16|sixteen)[ -]weeks?)\b",
                document.text[sentence[0] : sentence[1]],
                re.IGNORECASE,
            )
        ):
            return Evidence(UNCONFIRMED, start, end, "Im Jahresbericht fehlt der Quartalsbezug.")
        detail = _comparative_quote(document, *sentence, value, unit)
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
