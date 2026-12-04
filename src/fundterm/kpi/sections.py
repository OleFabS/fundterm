"""Find the parts of a periodic filing that can supply operating KPIs."""

import re
from bisect import bisect_right
from itertools import groupby, pairwise

from fundterm.kpi.text import Document

ITEM = re.compile(r"^item\s+(\d{1,2}[a-z]?)\b[\s.:\-]*(.*)", re.IGNORECASE)
SECTION_END = re.compile(r"^(?:part [ivx]+\b|signatures?$)", re.IGNORECASE)
TOC_PAGE = re.compile(r"(?:\||\.{2,})\s*(?:[a-z]-?)?\d+\s*$", re.IGNORECASE)
MDA = re.compile(r"management(?:'s)?\s+discussion\s+and\s+analysis", re.IGNORECASE)
OPERATING_TABLE = re.compile(
    r"\b(?:key\s+(?:performance|operating|business)\s+(?:metrics?|indicators?|measures?)"
    r"|operating\s+(?:metrics?|statistics|data|indicators?))\b",
    re.IGNORECASE,
)


def operating_sections(document: Document, form: str) -> list[tuple[int, int]]:
    """Return original text spans for MD&A and separate operating tables."""
    target = {"10-Q": "2", "10-K": "7"}[form]
    starts = list(document.block_starts)
    sections: list[tuple[int, int]] = []
    boundaries: list[tuple[int, str]] = []
    mda_start = None

    for start, end in pairwise(starts):
        block = document.text[start:end].strip()
        match = ITEM.fullmatch(block)
        if TOC_PAGE.search(block) or not (match or SECTION_END.fullmatch(block)):
            continue
        if mda_start is not None:
            sections.append((mda_start, start))
            mda_start = None
        number = match[1].casefold() if match else ""
        boundaries.append((start, number))
        if match and number == target:
            title = match[2].lstrip("| ").strip()
            if MDA.search(title) or not title:
                mda_start = start

    if mda_start is not None:
        sections.append((mda_start, len(document.text)))

    boundary_starts = [start for start, _ in boundaries]
    for table, rows in groupby(document.rows, key=lambda row: row.table):
        if table is None:
            continue
        table_rows = list(rows)
        first, last = table_rows[0].start, table_rows[-1].end
        if any(start <= first < end for start, end in sections):
            continue
        index = bisect_right(boundary_starts, first) - 1
        # The annual Business section can carry separate KPIs. Quarterly Item 1
        # and annual Item 8 carry the statements and notes.
        if index >= 0 and not (form == "10-K" and boundaries[index][1] == "1"):
            continue
        block_index = bisect_right(starts, first) - 1
        caption_start = starts[max(0, block_index - 1)]
        caption = document.text[caption_start:first]
        if OPERATING_TABLE.search(caption) and len(caption) < 500:
            sections.append((caption_start, last))
        elif any(OPERATING_TABLE.search(row.text) for row in table_rows[:3]):
            sections.append((first, last))

    return sorted(sections)
