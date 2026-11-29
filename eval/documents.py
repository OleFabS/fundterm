"""Resolve the exact filing behind each evaluation reference."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from harness import Reference
from platformdirs import user_data_path

from fundterm.config import Config, Identity
from fundterm.kpi.documents import (
    Unsupported,
    choose_document,
    document_period,
    earnings_filings,
    fiscal_quarter,
)
from fundterm.kpi.text import parse
from fundterm.providers.sec.client import SecClient
from fundterm.providers.sec.filings import archive_dir, filing_rows, parse_index

FIXTURES = Path(__file__).parents[1] / "tests" / "fixtures" / "filings"
# Bind offline fixtures to their exact SEC accession and exhibit.
FIXTURE_NAMES = {
    ("0000909832-25-000093", "costex9918-k92525.htm"): "cost_q4_ex991.htm",
    ("0000909832-26-000046", "costex9918-k52826.htm"): "cost_q3_ex991.htm",
    ("0001065280-26-000290", "ex991_q326.htm"): "nflx_ex991.htm",
    ("0001543151-26-000039", "uberq326earningspressrelea.htm"): "uber_ex991.htm",
    ("0001045810-26-000088", "q3fy27pr.htm"): "nvda_ex991.htm",
    ("0001628280-26-065813", "pressreleasefinancialresul.htm"): "asml_pr.htm",
    ("0001104659-26-126238", "nbis-ex99d1.htm"): "nbis_ex991.htm",
}


def sec_identity() -> Identity | None:
    name = os.environ.get("FUNDTERM_SEC_NAME")
    email = os.environ.get("FUNDTERM_SEC_EMAIL")
    if name and email:
        return Identity(name=name, email=email)
    return Config(user_data_path("fundterm", appauthor=False)).read()


async def cached_html(sec: SecClient, url: str, path: Path, fixture: Path | None = None) -> str:
    try:
        return await asyncio.to_thread(path.read_text, encoding="utf-8")
    except FileNotFoundError:
        pass
    html = (
        await asyncio.to_thread(fixture.read_text, encoding="utf-8")
        if fixture
        else (await sec.get(url)).text
    )
    await asyncio.to_thread(write_cache, path, html)
    return html


def write_cache(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(html)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


async def document_from_submissions(
    sec: SecClient,
    reference: Reference,
    cache: Path,
    excerpt: dict,
) -> str | None:
    rows = filing_rows(excerpt, reference.cik)
    for filing in earnings_filings(rows, limit=len(rows), prefer_results=True):
        if filing.base_form in {"10-Q", "10-K"} and filing.report_date != reference.period_end:
            continue
        directory = cache / reference.ticker / filing.accession
        index = f"{filing.accession}-index.html"
        index_html = await cached_html(
            sec,
            f"{archive_dir(reference.cik, filing.accession)}/{index}",
            directory / index,
        )
        source = choose_document(filing, parse_index(index_html))
        if isinstance(source, Unsupported):
            continue
        filename = Path(urlsplit(source.url).path).name
        html = await cached_html(sec, source.url, directory / filename)
        label, _, end = document_period(parse(html))
        matches_period = (
            (end or filing.report_date) == reference.period_end
            if filing.base_form in {"10-Q", "10-K"}
            else fiscal_quarter(label) == fiscal_quarter(reference.period)
        )
        if matches_period:
            if (source.accession, filename) != (reference.accession, reference.document):
                raise ValueError(
                    f"{reference.key}: Dokumentwahl ergab {source.accession}/{filename}."
                )
            return html
    return None


async def documents_for(
    references: list[Reference], cache: Path | None, *, select_from_submissions: bool = False
) -> dict[tuple[str, str], str]:
    documents = {}
    excerpt = {}
    if select_from_submissions:
        if cache is None:
            raise ValueError("--select-from-submissions benötigt --document-cache.")
        path = FIXTURES / "nflx_submissions_excerpt.json"
        excerpt = json.loads(await asyncio.to_thread(path.read_text))
    sec = SecClient(sec_identity)
    try:
        for reference in references:
            if cache is not None and reference.ticker == "NFLX":
                if reference.accession in excerpt.get("accessionNumber", []):
                    html = await document_from_submissions(sec, reference, cache, excerpt)
                    if html is None:
                        raise ValueError(f"{reference.key}: Keine Quelle aus Submissions gewählt.")
                    documents[reference.key] = html
                    continue
            fixture_name = FIXTURE_NAMES.get((reference.accession, reference.document))
            fixture = FIXTURES / fixture_name if fixture_name else None
            if cache is None:
                if fixture is None:
                    raise ValueError(f"{reference.key}: --document-cache erforderlich.")
                documents[reference.key] = await asyncio.to_thread(
                    fixture.read_text, encoding="utf-8"
                )
                continue
            path = cache / reference.ticker / reference.accession / reference.document
            if Path(reference.document).name != reference.document:
                raise ValueError(f"Ungültiger Dateiname: {reference.document}")
            documents[reference.key] = await cached_html(sec, reference.source, path, fixture)
    finally:
        await sec.close()
    return documents
