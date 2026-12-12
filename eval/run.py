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

from documents import documents_for  # noqa: E402
from harness import XBRL_SCOPE, evaluate, load_references  # noqa: E402

from fundterm.kpi.extract import JOB_BATCH_SIZE  # noqa: E402


def provider_from_args(args):
    if args.provider == "claude":
        from fundterm.llm.dev_claude import adapter

        if adapter.enabled() is False:
            raise SystemExit("Der Claude-Adapter braucht FUNDTERM_DEV=1.")
        return adapter.DevClaude()
    if args.provider == "chatgpt":
        from platformdirs import user_data_path

        from fundterm.llm.chatgpt.adapter import ChatGptAdapter
        from fundterm.llm.chatgpt.oauth import ChatGptOAuth
        from fundterm.llm.chatgpt.tokens import TokenStore

        data_dir = args.data_dir or user_data_path("fundterm", appauthor=False)
        store = TokenStore(data_dir)
        if not store.read().is_signed_in():
            raise SystemExit("ChatGPT-Adapter benötigt eine Anmeldung (chatgpt_tokens.json fehlt).")
        return ChatGptAdapter(ChatGptOAuth(store), args.model)
    if args.provider == "openrouter":
        from platformdirs import user_data_path

        from fundterm.llm.openai_compat import OpenAICompatible
        from fundterm.llm.openrouter import OPENROUTER_BASE_URL, OpenRouterStore

        data_dir = args.data_dir or user_data_path("fundterm", appauthor=False)
        key = os.environ.get("OPENROUTER_API_KEY") or OpenRouterStore(data_dir).read().api_key
        if not key:
            raise SystemExit(
                "OpenRouter benötigt Anmeldung (openrouter_auth.json) oder OPENROUTER_API_KEY."
            )
        return OpenAICompatible(OPENROUTER_BASE_URL, args.model, api_key=key, name=args.model)
    if args.provider == "gemini":
        from fundterm.llm.openai_compat import OpenAICompatible
        from fundterm.llm.registry import GEMINI_BASE_URL

        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("FUNDTERM_LLM_API_KEY")
        if not key:
            raise SystemExit("Gemini benötigt GEMINI_API_KEY oder FUNDTERM_LLM_API_KEY.")
        return OpenAICompatible(GEMINI_BASE_URL, args.model, api_key=key, name=args.model)
    if args.provider == "anthropic":
        from fundterm.llm.anthropic import AnthropicAdapter

        key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("FUNDTERM_LLM_API_KEY")
        if not key:
            raise SystemExit("Anthropic benötigt ANTHROPIC_API_KEY oder FUNDTERM_LLM_API_KEY.")
        return AnthropicAdapter(args.model, api_key=key, name=args.model)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="KPI-Genauigkeit messen")
    parser.add_argument("--companies", default="", help="Kommagetrennte Ticker, z. B. NFLX,UBER")
    parser.add_argument(
        "--periods", default="", help="Kommagetrennte Quartale wie in den YAML-Dateien"
    )
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument(
        "--provider",
        choices=["openai", "claude", "chatgpt", "openrouter", "gemini", "anthropic"],
        default="openai",
    )
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--document-cache", type=Path, default=None)
    parser.add_argument(
        "--select-from-submissions",
        action="store_true",
        help="Dokumentwahl für den NFLX-Submissions-Ausschnitt prüfen",
    )
    parser.add_argument("--json", type=Path, default=None, help="Bericht als JSON ablegen")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=JOB_BATCH_SIZE,
        help="Maximale KPIs pro Aufruf (Standard: %(default)s)",
    )
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size muss mindestens 1 sein.")

    selected = [item for item in args.companies.split(",") if item]
    periods = set(filter(None, args.periods.split(",")))
    references = [
        item
        for item in load_references()
        if (not selected or item.ticker in selected) and (not periods or item.period in periods)
    ]
    if not references:
        raise SystemExit("Keine passenden Sollwerte gefunden.")
    provider = provider_from_args(args)
    from fundterm.providers.sec.client import SecError

    try:
        documents = asyncio.run(
            documents_for(
                references,
                args.document_cache,
                select_from_submissions=args.select_from_submissions,
            )
        )
    except (SecError, ValueError) as error:
        parser.exit(2, f"{error}\n")

    started = perf_counter()
    report = asyncio.run(
        evaluate(
            references,
            provider,
            documents,
            model_name=provider.model if args.provider == "claude" else args.model,
            batch_size=args.batch_size,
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
                    "batch_size": report.batch_size,
                    "reference_status": report.reference_status,
                    "counts": report.counts,
                    "accuracy": report.accuracy,
                    "total": report.total,
                    "core_accuracy": report.core_accuracy(),
                    "core_threshold": 0.95,
                    "core_counts": report.cohort(core=True)[0],
                    "other_counts": report.cohort(core=False)[0],
                    "xbrl_scope": XBRL_SCOPE,
                    "per_company": report.per_company(),
                    "per_period": report.per_period(),
                    "references_requested": len(references),
                    "references_evaluated": report.references_evaluated,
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
