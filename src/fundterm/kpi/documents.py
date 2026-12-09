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

from fundterm import text
from fundterm.kpi.text import (
    ORDINAL_QUARTER,
    ORDINAL_QUARTERS,
    QUARTER_WEEKS,
    WEEK_DURATION,
    Cell,
    Document,
    Row,
    is_header_row,
    normalize_whitespace,
    parse,
)
from fundterm.providers.sec.client import SecClient
from fundterm.providers.sec.normalize import nominal_fiscal_year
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
    # SEC "Period of Report": the end of the period the filing covers. It is the
    # reliable signal; the filing date is only a fallback.
    report_date: str = ""

    @property
    def base_form(self) -> str:
        return base_form({"form": self.form})

    @property
    def quarter(self) -> str:
        """Calendar quarter of a periodic report's SEC period end."""
        if self.report_date and self.base_form in PERIODIC_FORMS:
            return quarter_end_of(self.report_date)
        return ""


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


def earnings_filings(
    rows: list[dict],
    limit: int = 8,
    *,
    prefer_results: bool = False,
) -> list[Filing]:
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
                report_date=row.get("reportDate", "") or "",
            )
        )
    if not prefer_results:
        return sorted(selected, key=lambda item: item.filed, reverse=True)[:limit]
    # Periodic filings describe an already closed quarter. Rank by its end
    # so a later-filed 10-Q/10-K cannot preempt the earnings release.
    return sorted(
        selected,
        key=lambda item: (
            (item.report_date or item.filed) if item.base_form in PERIODIC_FORMS else item.filed,
            item.base_form in RESULTS_FORMS,
        ),
        reverse=True,
    )[:limit]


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
            return Unsupported(filing.accession, "", text.NO_DOCUMENT_IN_THE_FILING_INDEX)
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
        return Unsupported(filing.accession, "", text.NO_DOCUMENT_IN_THE_FILING_INDEX)
    url = chosen["url"]
    if url.lower().endswith(UNSUPPORTED_SUFFIXES):
        return Unsupported(filing.accession, url, text.PDF_AND_IMAGE_DOCUMENTS_ARE_UNSUPPORTED)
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


QUARTER_LABEL = re.compile(
    r"(?:Q(?P<prefix>[1-4])\s*(?:FY\s*)?'?(?P<year>\d{2,4})"
    r"|(?P<suffix>[1-4])Q(?P<short_year>\d{2}))",
    re.IGNORECASE,
)
ORDINAL_LABEL = re.compile(rf"(?P<ordinal>{ORDINAL_QUARTER}) (?P<year>20\d{{2}})", re.IGNORECASE)
EARNINGS_TITLE = re.compile(
    rf"\bEARNINGS RELEASE (?:- )?({ORDINAL_QUARTER} 20\d{{2}}) RESULTS\b", re.IGNORECASE
)
RESULTS_TITLE = re.compile(r"\b(Q[1-4]\s*(?:FY\s*)?'?\d{2,4})\s+results\b", re.IGNORECASE)


def fiscal_quarter(label: str) -> str:
    """Canonical fiscal period from an explicit quarter label."""
    match = QUARTER_LABEL.fullmatch(label)
    if match:
        year = int(match["year"] or match["short_year"])
        if year < 100:
            year += 2000
        return f"{year}-Q{match['prefix'] or match['suffix']}"
    ordinal = ORDINAL_LABEL.fullmatch(label)
    if ordinal:
        name = re.split(r"[ -]", ordinal["ordinal"].casefold())[0]
        return f"{ordinal['year']}-Q{ORDINAL_QUARTERS.index(name) + 1}"
    return ""


def period_label(document: Document) -> tuple[str, str]:
    """Return the reported quarter and the printed column label."""
    label, column, _ = document_period(document)
    return label, column


def document_period(document: Document) -> tuple[str, str, str]:
    """Return the reported label, column and exact end date when printed."""
    weekly_end = weekly_quarter_end(document)
    weekly_title = WEEKLY_RESULTS.search(document.text[:800])
    if weekly_end and weekly_title:
        ordinal = re.split(r"[ -]", weekly_title["quarter"].casefold())[0]
        quarter = ORDINAL_QUARTERS.index(ordinal) + 1
        fiscal_year = WEEKLY_FISCAL_YEAR.match(document.text, weekly_title.end())
        label = f"{fiscal_year['year']}-Q{quarter}" if fiscal_year else ""
        return label, "", weekly_end
    title = EARNINGS_TITLE.search(document.text[:500])
    if title:
        return fiscal_quarter(title[1]), "", ""
    for row in document.rows[:80]:
        if not is_header_row(row):
            continue
        labels = [cell.text for cell in row.cells if fiscal_quarter(cell.text)]
        if labels:
            column = max(labels, key=fiscal_quarter)
            return column, column, ""
        years = [cell for cell in row.cells if YEAR.fullmatch(cell.text)]
        dated = [
            (end, year.text)
            for index, year in enumerate(years)
            if (end := quarterly_year_end(document, row, years, index))
        ]
        if dated:
            end, year = max(dated)
            return quarter_end_of(end), year, end
    # A regional year header can be dated only by its adjacent quarterly caption.
    for row in document.rows:
        years = [cell for cell in row.cells if YEAR.fullmatch(cell.text)]
        if len(years) != 6:
            continue
        dates = [
            quarterly_year_end(document, row, years, index, region="worldwide")
            for index in range(2)
        ]
        if end := max(dates):
            return quarter_end_of(end), f"WORLDWIDE | {end[:4]}", ""
    head = document.text[:800]
    headline = RESULTS_PERIOD.search(head)
    if headline and (end := dated_end(headline[0])):
        return "", "", end
    short_title = RESULTS_TITLE.search(head)
    if short_title:
        return short_title[1], "", ""
    return "", "", ""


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


DATED_END = re.compile(PERIOD_END.pattern + r"\s*((?:19|20)\d{2})", re.IGNORECASE)
RESULTS_PERIOD = re.compile(
    rf"\bresults\s+(?:for\s+)?(?:the\s+)?{ORDINAL_QUARTER}"
    rf"(?:\s+and\s+(?:the\s+)?(?:full|fiscal)\s+year)?\s+ended\s+{DATED_END.pattern}",
    re.IGNORECASE,
)
WEEKLY_RESULTS = re.compile(
    rf"\breports? (?P<quarter>{ORDINAL_QUARTER})",
    re.IGNORECASE,
)

WEEKLY_FISCAL_YEAR = re.compile(
    r"\s+(?:(?:and|year-to-date|operating|results|of|for|the)\s+)*"
    r"fiscal\s+(?:year\s+)?(?P<year>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)


def dated_end(label: str) -> str:
    match = DATED_END.search(label)
    if not match:
        return ""
    try:
        return date(int(match[3]), MONTHS[match[1].title()], int(match[2])).isoformat()
    except ValueError:
        return ""


def weekly_quarter_end(document: Document) -> str:
    """Read the date from a quarterly release that reports in weeks."""
    head = document.text[:800]
    if not WEEKLY_RESULTS.search(head):
        return ""
    if not any(
        match["weeks"].casefold() in QUARTER_WEEKS for match in WEEK_DURATION.finditer(head)
    ):
        return ""
    _, marker, ending = head.casefold().partition(" ended ")
    return dated_end(ending) if marker else ""


def fiscal_year_end_period(end: str, fiscal_year_end: str, annual_dates: set[str]) -> str:
    """Match an annual filing date to the nominal fiscal close."""
    if end not in annual_dates:
        return ""
    try:
        day = date.fromisoformat(end)
    except ValueError:
        return ""
    year = nominal_fiscal_year(day, fiscal_year_end)
    return f"{year}-Q4" if year is not None else ""


YEAR = re.compile(r"(?:19|20)\d{2}")
DURATION = re.compile(r"\b(?:(?:\w+|\d+) months?|quarters?|years?) ended\b", re.IGNORECASE)
QUARTER_DURATION = re.compile(r"\b(?:three months|3 months|quarter) ended\b", re.IGNORECASE)


REVENUE_QUARTER_CAPTION = re.compile(
    rf"\bREVENUES (?P<quarter>{ORDINAL_QUARTER}) (?P<current>20\d{{2}}) "
    r"(?:and )?(?P<prior>20\d{2}) (?:- )?\(UNAUDITED\)\s*$",
    re.IGNORECASE,
)


def quarterly_year_end(
    document: Document,
    header: Row,
    labels: list[Cell],
    index: int,
    *,
    region: str = "",
    period_end: str = "",
    duration_label: str = "",
) -> str:
    """Resolve a year column using its duration group in the same table."""
    for row in reversed(document.preceding_rows(header)[-3:]):
        groups = [cell for cell in row.cells if DURATION.search(cell.text)]
        if not groups:
            continue
        if row.grid_width == header.grid_width:
            covering = [group for group in groups if group.overlaps(labels[index])]
            if len(covering) != 1:
                return ""
            group = covering[0].text
        else:
            width, remainder = divmod(len(labels), len(groups))
            if remainder or not width:
                return ""
            group = groups[index // width].text
        match = PERIOD_END.search(group)
        if region or not match or not QUARTER_DURATION.search(group):
            return ""
        if duration_label and normalize_whitespace(group).casefold().rstrip(",") != duration_label:
            return ""
        try:
            return date(
                int(labels[index].text), MONTHS[match[1].title()], int(match[2])
            ).isoformat()
        except ValueError:
            return ""
    # Pfizer places the duration above the table and repeats years by geography.
    # Require the adjacent caption and the region that actually covers the cell.
    if duration_label:
        return ""
    above = document.preceding_rows(header)
    if (
        len(above) != 1
        or above[0].grid_width != header.grid_width
        or [cell.text.casefold() for cell in above[0].cells]
        != ["worldwide", "united states", "total international"]
    ):
        return ""
    year_cell = labels[index]
    regions = [cell.text.casefold() for cell in above[0].cells if cell.overlaps(year_cell)]
    if regions != [region]:
        return ""
    first = above[0].start
    previous_end = max((row.end for row in document.rows if row.end <= first), default=0)
    caption = REVENUE_QUARTER_CAPTION.search(document.text[max(previous_end, first - 160) : first])
    if not caption or year_cell.text not in {caption["current"], caption["prior"]}:
        return ""
    ordinal = re.split(r"[ -]", caption["quarter"].casefold())[0]
    quarter = ORDINAL_QUARTERS.index(ordinal) + 1
    if period_end and quarter_end_of(period_end) == f"{year_cell.text}-Q{quarter}":
        return period_end
    month, day = [(3, 31), (6, 30), (9, 30), (12, 31)][quarter - 1]
    return date(int(year_cell.text), month, day).isoformat()


def quarter_of(filed: str) -> str:
    """Calendar quarter label for a filing date, used as the KPI period key.

    The filing date alone is a weak signal. A filing reports the latest quarter
    that had already ended when it was filed: a filing on 2026-11-04 reports
    the quarter ending September 30. "The month before the filing month" instead
    names the wrong quarter whenever a company files in the second or third
    month after a quarter end. The SEC period end (`Filing.quarter`) beats both
    and is preferred whenever it is known; this is the fallback.
    """
    day = date.fromisoformat(filed[:10])
    ends = [(3, 1), (6, 2), (9, 3), (12, 4)]
    earlier = [(month, quarter) for month, quarter in ends if month < day.month]
    if earlier:
        _, quarter = earlier[-1]
        return f"{day.year}-Q{quarter}"
    return f"{day.year - 1}-Q4"


def quarter_end_of(report_date: str) -> str:
    """The quarter a period end belongs to: 2026-09-30 is 2026-Q3."""
    day = date.fromisoformat(report_date[:10])
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
