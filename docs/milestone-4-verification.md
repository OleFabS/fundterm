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

Accuracy 37.5 % of 16 values. **Zero false confirmations** in this run. Every unconfirmed value has a stated reason:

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

## U13 · Dokumentnachweis

Der SEC-Client lieferte je acht Ergebnis-Mitteilungen. Die Dokument-Pipeline erkannte jeweils das ausgewiesene Quartal.

| Firma | Quartal im Dokument | Accession | Form / Dokumenttyp | Dokument |
| --- | --- | --- | --- | --- |
| NFLX | Q3'26 | 0001065280-26-000290 | 8-K / EX-99.1 | [ex991_q326.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000290/ex991_q326.htm) |
| NFLX | Q2'26 | 0001065280-26-000211 | 8-K / EX-99.1 | [ex991_q226.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000211/ex991_q226.htm) |
| NFLX | Q1'26 | 0001065280-26-000137 | 8-K / EX-99.1 | [ex991_q126.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000137/ex991_q126.htm) |
| NFLX | Q4'25 | 0001065280-26-000033 | 8-K / EX-99.1 | [ex991_q425.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000033/ex991_q425.htm) |
| NFLX | Q3'25 | 0001065280-25-000404 | 8-K / EX-99.1 | [ex991_q325.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528025000404/ex991_q325.htm) |
| NFLX | Q2'25 | 0001065280-25-000322 | 8-K / EX-99.1 | [ex991_q225.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528025000322/ex991_q225.htm) |
| NFLX | Q1'25 | 0001065280-25-000175 | 8-K / EX-99.1 | [ex991_q125.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528025000175/ex991_q125.htm) |
| NFLX | Q4'24 | 0001065280-25-000033 | 8-K / EX-99.1 | [ex991_q424.htm](https://www.sec.gov/Archives/edgar/data/1065280/000106528025000033/ex991_q424.htm) |
| UBER | 2026-Q3 | 0001543151-26-000039 | 8-K / EX-99.1 | [uberq326earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315126000039/uberq326earningspressrelea.htm) |
| UBER | 2026-Q2 | 0001543151-26-000027 | 8-K / EX-99.1 | [uberq226earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315126000027/uberq226earningspressrelea.htm) |
| UBER | 2026-Q1 | 0001543151-26-000019 | 8-K / EX-99.1 | [uberq126earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315126000019/uberq126earningspressrelea.htm) |
| UBER | 2025-Q4 | 0001543151-26-000011 | 8-K / EX-99.1 | [uberq425earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315126000011/uberq425earningspressrelea.htm) |
| UBER | 2025-Q3 | 0001543151-25-000030 | 8-K / EX-99.1 | [uberq325earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315125000030/uberq325earningspressrelea.htm) |
| UBER | 2025-Q2 | 0001543151-25-000020 | 8-K / EX-99.1 | [uberq225earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315125000020/uberq225earningspressrelea.htm) |
| UBER | 2025-Q1 | 0001543151-25-000012 | 8-K / EX-99.1 | [uberq125earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315125000012/uberq125earningspressrelea.htm) |
| UBER | 2024-Q4 | 0001543151-25-000004 | 8-K / EX-99.1 | [uberq424earningspressrelea.htm](https://www.sec.gov/Archives/edgar/data/1543151/000154315125000004/uberq424earningspressrelea.htm) |
| NVDA | Q3 FY27 | 0001045810-26-000088 | 8-K / EX-99.1 | [q3fy27pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/q3fy27pr.htm) |
| NVDA | Q2 FY27 | 0001045810-26-000073 | 8-K / EX-99.1 | [q2fy27pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000073/q2fy27pr.htm) |
| NVDA | Q1 FY27 | 0001045810-26-000051 | 8-K / EX-99.1 | [q1fy27pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000051/q1fy27pr.htm) |
| NVDA | Q4 FY26 | 0001045810-26-000019 | 8-K / EX-99.1 | [q4fy26pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000019/q4fy26pr.htm) |
| NVDA | Q3 FY26 | 0001045810-25-000228 | 8-K / EX-99.1 | [q3fy26pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000228/q3fy26pr.htm) |
| NVDA | Q2 FY26 | 0001045810-25-000207 | 8-K / EX-99.1 | [q2fy26pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000207/q2fy26pr.htm) |
| NVDA | Q1 FY26 | 0001045810-25-000115 | 8-K / EX-99.1 | [q1fy26pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000115/q1fy26pr.htm) |
| NVDA | Q4 FY25 | 0001045810-25-000021 | 8-K / EX-99.1 | [q4fy25pr.htm](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000021/q4fy25pr.htm) |

## U15 · Sichtprüfung des KPI-Tabs

```sh
npm --prefix frontend ci
npm --prefix frontend run build
FUNDTERM_DEV=1 uv run fundterm
```

Die Befehle im Repository ausführen und eine bereits laufende fundterm-Instanz vorher beenden. `fundterm` öffnet die lokale Adresse im Browser. Beim ersten Start Name und E-Mail für SEC EDGAR speichern.

Oben rechts **Modell** öffnen (`/settings`), einen Anbieter wählen und **Lokal speichern** anklicken.

- **Claude Code (nur Entwicklung)** setzt eine installierte, angemeldete Claude CLI voraus. `command -v claude` muss im selben Terminal einen Pfad anzeigen. Bei Bedarf `claude` starten, dort mit `/login` anmelden und die CLI wieder beenden. Der Start mit `FUNDTERM_DEV=1` schaltet den Anbieter im Quellcheckout frei. Basis-URL, Modellname und API-Key können für Claude leer bleiben. Standard sind `haiku` und Effort `low`. Für andere Werte vor dem Start `FUNDTERM_CLAUDE_MODEL` bzw. `FUNDTERM_CLAUDE_EFFORT` setzen.
- **OpenAI-kompatibler Endpunkt** funktioniert mit `uv run fundterm`. Für ein ChatGPT-Modell über die OpenAI-API `https://api.openai.com/v1` und einen für den API-Zugang freigeschalteten Modellnamen eintragen, beispielsweise `gpt-4.1-mini`. Das OpenAI-API-Konto muss API-Nutzung erlauben. Für andere Endpunkte die Basis-URL und Modell-ID des Anbieters verwenden. Das Modell muss strukturierte JSON-Schema-Antworten über Chat Completions unterstützen. Den API-Key ausschließlich im Passwortfeld der Einstellungen eingeben.

1. Nach **Gespeichert.** NFLX, UBER und NVDA über die Firmensuche öffnen und zum Tab **KPIs** wechseln.
2. Im KPI-Tab die vorhandene Branchenvorlage laden. Für NFLX Umsatz, operatives
   Ergebnis und verwässertes EPS prüfen, für UBER Gross Bookings, Trips und
   MAPCs, für NVDA Umsatz und verwässertes EPS. Die Prüfwerte für die
   vorhandenen Dokumente stehen in [eval/review](../eval/review/).
3. Die Extraktion starten und prüfen, ob Quartale eindeutig und chronologisch
   erscheinen. Bei NVDA insbesondere auf das abweichende Geschäftsjahr
   achten. Tabelle und Graph müssen Wert, Einheit und Periode gleich anzeigen.
4. Eine bestätigte und, falls vorhanden, eine unbestätigte Zelle öffnen.
   Fundstelle, markiertes Zitat, Quartalsspalte sowie Filing-Link mit der
   Prüfliste abgleichen. Der Beleg erscheint als Text. Vorjahreswerte,
   Guidance und Jahreswerte dürfen nicht als Ist-Wert des Quartals erscheinen.

## Claude CLI · Stichprobe zum Grundverbrauch

Ein kurzer JSON-Prompt mit Haiku und Effort `low`, ohne Filing oder
personenbezogene Inhalte. Die beiden Varianten gaben den erwarteten
JSON-Wert zurück.

| CLI-Aufruf | Eingabe | Cache schreiben | Cache lesen | Ausgabe | Sekunden |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard | — | — | — | — | 15,80 |
| `--tools "" --strict-mcp-config` | 2 | 1.457 | 3.130 | 121 | 3,67 |
| `--exclude-dynamic-system-prompt-sections` | 2 | 17.203 | 11.127 | 220 | 5,59 |

Der Standardaufruf lieferte bei zwei Versuchen weder verwertbares JSON
noch Tokenzahlen. Die Stichprobe belegt daher keine Einsparung gegenüber
dem Standard und keine Gleichwertigkeit bei KPI-Extraktionen.
`--bare` deaktiviert laut CLI-Hilfe OAuth und den Schlüsselbund und
wurde mit dem Abo nicht gemessen. Der Adapter blieb bei diesen Messungen
unverändert.

## U16 · Erweitertes Referenzset

52 Quartalsdokumente für zehn Firmen. NFLX, UBER und NVDA haben je acht
Quartale. ASML, NBIS, JPM, WMT, PFE, CAT und XOM haben je vier. Für XOM
deckt der Satz Q2 2025 bis Q1 2026 ab. Die anderen Firmen verwenden die
jeweils im Referenzsatz angegebenen Fiskalperioden. Die Sollwerte bleiben
bis zur Sichtprüfung `ungeprueft`.

Der Abgleich mit den verfügbaren SEC-XBRL-Quartalswerten zeigt vier
Abweichungen außerhalb der 0,5-%-Rundungstoleranz:

| Firma | Quartal | KPI | Filing-Sollwert | SEC XBRL |
| --- | --- | --- | ---: | ---: |
| NFLX | Q1’25 | Diluted EPS | 6,61 USD | 0,66 USD |
| NFLX | Q2’25 | Diluted EPS | 7,19 USD | 0,72 USD |
| NFLX | Q3’25 | Diluted EPS | 5,87 USD | 0,59 USD |
| JPM | Q1’26 | Net Interest Income | 25,5 Mrd. USD | 25,366 Mrd. USD |

Bei NFLX verwenden die zeitgenössischen Filings den Stand vor dem
10:1-Aktiensplit, die späteren Vergleichsangaben den angepassten Stand.
Bei JPM vergleicht die Prüfliste die Zahl der Ergebnis-Mitteilung mit
dem XBRL-Fakt des 10-Q. Der Sollwert bleibt bis zur Sichtprüfung beim
Wert aus der gewählten Ergebnis-Mitteilung.

Die [beiden Haiku-Messungen](../eval/results/haiku.md) ergaben je
100 von 129 Treffern (77,52 %), 29 unbestätigte Werte und keine
falschen Bestätigungen, fehlgeschlagenen oder fehlenden Werte. Die drei
Kernfirmen erreichten je Lauf 88 von 89 (98,88 %). NFLX lag bei 32 von
33, UBER bei 32 von 32 und NVDA bei 24 von 24. Die menschliche
Sichtprüfung der Sollwerte und des KPI-Tabs steht aus.

## Maßgebliche Messung für M4 · Haiku low, Prompt v5

Der v5-Review ist angenommen. Die Kernfirmen NFLX, UBER und NVDA erreichen
88/89 Treffer (98,88 %) bei einer Schwelle von 95 %. Insgesamt sind es
144/157 Treffer und 13 Ablehnungen bei null falschen Bestätigungen. Gegenüber
v4 änderten sich Prompt und Harness. Die Belegprüfung in `verify.py` und
`text.py` blieb unverändert. Das Prompt-Beispiel verwendet `Worldwide | 2019`.
Die Zahlen stammen aus der [bestehenden v5-Messung](../eval/results/haiku-low-v5.md).

### Offene M4-Punkte

- **Sollwerte vom Nutzer prüfen.** Die Prüflisten für [NFLX](../eval/review/NFLX.md),
  [UBER](../eval/review/UBER.md) und [NVDA](../eval/review/NVDA.md) mit den
  verlinkten Filings abgleichen und die geprüften Sollwerte als solche markieren.
  Bis zur Prüfung bleibt das Release-Gate geschlossen.
- **U15-Sichtprüfung.** Eine der drei Kernfirmen im KPI-Tab öffnen und Werte,
  Status und Fundstellen anhand der Filings prüfen.

### Zurückgestellt · Ablehnungen aus v5

Die folgenden 13 Zellen bleiben im Backlog außerhalb von M4. Die letzte Spalte
nennt die Abnahmebedingung und das Gegenbeispiel für eine spätere Änderung.

| Zelle | Ursache | Abnahmebedingung |
| --- | --- | --- |
| NBIS 2026-Q3 · Revenues | `Three months ended September 30, 2026` wird nicht als Quartalskopf erkannt. | Den Kopf Q3 2026 zuordnen. Ein Neunmonatswert zum selben Stichtag bleibt abgelehnt. |
| NBIS 2026-Q2 · Adjusted EBITDA | `Three months ended June 30, 2026` wird nicht als Quartalskopf erkannt. | Den Kopf Q2 2026 zuordnen. Ein Halbjahreswert zum selben Stichtag bleibt abgelehnt. |
| NBIS 2025-Q4 · Adjusted EBITDA | In `Three months ended December 31 \| 2025` wird die Zellgrenze als Regionstrenner gelesen. | Tabellenzellgrenzen und Regionsangaben eindeutig kodieren und Datum und Jahr derselben Quartalsspalte zuordnen. Die Vorjahresspalte und eine regionale Spalte für einen Gesamtwert bleiben abgelehnt. |
| PFE 2026-Q3 · Vyndaqel Family Worldwide Revenue | Die Buchstabenfußnote `(g)` verhindert den Zugriff auf die Skala im Tabellenkopf. | Die Zeile trotz Fußnote eindeutig finden und die Millionenskala des Tabellenkopfs anwenden. Der US-Wert bleibt als weltweiter Wert abgelehnt. |
| PFE 2026-Q2 · Vyndaqel Family Worldwide Revenue | Die Buchstabenfußnote `(g)` verhindert den Zugriff auf die Skala im Tabellenkopf. | Die Zeile trotz Fußnote eindeutig finden und die Millionenskala des Tabellenkopfs anwenden. Die Vorjahresspalte bleibt für das aktuelle Quartal abgelehnt. |
| PFE 2026-Q1 · Vyndaqel Family Worldwide Revenue | Die Buchstabenfußnote `(g)` verhindert den Zugriff auf die Skala im Tabellenkopf. | Die Zeile trotz Fußnote eindeutig finden und die Millionenskala des Tabellenkopfs anwenden. Der internationale Teilwert bleibt als weltweiter Wert abgelehnt. |
| PFE 2025-Q4 · Vyndaqel Family Worldwide Revenue | Die Buchstabenfußnote `(e)` verhindert den Zugriff auf die Skala im Tabellenkopf. | Die Zeile trotz Fußnote eindeutig finden und die Millionenskala des Tabellenkopfs anwenden. Die Bestätigung ohne belegte Skala bleibt ausgeschlossen. |
| WMT Q3 FY27 · Global eCommerce Sales Growth | Der Fließtext steht in einer Layout-Tabellenzelle. | 17 % aus dem Satz der weltweiten Kennzahl zuordnen. Ein regionaler Prozentsatz bleibt abgelehnt. |
| WMT Q2 FY27 · Global eCommerce Sales Growth | Der Fließtext steht in einer Layout-Tabellenzelle. | 23 % aus dem Satz der weltweiten Kennzahl zuordnen. Ein regionaler Prozentsatz bleibt abgelehnt. |
| WMT Q1 FY27 · Global eCommerce Sales Growth | Der Fließtext steht in einer Layout-Tabellenzelle. | 26 % aus dem Satz der weltweiten Kennzahl zuordnen. Ein regionaler Prozentsatz bleibt abgelehnt. |
| WMT Q4 FY26 · Global eCommerce Sales Growth | Der Fließtext steht in einer Layout-Tabellenzelle. | 24 % aus dem Satz der weltweiten Kennzahl zuordnen. Ein regionaler Prozentsatz bleibt abgelehnt. |
| NFLX Q4’24 · Paid Memberships | Für `Global Streaming Paid Memberships` fehlt die erkannte Millionenskala. | Die für Mitgliederzahlen belegte Millionenskala anwenden. Ein unskalierter Tabellenwert und eine nur für USD geltende Skala bleiben abgelehnt. |
| CAT 2026-Q3 · Construction Industries Segment Sales | Mehrere Zeilen heißen `Total Sales`. Die Ablehnung ist korrekt. | Für eine Bestätigung muss der Beleg die Zeile eindeutig dem Segment Construction Industries zuordnen. `Total Sales` allein bleibt abgelehnt. |
