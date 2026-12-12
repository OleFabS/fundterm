# fundterm

A local, open-source terminal for fundamental analysis of SEC-registered, US-listed companies (including foreign issuers filing 20-F/6-K).

All core features run locally without paid data feeds or mandatory API keys. SEC filings, market prices, analyst consensus, news, XBRL segments, and extracted KPIs are stored in a local DuckDB database on your machine.

## Installation

Python 3.12 or newer is required. Pre-built wheels include the compiled React web interface—users do not need Node or Docker.

```sh
uvx fundterm
# or from a local wheel:
uvx --from dist/fundterm-0.1.0-py3-none-any.whl fundterm
# or with pip:
pip install fundterm && fundterm
```

## First-Run Setup

1. Start `fundterm`. The server binds exclusively to `127.0.0.1` on an available local port and opens your browser.
2. Enter your name and email address for the SEC EDGAR `User-Agent` header. Your identity and database stay in your platform's local user data directory and are never sent to any fundterm server.
3. Optional: Open **Settings** to connect an LLM provider for company-specific KPI extraction from earnings releases (`8-K` Exhibit 99.1, `10-Q`, `10-K`, and `6-K`).

## Features

- **Company Overview:** Price chart, key valuation and profitability metrics, and latest merged news.
- **Financials:** Standardized Income Statement, Balance Sheet, and Cash Flow (annual, quarterly, and LTM, 10+ years where available) with derived-value markers and formulas.
- **Ratios & Valuation:** Trailing and forward multiples (including realized forward histories), margins, capital efficiency, financial health, per-share metrics, and growth—with transparent formula tooltips.
- **Segments & KPIs:** Deterministic XBRL segment, product, and geographic breakdowns directly from SEC filing instances, paired with LLM-extracted operating KPIs. Every LLM-extracted number is deterministically verified against the exact source sentence; unverified values are clearly marked and never silently accepted.
- **Interactive Chart Builder:** Check any rows across statements, ratios, segments, and KPIs to plot bars, stacked bars, or lines, compare companies, and export PNG/SVG images.
- **Analysts, News & Filings:** Price targets, bank ratings, consensus estimates, EPS beat/miss history, deduplicated news feed, and direct links to SEC filings.

## LLM Providers for KPI Extraction

Configure a provider in **Settings** (each provider supports loading and choosing models):

- **ChatGPT Subscription:** Official OAuth PKCE (*Continue with ChatGPT*), calling `/v1/responses` directly (`store: false`, `stream: true`).
- **OpenRouter:** Official OAuth PKCE (*Continue with OpenRouter*) for one-click access to Gemini, Claude, GPT, and free-tier models.
- **Google Gemini:** Pre-configured OpenAI-compatible Google AI Studio endpoint with API key.
- **Anthropic Claude:** Official Anthropic Messages API with a standard Anthropic Console API key.
- **OpenAI-compatible endpoint:** Works with Ollama, `llama-server`, or any custom OpenAI-compatible server.

> **Note on Claude subscriptions:** Consumer Claude Pro/Max subscriptions are **not** supported. Anthropic's terms prohibit third-party apps from authenticating with consumer subscription tokens, so no Claude subscription login is included in any published package.

## Data Sources & Yahoo Finance Notice

- **SEC EDGAR:** Company facts, submissions, filing instances, and earnings exhibits (shared 8 req/s rate limit with automatic backoff).
- **Yahoo Finance (`yfinance`):** Market prices, FX rates, analyst consensus, and supplementary quarterly figures. **Yahoo data is intended for personal use only. fundterm runs locally on your machine, provides no shared cache, and does not redistribute market data.**
- **Google News RSS:** Company news headlines merged and deduplicated locally.

## KPI Extraction Evaluation

KPI extraction accuracy is measured with `eval/run.py` against curated reference sheets (`eval/companies/*.yaml`), using the exact production prompt (`kpi-extract-10`, batch size 8) and deterministic quote/number verification.

| Company | Confirmed & Correct | False Confirmations | Notes |
|---|---:|---:|---|
| NFLX | 52 / 52 (100%) | 0 | Dev baseline (`haiku` low) |
| UBER | 32 / 32 (100%) | 0 | Dev baseline (`haiku` low) |
| NVDA | 24 / 24 (100%) | 0 | Dev baseline (`haiku` low) |
| MELI (holdout) | 30 / 40 (75%) | 0 | Unseen holdout; 10 growth rates left unconfirmed |

Run the benchmark against any configured provider:

```sh
uv run python eval/run.py --provider chatgpt --model <model> --companies NFLX,UBER,NVDA
uv run python eval/run.py --provider openrouter --model google/gemini-2.5-flash-lite --companies NFLX
uv run python eval/run.py --provider gemini --model gemini-2.5-flash-lite --companies NFLX
```

Release requirement for every provider: **0 false confirmations** (unverified values are always flagged rather than shown as confirmed).

## Development

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run fundterm
```

Verification checks:

```sh
npm --prefix frontend test
npm --prefix frontend run build
uv run ruff check src tests eval
uv run ruff format --check
uv run mypy src
uv run pytest
FUNDTERM_BUILD_FRONTEND=1 uv build
```

Live SEC/Yahoo integration tests are opt-in and excluded from CI:

```sh
FUNDTERM_SEC_NAME="Your Name" FUNDTERM_SEC_EMAIL="you@example.com" uv run pytest -m live
```

## License

Licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution details.
