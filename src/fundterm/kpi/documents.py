"""Finding the quarter's earnings document.

Rules (KTD15):

- An 8-K qualifies only with Item 2.02 (results of operations). Its exhibit is
  the `EX-99.1` file from the filing index, falling back to a filename match on
  `ex99` and then `EX-99.2`.
- A 10-Q or 10-K uses its primary document.
- A 6-K is used only if it is a results announcement. The header check runs on
  keywords first; a 6-K that neither matches nor clearly is something else goes
  to the model for classification.
- A PDF or image exhibit is stored as unsupported rather than skipped silently.

The stored document keeps the raw HTML, the normalized text, and the mapping
between them, so a verified quote can be highlighted in the original.
"""

import re
from dataclasses import dataclass
from datetime import date

from fundterm.kpi.text import Document, Row, parse
from fundterm.providers.sec.client import SecClient
from fundterm.services.company import base_form

RESULTS_FORMS = {"8-K"}
PERIODIC_FORMS = {"10-Q", "10-K", "20-F"}
EXHIBIT_TYPES = ("EX-99.1", "EX-99.2")
UNSUPPORTED_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff")
RESULT_WORDS = re.compile(
    r"\b(results? of operations|financial results?|revenues?|quarterly results?|"
    r"earnings|operating and financial review)\b",
    re.IGNORECASE,
)
NON_RESULT_WORDS = re.compile(
    r"\b(annual general meeting|notice of meeting|appointment of|resignation of|"
    r"share repurchase|dividend declaration|voting results)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Filing:
    accession: str
    form: str
    filed: str
    cik: str
    items: str = ""
    primary_document: str = ""

    @property
    def base_form(self) -> str:
        return base_form({"form": self.form})

    @property
    def quarter(self) -> str:
        """The calendar quarter this filing reports on.

        An 8-K is filed within days of the quarter's close, a 10-Q up to six
        weeks after it, so the filing month maps to the quarter that has just
        ended. A filing in October reports on the quarter ending in September.
        """
        return quarter_of(self.filed)


@dataclass(frozen=True)
class Source:
    """One document chosen for extraction, before it is downloaded."""

    accession: str
    form: str
    filed: str
    url: str
    document_type: str


@dataclass(frozen=True)
class Unsupported:
    accession: str
    url: str
    reason: str


def earnings_filings(rows: list[dict], limit: int = 8) -> list[Filing]:
    """The quarterly earnings filings, newest first.

    An 8-K only counts with Item 2.02. Amendments ("8-K/A") are excluded: the
    original already carried the exhibit, and counting both would produce two
    rows for one quarter.
    """
    selected = []
    for row in rows:
        form = base_form(row)
        accession = row.get("accessionNumber", "")
        items = row.get("items") or ""
        if form == "8-K":
            if "2.02" not in items:
                continue
        elif form not in PERIODIC_FORMS and form != "6-K":
            continue
        if row.get("form", "").endswith("/A"):
            continue
        selected.append(
            Filing(
                accession=accession,
                form=row.get("form", ""),
                filed=row.get("filingDate", ""),
                cik=str(row.get("cik", "")),
                items=items,
                primary_document=row.get("primaryDocument", ""),
            )
        )
    # One filing per quarter: keep the newest when several forms report it.
    unique: dict[str, Filing] = {}
    for filing in sorted(selected, key=lambda item: item.filed, reverse=True):
        unique.setdefault(filing.quarter, filing)
    return list(unique.values())[:limit]


def choose_document(filing: Filing, documents: list[dict]) -> Source | Unsupported:
    """Pick the exhibit that carries the numbers for this filing."""
    candidates = [document for document in documents if document.get("url")]
    if filing.base_form in RESULTS_FORMS:
        typed = [
            document for document in candidates if document.get("type", "").upper() in EXHIBIT_TYPES
        ]
        typed.sort(key=lambda document: EXHIBIT_TYPES.index(document["type"].upper()))
        chosen = typed[0] if typed else _by_filename(candidates)
    elif filing.base_form == "6-K":
        chosen = _by_filename(candidates) or next(
            (document for document in candidates if document is not None), None
        )
        if chosen is None:
            return Unsupported(filing.accession, "", "Kein Dokument im Filing-Index.")
    else:
        chosen = next(
            (
                document
                for document in candidates
                if document.get("name") == filing.primary_document
            ),
            None,
        ) or (candidates[0] if candidates else None)
    if chosen is None:
        return Unsupported(filing.accession, "", "Kein Dokument im Filing-Index.")
    url = chosen["url"]
    if url.lower().endswith(UNSUPPORTED_SUFFIXES):
        return Unsupported(filing.accession, url, "PDF- oder Bilddokument wird nicht ausgewertet.")
    return Source(
        accession=filing.accession,
        form=filing.form,
        filed=filing.filed,
        url=url,
        document_type=chosen.get("type", ""),
    )


def _by_filename(candidates: list[dict]) -> dict | None:
    """Fallback: an exhibit whose filename mentions ex99."""
    for document in candidates:
        name = (document.get("name") or "").lower()
        if name.endswith(UNSUPPORTED_SUFFIXES):
            continue
        if "ex99" in name or "ex-99" in name:
            return document
    return None


def parse_index_rows(html: str) -> list[dict]:
    from fundterm.providers.sec.filings import parse_index

    return parse_index(html)


def classify_6k(text: str) -> str:
    """`results`, `not_results` or `unknown`.

    A 6-K whose header names an unrelated event is not a results announcement.
    One that matches neither pattern goes to the model, since guessing wrong
    would silently drop a quarter or extract from a proxy statement.
    """
    head = text[:2000]
    if NON_RESULT_WORDS.search(head) and not RESULT_WORDS.search(head):
        return "not_results"
    if RESULT_WORDS.search(head):
        return "results"
    return "unknown"


async def fetch_document(sec: SecClient, source: Source | str) -> Document:
    """Download and normalize one SEC document."""
    url = source.url if isinstance(source, Source) else source
    response = await sec.get(url)
    return parse(response.text)


QUARTER_LABEL = re.compile(r"Q(?P<quarter>[1-4])\s*(?:FY\s*)?'?(?P<year>\d{2,4})", re.IGNORECASE)


def _label_key(cell_text: str, month: int | None = None) -> tuple[int, int] | None:
    """The (year, quarter) a header cell names, or None if it names no period.

    A bare year only counts when the table's period-end line says which quarter
    it reports, because "2026" alone could be a year column of an annual table.
    """
    match = QUARTER_LABEL.search(cell_text)
    if match is not None:
        year = int(match.group("year"))
        return (year + 2000 if year < 100 else year, int(match.group("quarter")))
    if month is None:
        return None
    bare = re.fullmatch(r"\s*((?:19|20)\d{2})\s*", cell_text)
    if bare is None:
        return None
    return (int(bare.group(1)), (month - 1) // 3 + 1)


def period_label(document: Document) -> tuple[str, str]:
    """The quarter a filing reports on, taken from its own table header.

    The filing date cannot decide this: a company with a January fiscal year
    files "Q3 FY27" results in November. Headers come in two shapes, and both
    are handled:

    - Every column is labelled ("Q3'25 | Q4'25 | ... | Q4'26 Forecast"). The
      current quarter is the latest label that is not a forecast.
    - Columns are bare years ("2025 | 2026") under a line naming the period end
      ("Three Months Ended September 30,"). The quarter then comes from that
      date, and the current column is the latest year.

    Returns the label and the column header that names it, or empty strings.
    """
    rows = document.rows[:80]
    for position, row in enumerate(rows):
        dated = _dated_header(rows[max(0, position - 3) : position])
        month = dated[0] if dated is not None else None
        labels = [
            (cell.text.strip(), _label_key(cell.text, month))
            for cell in row.cells
            if _label_key(cell.text, month) is not None
        ]
        if not labels:
            continue
        if len(labels) == 1 and len(row.cells) > 1:
            # A merged header cell names the table's period, not one column.
            continue
        current = [
            (text, key)
            for text, key in labels
            if key is not None and "forecast" not in text.casefold()
        ]
        if not current:
            continue
        if dated is not None and month is not None:
            _, quarter = dated
            year = max(key[0] for _, key in current)
            column = next((text for text, key in current if key[0] == year), str(year))
            return f"{year}-Q{quarter}", column
        text, _ = max(current, key=lambda item: item[1] or (0, 0))
        return " ".join(text.split()), text
    return "", ""


MONTHS = {
    name: index
    for index, name in enumerate(
        (
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ),
        start=1,
    )
}
PERIOD_END = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?", re.IGNORECASE)


def _dated_header(rows: list[Row]) -> tuple[int, int] | None:
    """The (month, quarter) of a "Three Months Ended September 30," line."""
    for row in rows:
        match = PERIOD_END.search(row.text)
        if match and (
            "months ended" in row.text.casefold() or "quarter ended" in row.text.casefold()
        ):
            month = MONTHS[match.group(1).title()]
            return month, (month - 1) // 3 + 1
    return None


def quarter_of(filed: str) -> str:
    """Calendar quarter label for a filing date, used as the KPI period key.

    A filing always lands in the month after the quarter it reports on, so the
    filing month belongs to the previous quarter.
    """
    day = date.fromisoformat(filed[:10])
    month = day.month - 1 or 12
    year = day.year if day.month > 1 else day.year - 1
    return f"{year}-Q{(month - 1) // 3 + 1}"
