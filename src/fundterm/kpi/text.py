"""HTML to normalized text for the KPI pipeline.

Two needs shape this module. The evidence check compares a model's quote against
the document, so numbers must survive exactly as printed and a table row must
stay one contiguous line with visible cell separators. The KPI tab highlights
the quote in the original document, so every character of the normalized text
maps back to a position in the source.

Neither need allows deleting characters: markup becomes a space boundary, and
folding (`−` to `-`, non-breaking space to space) rewrites one character in
place. Whitespace is collapsed only at the end, with the offsets carried along.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser

FOLD = {
    # Dashes, including the Unicode minus that filings use for negatives.
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
    "―": "-",
    "−": "-",
    "﹣": "-",
    "－": "-",
    # Spaces and zero-width characters.
    " ": " ",
    " ": " ",
    " ": " ",
    " ": " ",
    "​": " ",
    "‌": " ",
    "‍": " ",
    "﻿": " ",
    # Curly quotes.
    "‘": "'",
    "’": "'",
    "‚": "'",
    "‛": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "‟": '"',
}
BLOCK = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "table",
    "section",
    "article",
    "header",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}
CELL_SEPARATOR = " | "
LABEL_FOOTNOTE = re.compile(r"\s*\(\d+\)\s*$")
ORDINAL_QUARTERS = ("first", "second", "third", "fourth")
ORDINAL_QUARTER = r"(?:first|second|third|fourth)[ -]quarter"
WEEK_COUNT = r"\d+|four|five|twelve|sixteen|twenty[ -]four|thirty[ -]six|fifty[ -](?:two|three)"
WEEK_DURATION = re.compile(rf"\b(?P<weeks>{WEEK_COUNT})[ -]weeks?\b", re.IGNORECASE)
QUARTER_WEEKS = {"12", "16", "twelve", "sixteen"}
WEEK_COLUMN = rf"(?:{WEEK_COUNT})[ -]weeks?(?: ended)?"
PERIOD = re.compile(
    r"(?:"
    r"FY\s*\d{2,4}"
    r"|Q[1-4]\s*(?:FY\s*)?'?\s*\d{2,4}(?:\s*Forecast)?"
    rf"|{ORDINAL_QUARTER}\s+(?:19|20)\d{{2}}"
    r"|[1-4]Q\d{2}"
    r"|(?:19|20)\d{2}"
    rf"|{WEEK_COLUMN}(?: .+)?"
    r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?(?:\s*(?:19|20)\d{2})?"
    r")",
    re.IGNORECASE,
)


def fold(text: str) -> str:
    """Fold one text run without changing its length.

    NFKC is applied per character and only kept when the result is still one
    character, so superscript digits and fullwidth punctuation fold while
    ligatures that would expand are left alone.
    """
    out = []
    for char in text:
        if char in FOLD:
            out.append(FOLD[char])
            continue
        if char.isspace():
            out.append(" ")
            continue
        normal = unicodedata.normalize("NFKC", char)
        out.append(normal if len(normal) == 1 else char)
    return "".join(out)


def normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class Cell:
    text: str
    start: int
    end: int
    mark: str = ""
    grid_start: int = 0
    colspan: int = 1

    def overlaps(self, other: "Cell") -> bool:
        return (
            self.grid_start < other.grid_start + other.colspan
            and other.grid_start < self.grid_start + self.colspan
        )


@dataclass
class Row:
    cells: list[Cell] = field(default_factory=list)
    start: int = 0
    end: int = 0
    # The row exactly as it appears in `Document.text`, so a quote that spans
    # several cells can be located with `str.find`.
    mark: str = ""
    table: int | None = None
    grid_width: int = 0

    @property
    def text(self) -> str:
        return self.mark or CELL_SEPARATOR.join(cell.text for cell in self.cells if cell.text)

    @property
    def labels(self) -> dict[int, str]:
        """Column index to header label."""
        return {index: cell.text for index, cell in enumerate(self.cells)}

    def column_of(self, index: int) -> int | None:
        """Which cell of this row a normalized-text index falls in."""
        for number, cell in enumerate(self.cells):
            if cell.start <= index < cell.end:
                return number
        return None


@dataclass
class Document:
    html: str
    text: str
    offsets: tuple[int | None, ...]
    rows: list[Row]
    block_starts: tuple[int, ...] = ()

    def raw_span(self, start: int, end: int) -> tuple[int, int]:
        """Map a range in `text` back to the source document.

        Synthesized characters (the ` | ` separators) have no source position;
        the span covers the real characters around them.
        """
        positions = [
            position
            for index in range(max(0, start), min(end, len(self.text)))
            if (position := self.offsets[index]) is not None
        ]
        if not positions:
            return (0, 0)
        return (positions[0], positions[-1] + 1)

    def row_at(self, index: int) -> Row | None:
        for row in self.rows:
            if row.start <= index < row.end:
                return row
        return None

    def preceding_rows(self, row: Row) -> list[Row]:
        # Whitespace collapse can map a trailing cell space and the following
        # row start to the same offset. Keep that one-character overlap.
        return [
            item
            for item in self.rows
            if item.table == row.table and item.start < row.start and item.end <= row.start + 1
        ]

    def header_rows(self, row: Row, limit: int = 40) -> list[Row]:
        """The header rows of the table that `row` belongs to.

        A header row holds only labels and names at least one period. The walk
        starts at the nearest such row above `row` and collects every label row
        between it and the data row, since the unit line ("in millions") often
        sits in a row of its own there.
        """
        above = self.preceding_rows(row)[-limit:]
        for position in range(len(above) - 1, -1, -1):
            candidate = above[position]
            if not is_header_row(candidate):
                continue
            if not any(PERIOD.search(cell.text) for cell in candidate.cells):
                continue
            tail = [item for item in above[position + 1 :] if is_header_row(item)]
            return [candidate, *tail]
        return []


_DraftCell = tuple[str, int, int, int | None, int, int]


class _Draft:
    """A builder that records normalized text next to its source positions."""

    def __init__(self) -> None:
        self.chars: list[str] = []
        self.sources: list[int | None] = []
        self.rows: list[tuple[int | None, list[_DraftCell], int]] = []
        self.boundaries: list[int] = []
        self.tables: list[int] = []
        self.row: list[_DraftCell] | None = None
        self.cell_start: int | None = None
        self.grid_width = 0
        self.colspan = 1
        self.cell_separator: int | None = None
        self.cell_written = False
        self.cell_text: list[str] = []
        self.skip = 0

    def text(self, value: str, start: int) -> None:
        for offset, char in enumerate(fold(value)):
            if self.cell_start is not None:
                if not self.cell_written and self.cell_separator is not None:
                    for mark in CELL_SEPARATOR:
                        self.chars.append(mark)
                        self.sources.append(self.cell_separator)
                    self.cell_start = len(self.chars) - len(CELL_SEPARATOR)
                    self.cell_written = True
                self.cell_text.append(char)
            self.chars.append(char)
            self.sources.append(start + offset)

    def boundary(self, position: int, *, block: bool = True) -> None:
        if block and self.cell_start is None:
            self.boundaries.append(len(self.chars))
        self.chars.append(" ")
        self.sources.append(position)

    def open_row(self) -> None:
        if self.row is None:
            self.row = []
            self.grid_width = 0

    def close_row(self) -> None:
        if self.row:
            self.rows.append((self.tables[-1] if self.tables else None, self.row, self.grid_width))
        self.row = None

    def open_cell(self, separator: int | None = None, colspan: int = 1) -> None:
        """Start a cell. `separator` is the source index of its opening tag.

        It is recorded so the cell range in the normalized text can include the
        ` | ` separator before it; every character of the cell then maps to a
        real position in the source and a click can find its paragraph.
        """
        self.open_row()
        assert self.row is not None
        # The separator is written lazily: an empty cell must not leave a
        # dangling ` | ` behind, or the row would no longer match the text.
        self.colspan = colspan
        self.cell_separator = separator
        self.cell_start = len(self.chars)
        self.cell_written = False
        self.cell_text = []

    def close_cell(self) -> None:
        """Record the cell's text and its first and last character in `chars`."""
        if self.cell_start is None or self.row is None:
            return
        text = normalize_whitespace("".join(self.cell_text))
        if text:
            if not self.row and not is_number_cell(text):
                raw_label = "".join(self.chars[self.cell_start :])
                if marker := LABEL_FOOTNOTE.search(raw_label):
                    marker_start = self.cell_start + marker.start()
                    self.chars[marker_start:] = [" "] * (len(self.chars) - marker_start)
                    text = normalize_whitespace(raw_label[: marker.start()])
            self.row.append(
                (
                    text,
                    self.cell_start,
                    len(self.chars),
                    self.cell_separator,
                    self.grid_width,
                    self.colspan,
                )
            )
        self.grid_width += self.colspan
        self.cell_start = None
        self.cell_separator = None
        self.cell_written = False


class _Parser(HTMLParser):
    """Feeds text, row and cell boundaries into a `_Draft` in source order."""

    def __init__(self, draft: _Draft) -> None:
        super().__init__(convert_charrefs=False)
        self.draft = draft
        self.position = 0

    def _advance(self, length: int) -> int:
        start = self.position
        self.position += length
        return start

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        start = self._advance(len(self.get_starttag_text() or ""))
        if tag in {"script", "style"}:
            self.draft.skip += 1
            return
        if self.draft.skip:
            return
        if tag == "table":
            self.draft.tables.append(start)
        if tag == "tr":
            self.draft.boundary(start)
            self.draft.open_row()
        elif tag in {"td", "th"}:
            separator = start if self.draft.row else None
            span = dict(attrs).get("colspan") or "1"
            colspan = max(1, int(span)) if re.fullmatch(r"[0-9]{1,4}", span) else 1
            self.draft.open_cell(separator, colspan)
        elif tag in BLOCK:
            self.draft.boundary(start, block=tag != "br")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        start = self._advance(len(self.get_starttag_text() or ""))
        if not self.draft.skip and tag == "br":
            self.draft.boundary(start, block=False)

    def handle_endtag(self, tag: str) -> None:
        start = self._advance(len(f"</{tag}>"))
        if tag in {"script", "style"}:
            self.draft.skip = max(0, self.draft.skip - 1)
            return
        if self.draft.skip:
            return
        if tag in {"td", "th"}:
            self.draft.close_cell()
        elif tag == "tr":
            self.draft.close_cell()
            self.draft.close_row()
            self.draft.boundary(start)
        elif tag in BLOCK:
            if tag == "table" and self.draft.tables:
                self.draft.tables.pop()
            self.draft.boundary(start)

    def handle_data(self, data: str) -> None:
        start = self._advance(len(data))
        if not self.draft.skip:
            self.draft.text(data, start)

    def handle_entityref(self, name: str) -> None:
        start = self._advance(len(name) + 2)
        if not self.draft.skip:
            self.draft.text(unescape(f"&{name};"), start)

    def handle_charref(self, name: str) -> None:
        start = self._advance(len(name) + 3)
        if not self.draft.skip:
            self.draft.text(unescape(f"&#{name};"), start)

    def handle_comment(self, _: str) -> None:
        self._advance(len(self.get_starttag_text() or "") or 4)

    def handle_decl(self, decl: str) -> None:
        self._advance(len(decl) + 2)

    def handle_pi(self, data: str) -> None:
        self._advance(len(data) + 2)

    def unknown_decl(self, data: str) -> None:
        self._advance(len(data) + 4)


def parse(html: str) -> Document:
    draft = _Draft()
    parser = _Parser(draft)
    parser.feed(html)
    parser.close()
    draft.close_cell()
    draft.close_row()
    text, offsets, index_map = _collapse(draft)

    def position(raw_index: int) -> int:
        """Where the character at a raw index lands in the normalized text."""
        return index_map[raw_index] if raw_index < len(index_map) else len(text)

    rows = []
    for table, draft_cells, grid_width in draft.rows:
        cells = []
        for label, first, last, separator, grid_start, colspan in draft_cells:
            start = position(first)
            # Include the separator owned by this cell so the range in `text`
            # covers ` | value` and a click on it always finds the row.
            if separator is not None:
                start = min(start, position(separator))
            end = max(position(last - 1) + 1, start)
            cells.append(
                Cell(
                    text=label,
                    start=start,
                    end=end,
                    mark=text[start:end].strip(" "),
                    grid_start=grid_start,
                    colspan=colspan,
                )
            )
        row = Row(
            cells=cells, start=cells[0].start, end=cells[-1].end, table=table, grid_width=grid_width
        )
        # The exact text of the row, so `Document.text.find(row.mark)` works.
        row.mark = text[row.start : row.end].strip(" ")
        rows.append(row)
    block_starts = tuple(sorted({index_map[index] for index in draft.boundaries}))
    return Document(html=html, text=text, offsets=offsets, rows=rows, block_starts=block_starts)


def _collapse(draft: _Draft) -> tuple[str, tuple[int | None, ...], list[int]]:
    """Collapse whitespace runs while keeping positions.

    `offsets` maps every character of the normalized text to its source index
    (or None for a synthesized cell separator). `index_map` maps every raw
    character index, including dropped ones, to the normalized index.
    """
    text: list[str] = []
    offsets: list[int | None] = []
    index_map = [0] * len(draft.chars)
    pending: int | None = None
    for index, char in enumerate(draft.chars):
        if char.isspace():
            if pending is None:
                pending = index
            index_map[index] = len(text)
            continue
        if pending is not None:
            if text:
                text.append(" ")
                offsets.append(draft.sources[pending])
            pending = None
        index_map[index] = len(text)
        text.append(char)
        offsets.append(draft.sources[index])
    return "".join(text), tuple(offsets), index_map


def label_count(row: Row) -> int:
    return sum(not is_number_cell(cell.text) for cell in row.cells)


def is_header_row(row: Row) -> bool:
    """True when no cell of the row holds a figure other than a period label."""
    return all(
        not is_number_cell(cell.text) or PERIOD.fullmatch(cell.text.strip()) is not None
        for cell in row.cells
    )


def is_data_row(row: Row) -> bool:
    """True when the row carries at least one figure that is not a period."""
    return any(
        is_number_cell(cell.text) and PERIOD.fullmatch(cell.text.strip()) is None
        for cell in row.cells
    )


def is_number_cell(text: str) -> bool:
    """True for a cell that holds a figure, currency or percent symbol."""
    cleaned = text.strip().strip("$%()\u20ac\u00a3").replace(",", "").replace("-", "")
    return bool(cleaned) and cleaned.replace(".", "").isdigit()


def table_lines(html: str) -> list[str]:
    """Readable table rows: one line per row, cells separated by `|`."""
    return [row.text for row in parse(html).rows if row.text]
