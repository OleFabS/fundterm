"""Resolve the exact filing behind each evaluation reference."""

import asyncio
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from harness import Reference
from platformdirs import user_data_path

from fundterm.config import Config, Identity
from fundterm.providers.sec.client import SecClient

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


async def documents_for(
    references: list[Reference], cache: Path | None
) -> dict[tuple[str, str], str]:
    documents = {}
    sec = SecClient(sec_identity)
    try:
        for reference in references:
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
