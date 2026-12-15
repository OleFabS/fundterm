# fundterm

[![CI](https://github.com/OleFabS/fundterm/actions/workflows/ci.yml/badge.svg)](https://github.com/OleFabS/fundterm/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/fundterm)](https://pypi.org/project/fundterm/)
[![PyPI Downloads](https://img.shields.io/pypi/dm/fundterm)](https://pypi.org/project/fundterm/)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://github.com/OleFabS/fundterm/blob/main/LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Status: Alpha](https://img.shields.io/badge/status-alpha%20%2F%20WIP-orange.svg)](https://github.com/OleFabS/fundterm/issues)

A free, local, open-source terminal for fundamental analysis of SEC-registered, US-listed companies (including foreign issuers filing `20-F` / `6-K`).

```sh
uvx fundterm
```

> **Alpha / Work in Progress:** `fundterm` is in active early development. If you run into bugs, missing metrics, or unexpected numbers, please open an issue in the [**Issues**](https://github.com/OleFabS/fundterm/issues) tab.

## Why fundterm?

Platforms like **Koyfin**, **TIKR**, **Fiscal AI**, and **Seeking Alpha** lock core financial history, segment data, and charting behind $40–$100/month subscriptions.

**fundterm** is a **free, open-source alternative** that runs 100% locally on your machine—built directly on primary SEC EDGAR filings, transparent formulas, and a local DuckDB database, with zero subscriptions, no accounts, and full source-level traceability down to the exact filing sentence or iXBRL cell.

## Screenshots

### Financials

![fundterm Financials workspace](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/financials.jpg)

### Exportable Charts (PNG / SVG)

![fundterm exported quarterly revenue chart](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/chart-light.jpg)

### Analysts, Ownership, News & Filings

| Analysts | Ownership & Upcoming Events |
| --- | --- |
| ![Analysts price targets and bank ratings](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/analysts.jpg) | ![Ownership, 13F holders, and upcoming events](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/ownership.jpg) |
| **News** | **SEC Filings** |
| ![Company news feed](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/news.jpg) | ![SEC filings list](https://raw.githubusercontent.com/OleFabS/fundterm/main/docs/media/filings.jpg) |

## What It Includes

- **Financial Statements & Ratios:** 10+ years of Income Statement, Balance Sheet, and Cash Flow (annual, quarterly, LTM) plus trailing, forward, and realized-forward valuation multiples, margins, ROIC, growth, and formula tooltips.
- **Interactive Chart Builder:** Check any rows across statements, ratios, segments, and KPIs to plot bars or lines, compare companies, and export PNG/SVG.
- **XBRL Segments & Verified LLM KPIs:** Deterministic segment, product, and geographic breakdowns from SEC XBRL instances, plus optional LLM KPI extraction where every value is verified against the exact sentence in the filing.
- **Original Filing Evidence Viewer:** Inspect highlighted source passages and iXBRL cells inside a sandboxed viewer (`sandbox=""`) with direct SEC.gov links.
- **Ownership, Analysts, News & Filings:** Upcoming earnings/dividend events, 13F holders, SEC Form 4 insider trades, analyst targets/consensus, deduplicated news, and direct filing links.
- **Local DuckDB Cache:** SEC company and segment data stay cached locally for 24 hours for fast restarts, with a **Refresh** button on every company page.

## Quick Start

Requires Python 3.12+ (or [`uv`](https://docs.astral.sh/uv/)). The PyPI wheel already bundles the compiled React UI and installs all Python dependencies automatically—no Git, Node.js, or Docker needed.

```sh
# Run directly with uvx (recommended):
uvx fundterm

# Or install globally with pip:
pip install fundterm
fundterm
```

On first launch, `fundterm` opens locally on `127.0.0.1` and asks for your name and email for the SEC EDGAR `User-Agent` header. Everything stays on your machine.

## Optional: LLM Providers for KPI Extraction

Configure in **Settings** (with model discovery and selection):

- **ChatGPT Subscription** (official OAuth PKCE via `/v1/responses`)
- **OpenRouter** (official OAuth PKCE — access Gemini, Claude, GPT, and free-tier models)
- **Google Gemini** (Google AI Studio API key)
- **Anthropic Claude** (official Messages API key — consumer Claude Pro/Max subscriptions are not supported per Anthropic's terms)
- **OpenAI-compatible endpoint** (Ollama, `llama-server`, or custom servers)

## Data Sources

- **SEC EDGAR:** Primary financials, XBRL instances, Form 4 XMLs, and earnings releases.
- **Yahoo Finance (`yfinance`):** Prices, FX rates, consensus estimates, 13F holders, and events. *Yahoo data is for personal use only; fundterm runs locally and does not redistribute market data.*
- **Google News RSS:** Company headlines merged locally.

## Development

```sh
uv sync --locked
npm --prefix frontend ci && npm --prefix frontend run build
uv run fundterm
```

## License

[Apache License 2.0](https://github.com/OleFabS/fundterm/blob/main/LICENSE) — see [NOTICE](https://github.com/OleFabS/fundterm/blob/main/NOTICE) for attribution details.
