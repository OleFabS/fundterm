"""List cached SEC results documents for building and checking the reference set."""

import argparse
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

from documents import cached_html, sec_identity

from fundterm.kpi.documents import (
    Source,
    choose_document,
    classify_6k,
    document_period,
    earnings_filings,
    quarter_end_of,
)
from fundterm.kpi.text import parse
from fundterm.providers.sec.client import SecClient, SecError
from fundterm.providers.sec.filings import archive_dir, filing_rows, parse_index

UNIVERSE = {
    "NFLX": "1065280",
    "UBER": "1543151",
    "NVDA": "1045810",
    "ASML": "937966",
    "NBIS": "1513845",
    "JPM": "19617",
    "WMT": "104169",
    "PFE": "78003",
    "CAT": "18230",
    "XOM": "34088",
}
CORE = {"NFLX", "UBER", "NVDA"}


async def discover(tickers: list[str], cache: Path) -> bool:
    complete = True
    sec = SecClient(sec_identity)
    try:
        print("| Firma | Quartal im Dokument | Accession | Form / Dokumenttyp | Dokument |")
        print("| --- | --- | --- | --- | --- |")
        for ticker in tickers:
            cik = UNIVERSE[ticker]
            submissions = await sec.submissions(cik)
            filings = [
                row
                for row in filing_rows(submissions["filings"]["recent"], cik)
                if row["form"] in {"8-K", "6-K"}
            ]
            seen = set()
            limit = 8 if ticker in CORE else 4
            for filing in earnings_filings(filings, limit=limit * 15):
                accession = filing.accession
                directory = cache / ticker / accession
                index = f"{accession}-index.html"
                index_url = f"{archive_dir(cik, accession)}/{index}"
                entries = parse_index(await cached_html(sec, index_url, directory / index))
                source = choose_document(filing, entries)
                if not isinstance(source, Source):
                    continue
                filename = Path(urlsplit(source.url).path).name
                document = parse(await cached_html(sec, source.url, directory / filename))
                if filing.base_form == "6-K" and classify_6k(document.text) != "results":
                    continue
                label, _, end = document_period(document)
                if not label and filing.base_form == "10-Q" and filing.report_date:
                    end = filing.report_date
                    label = quarter_end_of(end)
                if not label:
                    continue
                key = end or label
                if key in seen:
                    continue
                seen.add(key)
                print(
                    f"| {ticker} | {label} | {accession} | {source.form} / "
                    f"{source.document_type} | [{filename}]({source.url}) |",
                    flush=True,
                )
                if len(seen) >= limit:
                    break
            if len(seen) < limit:
                complete = False
                print(f"\n{ticker}: {len(seen)} von {limit} Quartalen erkannt.\n")
    finally:
        await sec.close()
    return complete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--companies", default=",".join(UNIVERSE))
    parser.add_argument("--document-cache", type=Path, required=True)
    args = parser.parse_args()
    tickers = args.companies.split(",")
    if unknown := set(tickers) - UNIVERSE.keys():
        parser.error(f"Unbekannte Ticker: {', '.join(sorted(unknown))}")
    try:
        complete = asyncio.run(discover(tickers, args.document_cache))
    except SecError as error:
        parser.exit(2, f"{error}\n")
    if not complete:
        parser.exit(1)


if __name__ == "__main__":
    main()
