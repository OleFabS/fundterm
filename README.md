# fundterm

A local terminal for fundamentals of SEC-registered, US-listed companies.
The first milestone provides SEC financials, company search, filings and a local watchlist API.

Python 3.12 or newer is required. Installed wheels include the browser interface; users do not need Node.

```sh
uvx --from dist/fundterm-0.1.0-py3-none-any.whl fundterm
```

On first start, enter your name and email for the SEC User-Agent. The application binds to
`127.0.0.1` on an available port and opens your browser. Identity and DuckDB data remain in
the platform's user configuration and data directories. No API key is needed.

Development:

```sh
uv lock
uv sync --locked
npm --prefix frontend install
npm --prefix frontend run build
uv run fundterm
# Or enable the development-only Claude Code provider
uv run fundterm --dev
uv run pytest
uv run ruff check
uv run ruff format --check
uv run mypy src
FUNDTERM_BUILD_FRONTEND=1 uv build
```

Run `npm --prefix frontend run build` after changing frontend code and before starting
`uv run fundterm` for a visual check. The Python server serves the generated files in
`src/fundterm/web/dist`. The build hook is opt-in. After a frontend build, Python-only
development needs no Node. See the [U15 visual check](docs/milestone-4-verification.md#u15--sichtprüfung-des-kpi-tabs) for model setup.
Distribution builds require the frontend assets and a lockfile; the wheel metadata pins the
entire runtime graph. Refresh the lockfile when changing runtime dependencies.

API documentation is at `/docs`. Company endpoints require SEC setup via
`POST /api/settings` with `{"name":"Your Name","email":"you@example.com"}`.
Mutating requests require JSON and a same-origin browser context. Search is available at
`/api/search?q=NFLX`, company details at `/api/company/NFLX`, financials at
`/api/company/NFLX/financials`, filings at `/api/company/NFLX/filings` and watchlist at
`/api/watchlist` (GET, POST with `{"ticker":"NFLX"}`, DELETE with the same body).
Each financial value includes currency, period, source and derivation information.
Foreign issuers currently expose SEC annual data; quarterly supplementation follows later.

Live tests are opt-in: set `FUNDTERM_SEC_NAME` and `FUNDTERM_SEC_EMAIL`, then run
`uv run pytest -m live`. Ordinary tests use offline fixtures. The SEC client shares a rate
limit of eight requests per second and pauses all requests for ten minutes on 403/429.

SEC data are provided for personal analysis. Future Yahoo integrations are intended for
personal use; no shared data cache or redistribution is provided. No OpenBB source has
been copied into this implementation. The company dashboard and other data providers
are planned for subsequent milestones.
