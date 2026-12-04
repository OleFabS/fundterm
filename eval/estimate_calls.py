"""Count KPI evaluation requests using local SEC documents and a fake provider."""

import argparse
import asyncio
from pathlib import Path

from documents import FIXTURE_NAMES, FIXTURES
from harness import Reference, evaluate, load_references

from fundterm.kpi.extract import BatchExtraction

BATCH_SIZES = (8, 3, 1)


class CountingProvider:
    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, *, instructions, text, schema, context=""):
        self.calls += 1
        return schema(values=[]) if schema is BatchExtraction else schema(found=False)


def local_html(reference: Reference, cache: Path) -> str:
    path = cache / reference.ticker / reference.accession / reference.document
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        fixture = FIXTURE_NAMES.get((reference.accession, reference.document))
        if fixture is None:
            raise
        return (FIXTURES / fixture).read_text(encoding="utf-8")


async def estimate(cache: Path) -> None:
    references = load_references()
    print("Firma", *BATCH_SIZES, sep="  ")
    for ticker in ("NFLX", "UBER", "NVDA"):
        company = [reference for reference in references if reference.ticker == ticker]
        documents = {reference.key: local_html(reference, cache) for reference in company}
        counts = []
        for batch_size in BATCH_SIZES:
            provider = CountingProvider()
            report = await evaluate(company, provider, documents, batch_size=batch_size)
            if report.counts["falsch bestaetigt"]:
                raise ValueError(f"{ticker}: Die Belegprüfung hat die Messung abgebrochen.")
            counts.append(provider.calls)
        print(ticker, *counts, sep="  ")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--document-cache",
        type=Path,
        default=Path(__file__).parent / "cache",
        help="Lokaler Cache der SEC-Dokumente",
    )
    args = parser.parse_args()
    try:
        asyncio.run(estimate(args.document_cache))
    except (FileNotFoundError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
