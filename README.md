# fundterm

A free, local, open-source terminal for fundamental analysis of SEC-registered, US-listed companies (including foreign issuers filing `20-F` / `6-K`).

## Why fundterm?

Commercial research platforms like **Fiscal AI**, **Koyfin**, **TIKR**, and **Seeking Alpha** are great products — and paid platforms like Fiscal AI are obviously more comprehensive, better curated, and broader in global coverage than this project.

**fundterm** exists to provide a **free, open-source alternative** that runs completely locally on your own machine:

- **Primary sources first:** Standardized financial statements, XBRL segments, insider Form 4 filings, and source passages come straight from SEC EDGAR.
- **No subscriptions or accounts required:** Core financials, ratios, segments, charts, ownership, news, and filings work out of the box without paid data feeds or mandatory API keys.
- **Local DuckDB storage:** Company filings, segments, prices, consensus, and extracted KPIs are cached in a single local DuckDB file so revisiting a company opens immediately without re-downloading everything.
- **Transparent & verifiable:** Every ratio shows its exact formula and inputs, and every LLM-extracted KPI is deterministically verified against the exact sentence in the original filing.

## Screenshots & Demo

<!-- Drop your screenshots or demo video into docs/media/ and uncomment below:
![Company overview and interactive chart](docs/media/overview.png)
![Financial statements and chart builder](docs/media/financials.png)
![Segments, verified KPIs, and original filing evidence](docs/media/segments-kpis.png)
-->

*Screenshots and demo video coming soon.*

## Features

- **Company Overview:** Price history chart, valuation & profitability summary cards, latest financial snapshot, and deduplicated company news.
- **Financial Statements:** Standardized Income Statement, Balance Sheet, and Cash Flow (annual, quarterly, and LTM; 10+ years where available) with expandable line items, derived-value markers, and formulas.
- **Ratios & Valuation:** Trailing, forward, and realized-forward multiples (P/E, Forward P/E, EV/EBITDA, EV/Sales, P/S, P/FCF, FCF Yield, P/B, PEG), margins, capital efficiency (ROE, ROA, ROIC), financial health, per-share metrics, and growth—all with formula tooltips and daily valuation charts.
- **Segments & Verified KPIs:**
  - Deterministic XBRL business-segment, product, and geographic breakdowns extracted directly from SEC filing instances.
  - Optional LLM extraction of company-specific operating KPIs from earnings releases (`8-K` Exhibit 99.1, `10-Q`, `10-K`, `6-K`). Every extracted value is deterministically checked against the source document; unverified values are clearly marked and never silently confirmed.
- **Original Filing Evidence Viewer:** Click any verified financial, segment, or KPI value to inspect the highlighted passage or iXBRL cell from the original SEC filing inside a sandboxed viewer (`sandbox=""`), with a direct link to SEC.gov.
- **Interactive Chart Builder:** Check any rows across statements, ratios, segments, and KPIs to plot bars, stacked bars, or lines, compare companies side by side, and export clean PNG/SVG images.
- **Ownership & Events:** Upcoming earnings dates, EPS/revenue consensus, dividend dates, 13F institutional holders, and recent SEC Form 4 insider transactions.
- **Analysts, News & Filings:** Price target range, bank ratings, rating history, revenue/EPS consensus, EPS beat/miss chart, merged news feed, and direct SEC filing links.
- **Local-First Caching & On-Demand Refresh:** SEC company and segment data stay cached in DuckDB for 24 hours so restarts and repeat lookups are fast, with a **Refresh** button on every company page when you want fresh data immediately.

## Installation

Python 3.12 or newer is required. Pre-built wheels bundle the compiled React web interface — end users do not need Node.js or Docker.

```sh
uvx fundterm
# or from a local wheel:
uvx --from dist/fundterm-0.1.0-py3-none-any.whl fundterm
# or with pip:
pip install fundterm && fundterm
```

## First-Run Setup

1. Start `fundterm`. The server binds exclusively to `127.0.0.1` on an available local port and opens your browser.
2. Enter your name and email address for the SEC EDGAR `User-Agent` header (required by SEC fair-access rules). Your identity and DuckDB database stay in your platform's local user data directory and are never sent to any fundterm server.
3. Optional: Open **Settings** to connect an LLM provider for company-specific KPI extraction.

## LLM Providers (Optional, for KPI Extraction)

Configure a provider in **Settings** (each supports loading and picking models):

- **ChatGPT Subscription:** Official OAuth PKCE (*Continue with ChatGPT*), calling `/v1/responses` directly (`store: false`, `stream: true`).
- **OpenRouter:** Official OAuth PKCE (*Continue with OpenRouter*) for one-click access to Gemini, Claude, GPT, and free-tier models.
- **Google Gemini:** Pre-configured OpenAI-compatible Google AI Studio endpoint with API key.
- **Anthropic Claude:** Official Anthropic Messages API with a standard Anthropic Console API key.
- **OpenAI-compatible endpoint:** Works with Ollama, `llama-server`, or any custom OpenAI-compatible server.

> **Note on Claude subscriptions:** Consumer Claude Pro/Max subscriptions are **not** supported. Anthropic's terms prohibit third-party apps from authenticating with consumer subscription tokens.

## Data Sources & Yahoo Finance Notice

- **SEC EDGAR:** Company facts, submissions, XBRL filing instances, Form 4 XMLs, and earnings exhibits (shared 8 req/s rate limit with automatic backoff).
- **Yahoo Finance (`yfinance`):** Market prices, FX rates, analyst consensus, 13F holders, upcoming events, and supplementary quarterly figures. **Yahoo data is intended for personal use only. fundterm runs locally on your machine, provides no shared cache, and does not redistribute market data.**
- **Google News RSS:** Company news headlines merged and deduplicated locally.

## KPI Extraction Evaluation

KPI extraction accuracy is measured with `eval/run.py` against curated reference sheets (`eval/companies/*.yaml`), using the production prompt (`kpi-extract-10`, batch size 8) and deterministic quote/number verification.

| Company | Confirmed & Correct | False Confirmations | Notes |
|---|---:|---:|---|
| NFLX | 52 / 52 (100%) | 0 | Baseline reference run |
| UBER | 32 / 32 (100%) | 0 | Baseline reference run |
| NVDA | 24 / 24 (100%) | 0 | Baseline reference run |
| MELI (holdout) | 30 / 40 (75%) | 0 | Unseen holdout; 10 growth rates left unconfirmed |

Run the benchmark against any configured provider:

```sh
uv run python eval/run.py --provider openrouter --model google/gemini-2.5-flash-lite --companies NFLX
uv run python eval/run.py --provider gemini --model gemini-2.5-flash-lite --companies NFLX
uv run python eval/run.py --provider chatgpt --model <model> --companies NFLX,UBER,NVDA
```

Release requirement for every provider: **0 false confirmations** (unverified values are always flagged rather than shown as confirmed).

## Development

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run fundterm
```

Run the full verification suite:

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
