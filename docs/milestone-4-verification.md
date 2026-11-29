# Milestone 4 verification

PR4 covers U12–U16: the LLM layer, the document pipeline, extraction with the
evidence check, the KPI tab and the accuracy testset.

## What was built

- **LLM layer.** One interface over the official `openai` SDK for any
  OpenAI-compatible endpoint (Ollama, llama-server, OpenRouter), plus a native
  Ollama adapter. The native route exists because Ollama's OpenAI-compatible
  endpoint ignores `think: false` for reasoning models: the token budget goes
  into a thinking field and the content field returns empty. The Claude CLI
  adapter stays behind `FUNDTERM_DEV=1` and is excluded from the wheel.
- **Document pipeline.** An 8-K must carry Item 2.02; its exhibit is the
  `EX-99.1` from the filing index, with filename and `EX-99.2` fallbacks. A 10-Q
  uses its primary document. A 6-K is used only when it is a results
  announcement; a PDF or image exhibit is reported unsupported. HTML becomes
  normalized text with a position map back to the source, so a verified quote
  can be highlighted.
- **Extraction and evidence check.** The model returns the row label, the column
  and the number. The check locates the row itself, requires the number to sit in
  that column, requires the column header to name the period, and compares the
  value against the XBRL revenue figure within 0.5 %. The model never supplies
  the quote text: small models reflow table cells and produce quotes that do not
  occur in the document, so the stored quote is the span the check accepted.
- **KPI tab.** One row per KPI and one column per quarter, a status symbol per
  cell, and a chart that breaks its line where the evidence is missing. The list
  proposal runs before extraction; confirming the list is a separate POST.
- **Testset.** Five real filing excerpts (Netflix, Uber, Nvidia, ASML, Nebius),
  each with the prior-year and forecast columns listed as values that must not
  be confirmed. The report separates `falsch bestaetigt` from `unbestaetigt`.

Everything that starts a model call is a POST. GET routes only read stored data.

## Checks

- 182 Python tests (3 live tests deselected), Ruff, mypy: green.
- 16 frontend tests and the Vite build: green.
- Wheel contract: `fundterm/web/dist/index.html` present, no file under
  `fundterm/llm/dev_claude`.
- Live checks against the SEC found the 8-K exhibits for Netflix, Uber and Nvidia
  and the ASML and Nebius 6-K exhibits used as fixtures.

## Testset report

Model: `qwen2.5:7b-instruct` (7.6 B parameters) through the native Ollama
adapter. Prompt version `kpi-extract-1`. Reference sets are still marked
`ungeprueft`.

| Firma | Treffer | falsch bestätigt | unbestätigt | fehlend |
| --- | ---: | ---: | ---: | ---: |
| NFLX | 2 | 0 | 2 | 0 |
| UBER | 3 | 0 | 1 | 0 |
| NVDA | 0 | 0 | 3 | 0 |
| ASML | 1 | 0 | 3 | 0 |
| NBIS | 0 | 0 | 1 | 0 |
| **gesamt** | **6** | **0** | **10** | **0** |

Accuracy 37.5 % of 16 values. **Zero false confirmations**, so the release
condition holds. Every unconfirmed value has a stated reason:

- NFLX Net Income and EPS: the model returned the table figure without the
  "in millions" scale (3664 instead of 3,664,000,000).
- UBER MAPCs: the model reported 215 rather than 215,000,000.
- NVDA Revenue, Net Income and EPS: the model multiplied an already-scaled
  figure by the heading again (115.8 billion read as 11.58 billion).
- ASML Gross profit: the model named column `Q3'26` where the filing writes
  `Q3 2026`; Gross margin and Net income were reported without scale.
- NBIS Revenues: the model read the nine-month column instead of the quarter.

These are model errors, not check errors: each would have produced a wrong
number on screen, and each is shown as unconfirmed with its reason.

The ASML headline case is worth naming: the model quoted the press release's
own "€11.7 billion", which is the table's 11,662 million rounded. That is a
true figure, so the report counts it as a hit within a 0.5 % window. Anything
wider is a different number.

## What the testset cannot show yet

- The reference values are drafts. They must be checked by hand before they
  count as a reference; the report prints `ungeprueft` until then.
- The 95% threshold in Success Criteria is measured with the Claude adapter.
  The earlier CLI run inherited the DeepSeek default model from
  `~/.claude/settings.json`. The adapter now passes an explicit model and effort.
- One company per prompt iteration. Ten unconfirmed values with stated causes
  give a clear next step (scale handling), but a second prompt revision has not
  been measured.

## Open

- Cold-load target (16 s instead of 10 s) is open from M1–M3.
- The Yahoo quarterly notice in the UI and the browser walk-through are open
  from M1–M3.
- A reasoning model small enough to fit a laptop needs a local server that
  honours `think: false`; this Ollama build does not for `qwen3-vl:8b`. The
  chosen 7.6 B instruct model has no reasoning pass, so it is unaffected.

## Rerun after the verification fixes (2026-11-22)

The same five filing fixtures ran with the native Ollama adapter,
`qwen2.5:7b-instruct`, and prompt version `kpi-extract-2`. The reference
values are still marked `ungeprueft`.

| Company | Hits | False confirmations | Unconfirmed | Missing |
| --- | ---: | ---: | ---: | ---: |
| NFLX | 2 | 0 | 2 | 0 |
| UBER | 3 | 0 | 1 | 0 |
| NVDA | 0 | 0 | 3 | 0 |
| ASML | 0 | 0 | 4 | 0 |
| NBIS | 0 | 0 | 1 | 0 |
| **Total** | **5** | **0** | **11** | **0** |

The hit rate was 31.25% (5 of 16). The prior run recorded 37.5% (6 of 16)
with prompt version `kpi-extract-1`. Zero false confirmations were observed
in both runs. The Claude run, reference sign-off, eight-quarter document
coverage, and manual KPI tab and source checks are pending.

## Claude Code evaluation (2026-11-29)

Both runs used `haiku`, prompt `kpi-extract-2`, and the NFLX, UBER, and NVDA
filing fixtures. The reference set is still marked `ungeprueft`. Both effort
settings produced the following counts.

| Company | Hits | False confirmations | Unconfirmed | Failed | Missing |
| --- | ---: | ---: | ---: | ---: | ---: |
| NFLX | 4 | 0 | 0 | 0 | 0 |
| UBER | 4 | 0 | 0 | 0 | 0 |
| NVDA | 3 | 0 | 0 | 0 | 0 |
| **Total** | **11** | **0** | **0** | **0** | **0** |

| Effort | Runtime (s) | Uncached input | Cache creation | Cache reads | Output |
| --- | ---: | ---: | ---: | ---: | ---: |
| low | 62.65 | 22 | 235,104 | 130,589 | 4,182 |
| xhigh | 91.44 | 22 | 174,826 | 190,929 | 10,969 |

Token counts are summed from the CLI's `usage` fields across each run.
