"""Score a model's KPI extraction against the hand-checked reference sets.

Run one company at a time while the tests are being checked, and with a small
budget per run: a subscription has rate limits, and a partial report that is
honest beats a full run that trips a limit.

    uv run python eval/run.py --companies NFLX
    FUNDTERM_DEV=1 uv run python eval/run.py --provider claude
    uv run python eval/run.py --document-cache eval/cache
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).parent))

from harness import evaluate, load_references  # noqa: E402

ROOT = Path(__file__).parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "filings"
# Company YAML points at the real SEC URL; the fixture of the same name is the
# exact bytes taken from it, so a run is repeatable and needs no network.
FIXTURE_NAMES = {
    "NFLX": "nflx_ex991.htm",
    "UBER": "uber_ex991.htm",
    "NVDA": "nvda_ex991.htm",
    "ASML": "asml_pr.htm",
    "NBIS": "nbis_ex991.htm",
}


def provider_from_args(args):
    if args.provider == "claude":
        from fundterm.llm.dev_claude import adapter

        if adapter.enabled() is False:
            raise SystemExit("Der Claude-Adapter braucht FUNDTERM_DEV=1.")
        return adapter.DevClaude()
    from fundterm.llm.registry import is_ollama

    base_url = args.base_url or os.environ.get("FUNDTERM_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    if is_ollama(base_url):
        from fundterm.llm.ollama import Ollama

        return Ollama(base_url.split("/v1", 1)[0], args.model)
    from fundterm.llm.openai_compat import OpenAICompatible

    return OpenAICompatible(
        base_url,
        args.model,
        api_key=os.environ.get("FUNDTERM_LLM_API_KEY"),
        name=args.model,
    )


def documents_for(tickers: list[str], cache: Path | None) -> dict[str, str]:
    documents = {}
    for ticker in tickers:
        if cache is not None and (cache / f"{ticker}.htm").exists():
            documents[ticker] = (cache / f"{ticker}.htm").read_text(encoding="utf-8")
            continue
        name = FIXTURE_NAMES.get(ticker)
        if name is None:
            raise SystemExit(f"Kein Dokument für {ticker}. Lege {cache}/{ticker}.htm an.")
        documents[ticker] = (FIXTURES / name).read_text(encoding="utf-8")
    return documents


def main() -> None:
    parser = argparse.ArgumentParser(description="KPI-Genauigkeit messen")
    parser.add_argument("--companies", default="", help="Kommagetrennte Ticker, z. B. NFLX,UBER")
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--provider", choices=["openai", "claude"], default="openai")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--document-cache", type=Path, default=None)
    parser.add_argument("--json", type=Path, default=None, help="Bericht als JSON ablegen")
    parser.add_argument("--prompt-version", default="")
    args = parser.parse_args()

    selected = [item for item in args.companies.split(",") if item]
    references = [item for item in load_references() if not selected or item.ticker in selected]
    if not references:
        raise SystemExit("Keine passenden Sollwerte gefunden.")
    provider = provider_from_args(args)
    documents = documents_for([item.ticker for item in references], args.document_cache)

    from fundterm.kpi.extract import PROMPT_VERSION

    started = perf_counter()
    report = asyncio.run(
        evaluate(
            references,
            provider,
            documents,
            model_name=provider.model if args.provider == "claude" else args.model,
            prompt_version=args.prompt_version or PROMPT_VERSION,
        )
    )
    report.elapsed_seconds = perf_counter() - started
    if args.provider == "claude":
        report.effort = provider.effort
        report.usage = provider.usage
    print(report.render())
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "model": report.model,
                    "effort": report.effort,
                    "usage": report.usage,
                    "elapsed_seconds": report.elapsed_seconds,
                    "prompt_version": report.prompt_version,
                    "reference_status": report.reference_status,
                    "counts": report.counts,
                    "accuracy": report.accuracy,
                    "passes_release_gate": report.passes_release_gate,
                    "rows": [outcome.as_row() for outcome in report.outcomes],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    sys.exit(0 if report.passes_release_gate else 1)


if __name__ == "__main__":
    main()
