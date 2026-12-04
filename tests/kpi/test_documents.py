from pathlib import Path

import pytest

from fundterm.kpi.documents import (
    Filing,
    Source,
    Unsupported,
    choose_document,
    classify_6k,
    document_period,
    earnings_filings,
    period_label,
    quarter_of,
)
from fundterm.kpi.text import parse
from fundterm.providers.sec.client import SecError
from fundterm.providers.sec.filings import parse_index

FIXTURES = Path(__file__).parents[1] / "fixtures" / "filings"


def index(name: str) -> list[dict]:
    return parse_index((FIXTURES / name).read_text(encoding="utf-8"))


def filing(accession: str, form: str, filed: str, items: str = "", primary: str = "") -> Filing:
    return Filing(
        accession=accession,
        form=form,
        filed=filed,
        cik="1065280",
        items=items,
        primary_document=primary,
    )


def test_netflix_8k_with_item_202_yields_exhibit_991():
    documents = index("nflx_8k_index.html")
    chosen = choose_document(
        filing("0001065280-26-000290", "8-K", "2026-10-20", items="2.02,9.01"), documents
    )
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("ex991_q326.htm")
    assert chosen.document_type == "EX-99.1"


def test_uber_8k_exhibit_is_the_earnings_press_release():
    chosen = choose_document(
        filing("0001543151-26-000039", "8-K", "2026-11-04", items="2.02,5.02,9.01"),
        index("uber_8k_index.html"),
    )
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("uberq326earningspressrelea.htm")


def test_nvidia_8k_picks_the_press_release_exhibit():
    chosen = choose_document(
        filing("0001045810-26-000088", "8-K", "2026-11-17", items="2.02,9.01"),
        index("nvda_8k_index.html"),
    )
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("q3fy27pr.htm")


def test_8k_without_item_202_is_skipped():
    rows = [
        {"accessionNumber": "1", "form": "8-K", "filingDate": "2026-05-01", "items": "5.02"},
        {"accessionNumber": "2", "form": "8-K", "filingDate": "2026-04-28", "items": "2.02"},
        {"accessionNumber": "3", "form": "10-Q", "filingDate": "2026-08-05", "items": ""},
    ]
    assert [item.accession for item in earnings_filings(rows)] == ["3", "2"]


def test_exhibit_992_is_used_when_991_is_missing():
    documents = [
        {"type": "8-K", "name": "form8k.htm", "url": "https://www.sec.gov/x/form8k.htm"},
        {"type": "EX-99.2", "name": "ex992.htm", "url": "https://www.sec.gov/x/ex992.htm"},
    ]
    chosen = choose_document(filing("1", "8-K", "2026-01-02", items="2.02"), documents)
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("ex992.htm")


def test_filename_fallback_finds_the_earnings_exhibit():
    documents = [
        {"type": "8-K", "name": "8k.htm", "url": "https://www.sec.gov/x/8k.htm"},
        {
            "type": "",
            "name": "ex991-earnings.htm",
            "url": "https://www.sec.gov/x/ex991-earnings.htm",
        },
    ]
    chosen = choose_document(filing("1", "8-K", "2026-01-02", items="2.02"), documents)
    assert isinstance(chosen, Source)
    assert "ex991-earnings" in chosen.url


def test_pdf_exhibit_is_reported_unsupported():
    documents = [{"type": "EX-99.1", "name": "q3.pdf", "url": "https://www.sec.gov/x/q3.pdf"}]
    chosen = choose_document(filing("1", "8-K", "2026-01-02", items="2.02"), documents)
    assert isinstance(chosen, Unsupported)
    assert "PDF" in chosen.reason


def test_10q_uses_its_primary_document():
    documents = [
        {
            "type": "10-Q",
            "name": "nflx-20260930.htm",
            "url": "https://www.sec.gov/x/nflx-20260930.htm",
        },
        {"type": "EX-101.INS", "name": "x.xml", "url": "https://www.sec.gov/x/x.xml"},
    ]
    chosen = choose_document(
        filing("1", "10-Q", "2026-10-21", primary="nflx-20260930.htm"), documents
    )
    assert isinstance(chosen, Source)
    assert chosen.url.endswith("nflx-20260930.htm")


def test_nbis_6k_results_announcement_is_recognized():
    text = parse((FIXTURES / "nbis_ex991.htm").read_text(encoding="utf-8")).text
    assert classify_6k(text) == "results"


def test_asml_agm_6k_is_not_a_results_announcement():
    # A 6-K that only gives notice of the annual general meeting carries no quarter.
    text = "Notice of annual general meeting. The board proposes the appointment of directors."
    assert classify_6k(text) == "not_results"


def test_unclear_6k_is_marked_for_the_model():
    assert classify_6k("NEBIUS GROUP N.V. Further information enclosed.") == "unknown"


def test_quarter_label_comes_from_the_filing_date():
    assert quarter_of("2026-10-21") == "2026-Q3"
    assert quarter_of("2026-02-25") == "2025-Q4"
    assert quarter_of("2026-08-05") == "2026-Q2"


def test_a_late_reporter_maps_to_the_quarter_it_reports():
    """Uber files in early November for the quarter ending September 30.

    "Month before the filing month" would turn that into 2026-Q4 and pick the
    August report, storing a Q2 figure under Q3.
    """
    assert quarter_of("2026-11-04") == "2026-Q3"
    assert quarter_of("2027-02-05") == "2026-Q4"
    assert quarter_of("2026-05-07") == "2026-Q1"


def test_a_filing_reports_the_quarter_of_its_period_end():
    filling = Filing("1", "8-K", "2026-11-04", "1543151", report_date="2026-11-04")
    assert filling.quarter == ""
    late = Filing("2", "10-Q", "2026-11-20", "1543151", report_date="2026-09-30")
    assert late.quarter == "2026-Q3"


def test_period_label_reads_bare_year_columns_with_a_period_end_line():
    label, column = period_label(parse((FIXTURES / "uber_ex991.htm").read_text(encoding="utf-8")))
    assert label == "2026-Q3"
    assert column == "2026"


def test_period_label_reads_the_document_header():
    label, column = period_label(parse((FIXTURES / "nflx_ex991.htm").read_text(encoding="utf-8")))
    assert label == "Q3'26"
    assert column == "Q3'26"


def test_period_label_handles_a_january_fiscal_year():
    document = parse(
        "<table><tr><td>Q3 FY27</td><td>Q2 FY27</td></tr>"
        "<tr><td>Revenue</td><td>57,006</td></tr></table>"
    )
    label, column = period_label(document)
    assert label == "Q3 FY27"
    assert column == "Q3 FY27"


def test_document_fetch_rejects_a_non_sec_url():
    import asyncio
    from unittest.mock import AsyncMock

    sec = AsyncMock()
    sec.get.side_effect = SecError("Invalid SEC document URL", 400)
    source = Source("1", "8-K", "2026-01-02", "https://example.com/x.htm", "EX-99.1")
    from fundterm.kpi.documents import fetch_document

    with pytest.raises(SecError):
        asyncio.run(fetch_document(sec, source))


def test_nflx_submissions_prefer_the_results_exhibit():
    import json

    from fundterm.providers.sec.filings import filing_rows

    excerpt = json.loads((FIXTURES / "nflx_submissions_excerpt.json").read_text())
    filings = earnings_filings(filing_rows(excerpt, "1065280"), prefer_results=True)

    assert [item.accession[-3:] for item in filings] == ["290", "291", "033", "034"]
    source = choose_document(filings[0], index("nflx_8k_index.html"))
    assert isinstance(source, Source)
    assert source.url.endswith("/ex991_q326.htm")


def test_index_reads_inline_xbrl_primary_document():
    documents = parse_index(
        "<tr><td>1</td><td>10-Q</td><td>"
        '<a href="/ix?doc=/Archives/edgar/data/1065280/nflx-20260930.htm">'
        "nflx-20260930.htm</a> <span>iXBRL</span></td><td>10-Q</td></tr>"
    )
    assert documents == [
        {
            "type": "10-Q",
            "name": "nflx-20260930.htm",
            "url": "https://www.sec.gov/Archives/edgar/data/1065280/nflx-20260930.htm",
        }
    ]


@pytest.mark.parametrize(
    ("headline", "end"),
    [
        (
            "reports results for the fourth quarter and full year ended December 31, 2025",
            "2025-12-31",
        ),
        ("reported financial results for the second quarter ended June 30, 2026", "2026-06-30"),
    ],
)
def test_result_headline_identifies_the_reported_quarter_end(headline, end):
    assert document_period(parse(f"<p>November 4, 2026 — The company {headline}.</p>")) == (
        "",
        "",
        end,
    )


def test_meli_exhibit_identifies_the_report_period_instead_of_the_dateline():
    exhibit = FIXTURES.parent / "u14" / "meli-2026-q3-earnings-exhibit.html"
    assert document_period(parse(exhibit.read_text(encoding="utf-8"))) == ("", "", "2026-09-30")
