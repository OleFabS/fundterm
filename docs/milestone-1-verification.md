# Milestone 1 verification

PR1 covers U1–U6 in the foundation plan. PR1 remains open pending direct SEC transport, browser verification, and the cold-load target.

## Changes and checks

The isolated PR1 snapshot passed 56 offline Python tests, Ruff lint, mypy, one frontend test, the TypeScript/Vite build, and the wheel packaging contract. The snapshot excludes concurrent Yahoo and frontend work in the shared workspace.

- The issuer cache and single-flight refresh use the CIK. Each response gets the ticker and exchange from the requested listing.
- When submissions advances to a new periodic filing before its accession appears in Companyfacts, the API serves the previous good financials with `stale: true`. Requests retry after a 60-second cooldown. Current reports and amendments can omit structured facts, so they do not gate publication of the financial snapshot.
- Quarter subtraction requires the same taxonomy, tag, currency/unit, cumulative start, and filing accession. A quarter can be absent when the SEC provides the cumulative facts in separate filings. For example, the Companyfacts extract lists Netflix’s 2025 first-quarter, half-year, and nine-month operating cash flow under separate accessions. The U5 example that derives those quarters remains open under this stricter compatibility rule. Foreign issuer financials retain balances on annual reporting dates.
- Setup saves successfully when Python exposes no `os.fchmod`. Native Windows execution remains unverified.
- A synthetic DuckDB write inserted 20,000 distinct fact-history rows in 0.143 seconds. The plan’s under-10-second target applies to the entire first load, including SEC network requests.
- Genuine Companyfacts excerpts for NFLX, AAPL, ASML, and NBIS cover revenue, net income, and total assets. The fixture tests check issuer, reporting currency, and annual balance dates. The excerpts retain the SEC tags, units, values, and filing metadata. [NFLX](https://data.sec.gov/api/xbrl/companyfacts/CIK0001065280.json) · [AAPL](https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json) · [ASML](https://data.sec.gov/api/xbrl/companyfacts/CIK0000937966.json) · [NBIS](https://data.sec.gov/api/xbrl/companyfacts/CIK0001513845.json)

## Remaining verification

- The wheel installed with its pinned dependencies in a fresh Python 3.12 environment. With Node absent from the runtime PATH, the CLI served the root HTML and bundled assets, accepted setup settings, and returned the saved identity after a process restart. The ce-test-browser integrated host was unavailable and its supported fallback was unavailable, leaving actual browser rendering and interaction open.
- The SEC public endpoints can be read without authentication. Direct requests through fundterm’s SEC client still require a contact identity in the User-Agent. The project’s live test reads `FUNDTERM_SEC_NAME` and `FUNDTERM_SEC_EMAIL`. Use a monitored project inbox if one is available.
- PR1 is pending review and merge. PR2 depends on that gate.

## SEC data and filing reconciliation

Live EDGAR Companyfacts and submissions were downloaded via Firecrawl for NFLX, ASML, and NBIS. Replaying those full responses through the SEC client transport and the local company, financials, and filings API returned HTTP 200 for all nine calls. The responses identified NFLX as domestic and ASML and NBIS as foreign issuers, with SEC source labels.

| Ticker | Financial rows | Filings | Local replay across all three API calls |
| --- | ---: | ---: | ---: |
| NFLX | 1,288 | 6,212 | 16.188 s |
| ASML | 310 | 593 | 7.943 s |
| NBIS | 435 | 519 | 9.174 s |

These are individual runs using local replay and include cold work. The NFLX run exceeded 10 seconds. End-to-end cold-load performance with direct SEC requests remains open.

The full Netflix API series matched every annual value below after giving periodic financial statement facts priority over later non-periodic filings. In 2021 a later proxy reported net income rounded to $5,116 million. The 10-K reports $5,116,228 thousand. Figures below are from the consolidated statements of operations and are shown in USD thousands.

| Fiscal year | Revenue | Net income | Filing |
| --- | ---: | ---: | --- |
| 2016 | 8,830,669 | 186,678 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000162828017000496/nflx201610k.htm) |
| 2017 | 11,692,713 | 558,929 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528018000069/q4nflx201710k.htm) |
| 2018 | 15,794,341 | 1,211,242 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528019000043/form10k_q418.htm) |
| 2019 | 20,156,447 | 1,866,916 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528020000040/form10kq419.htm) |
| 2020 | 24,996,056 | 2,761,395 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528021000040/nflx-20201231.htm) |
| 2021 | 29,697,844 | 5,116,228 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528022000036/nflx-20211231.htm) |
| 2022 | 31,615,550 | 4,491,924 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528023000035/nflx-20221231.htm) |
| 2023 | 33,723,297 | 5,407,990 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528024000030/nflx-20231231.htm) |
| 2024 | 39,000,966 | 8,711,631 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528025000044/nflx-20241231.htm) |
| 2025 | 45,183,036 | 10,981,201 | [10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000034/nflx-20251231.htm) |
