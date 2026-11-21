---
title: fundterm MVP - Plan
type: feat
date: 2026-11-19
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# fundterm MVP - Plan

---

## Goal Capsule

- **Objective:** Ein Privatanleger kann fundterm mit einem Befehl lokal installieren und für jede US-gelistete Firma (inklusive ausländischer Emittenten wie ASML oder Nebius) Financials, firmenspezifische KPIs, Analystenkonsens, News und Filings an einem Ort sehen. Jede angezeigte KPI-Zahl ist entweder bis zum Satz im Original-Filing belegt oder deutlich als unbestätigt markiert. Das Tool läuft ohne API-Keys und ohne bezahlte Datenquellen.
- **Means:** Lokale Python-App (FastAPI + DuckDB) mit eingebautem React-Frontend, deterministischen Daten-Adaptern (SEC EDGAR, Yahoo, Google News) und LLM-gestützter KPI-Extraktion mit deterministischer Belegprüfung (KTD1, KTD6, KTD9).
- **Autorität:** Product Contract (R-IDs) vor Planning Contract (KTDs) vor Implementation Units. Bei Widerspruch gewinnt die R-ID bei Produktverhalten, die KTD beim Mechanismus.
- **Execution profile.** Meilensteine 1–3 bilden zusammen den Basis-Commit „Meilensteine 1–3“. Meilenstein 4 baut direkt auf diesem Commit auf. Ab Meilenstein 4 bekommt jeder Meilenstein nach der Verifikation einen eigenen Commit, bevor der nächste beginnt. Der Nutzer prüft die folgenden Meilensteine einzeln. Das GitHub-Repository bleibt privat, bis PR5 gemergt ist.
- **Stop conditions:** Anhalten und den Nutzer fragen, wenn (a) SEC- oder Yahoo-Endpunkte sich so verhalten, dass eine R-ID nicht erfüllbar ist, (b) die KPI-Genauigkeit auf dem Testset nach zwei Prompt-Iterationen unter der Schwelle in Success Criteria bleibt, (c) „Sign in with ChatGPT“ keine strukturierte Ausgabe erlaubt und der Function-Tool-Fallback ebenfalls scheitert.
- **Wer abschließt:** Claude baut mit `ce-work` Meilenstein für Meilenstein. Der Nutzer prüft und mergt jeden PR und entscheidet über die Veröffentlichung.

---

## Product Contract

### Summary

fundterm ist ein lokales Open-Source-Terminal für Fundamentalanalyse von US-gelisteten Aktien. Es sammelt Financials aus SEC-XBRL-Daten, Kurse, Analystendaten und News aus Yahoo und Google News und speichert alles lokal. Firmenspezifische KPIs (z. B. Netflix-Abonnenten) zieht ein LLM aus Earnings-Pressemitteilungen und Quartalsberichten. Jede Zahl wird dabei automatisch gegen den Originaltext geprüft. Als LLM dienen ein lokales Modell oder das eigene ChatGPT-Abo des Nutzers.

### Problem Frame

Kostenlose Finanzportale zeigen Standard-Financials, aber keine firmenspezifischen KPIs. Diese gibt es nur in teuren Terminals (Bloomberg, FactSet) oder kostenpflichtigen Diensten (Fiscal.ai). Open-Source-Werkzeuge wie OpenBB lösen den Datenzugang, sind aber Bibliotheken für Programmierer und bringen keine KPI-Extraktion mit. Gleichzeitig sind LLMs jetzt gut genug, KPIs aus Pressemitteilungen zu lesen, erfinden aber gelegentlich Zahlen. Ein Tool, das KPIs nur mit überprüftem Beleg als bestätigt ausweist und alles andere als unbestätigt kennzeichnet, schließt diese Lücke für Privatanleger.

### Requirements

**Installation und Betrieb**

- R1. fundterm installiert sich per `pip install` oder `uvx` und öffnet sich nach einem Startbefehl im Browser auf `127.0.0.1`. Docker und Node sind für Nutzer nicht nötig.
- R2. Alle Kernfunktionen laufen ohne API-Key. FMP- und Finnhub-Keys sind optional und ergänzen nur Daten.
- R3. Beim ersten Start fragt fundterm Name und E-Mail für die SEC-Kennung ab und speichert sie nur lokal.
- R4. Geladene Daten und extrahierte KPIs liegen in einer lokalen Datenbank. Eine erneut geöffnete Firma lädt nur Neues nach.

**Firmenseite**

- R5. Suche nach Ticker oder Firmenname findet jede bei der SEC registrierte, US-gelistete Firma. Eine Watchlist speichert Firmen lokal.
- R6. Tab „Übersicht“ zeigt Kursgraph, zentrale Kennzahlen und die neuesten News.
- R7. Tab „Financials“ zeigt GuV, Bilanz und Cashflow, jährlich und quartalsweise, mindestens 10 Jahre, wo verfügbar, jeweils mit Graph. Abgeleitete Werte (z. B. Q4 = Geschäftsjahr minus 9 Monate) sind als abgeleitet markiert.
- R8. Für ausländische Emittenten (20-F/6-K) zeigt der Tab Jahreswerte aus SEC-XBRL und Quartalswerte aus Yahoo oder aus 6-K-Extraktion, mit Angabe der Quelle.
- R9. Tab „Filings“ listet die Filings der Firma mit Link zum Original.
- R10. Tab „News“ zeigt eine zusammengeführte, duplikatfreie Liste aus allen Quellen mit Quelle und Datum.

**Analysten**

- R11. Tab „Analysten“ zeigt die Kursziel-Spanne (Tief, Konsens, Hoch) gegen den aktuellen Kurs, Rating und Kursziel pro Bank mit Datum und Änderung, die Rating-Verteilung über die Zeit, Umsatz- und EPS-Konsens für laufendes und nächstes Geschäftsjahr mit Spanne und Anzahl Analysten sowie Beat/Miss-Historie.

**KPIs**

- R12. Für eine Firma schlägt das LLM eine KPI-Liste vor, ausgehend von einer Branchenvorlage. Der Nutzer kann sie bearbeiten. Die Liste wird pro Firma gespeichert und für alle Quartale verwendet.
- R13. KPIs werden aus 8-K-Earnings-Pressemitteilungen (Exhibit 99.1), 10-Q/10-K und bei ausländischen Emittenten aus 6-K extrahiert. Standardumfang sind die letzten 8 Quartale, ältere auf Knopfdruck.
- R14. Jede vom LLM gelieferte Zahl trägt Quelle (Filing, Dokument) und den exakten Satz. Steht Satz oder Zahl nicht im Original, wird der Wert als „unbestätigt“ markiert und nie stillschweigend übernommen.
- R15. Ein Klick auf einen KPI-Wert zeigt die Fundstelle im Originaltext.

**LLM-Anbindung**

- R16. Der Nutzer kann ein lokales Modell nutzen: fundterm erkennt die Hardware, schlägt passende Modelle vor, lädt sie herunter und betreibt sie.
- R17. Der Nutzer kann sich mit seinem ChatGPT-Abo über das offizielle „Sign in with ChatGPT“ anmelden.
- R18. Eine Schnittstelle für API-Keys (OpenAI-kompatibel, z. B. OpenRouter) existiert.
- R19. Ein Claude-Code-Adapter (`claude -p`) existiert nur für die Entwicklung und ist in keinem veröffentlichten Paket enthalten.

**Qualität und Veröffentlichung**

- R20. Ein Testset aus rund 10 Firmen mit von Hand geprüften KPIs misst die Extraktionsgenauigkeit pro Modell und Prompt-Version.
- R21. Das Projekt steht unter Apache-2.0. Übernommener OpenBB-Code behält Copyright-Hinweise und NOTICE und ist als geändert markiert.
- R22. README und UI weisen darauf hin, dass Yahoo-Daten nur für persönlichen Gebrauch gedacht sind und fundterm keine Daten weiterverteilt.

### Key Decisions

- **Lokal statt gehostet.** Der Nutzer betreibt alles selbst, mit eigenen Daten-Abrufen, darum gibt es keine Serverkosten und keine Datenweitergabe. Governs R1, R4, R22. (session-settled: user-approved — chosen over gehostete Website: Datenlizenzen verbieten Weitergabe, Serverkosten entfallen)
- **KPI-Extraktion ist Kern des MVP.** Größtes Alleinstellungsmerkmal und größtes Risiko, darum früh beweisen. Governs R12, R13. (session-settled: user-approved — chosen over reine Firmenseite oder Screener zuerst: KPI-Machbarkeit muss früh feststehen)
- **Jede LLM-Zahl braucht einen geprüften Beleg.** Governs R14, R15. (session-settled: user-approved — chosen over ungeprüfte LLM-Werte: ohne Beleg keine vertrauenswürdige Analyse)
- **KPI-Liste vom LLM vorgeschlagen, mit Branchenvorlagen als Start.** Governs R12. (session-settled: user-approved — chosen over feste Branchenvorlagen oder rein manuelle Pflege: passt sich jeder Firma an)
- **Analysten-Tab im MVP, ohne Einzel-Schätzungen pro Analyst.** Einzelschätzungen für Umsatz oder andere Kennzahlen gibt es nur bei kostenpflichtigen Anbietern. Governs R11. (session-settled: user-directed — vom Nutzer hinzugefügt; Einzel-Schätzungen verworfen, weil nur kostenpflichtig erhältlich)
- **LLM über lokales Modell oder ChatGPT-Abo, API-Keys nur als Option.** Governs R16, R17, R18. (session-settled: user-directed — chosen over API-Key als Standard: API-Nutzung ist dem Nutzer zu teuer)
- **Kein Claude-Abo-Login im veröffentlichten Tool.** Anthropic verbietet Drittanbieter-Apps die Nutzung von Pro/Max-Abos. Governs R19. (session-settled: user-directed — chosen over Claude-CLI-Anbindung im Release: verstößt gegen Anthropics Bedingungen; nur private Entwicklung)
- **Apache-2.0.** Governs R21. (session-settled: user-approved — chosen over MIT und AGPL-3.0: freizügig wie OpenBB, mit Patentschutz)

### Success Criteria

- Für NFLX, UBER und NVDA zeigt die KPI-Seite nach Bestätigung der KPI-Liste 8 Quartale KPIs, davon mindestens 95 % mit dem Status „bestätigt“ und laut Testset korrekt, gemessen mit dem Claude-Code-Adapter. Werte, die die Firma in einem Quartal nicht berichtet (z. B. Netflix-Mitgliedschaften seit 2025), zählen nicht zur Basis.
- Eine Firma ohne Cache lädt Übersicht und Financials in unter 10 Sekunden. Ein erneuter Aufruf mit Cache braucht unter 1 Sekunde.
- Das beste empfohlene lokale Modell erreicht auf dem Testset eine dokumentierte Genauigkeit. Das Ergebnis wird im README berichtet, auch wenn es unter der Claude-Genauigkeit liegt.
- ChatGPT-Adapter und empfohlenes lokales Modell erzeugen auf dem Testset 0 Werte mit Status „bestätigt“, die falsch sind. Ihre Genauigkeit steht im README, ohne feste Schwelle.

### Scope Boundaries

- Kein Analyse-Chat, keine News-Zusammenfassungen, kein Screener: alles Version 2.
- Keine Märkte außerhalb von SEC-registrierten Firmen. Deutsche Firmen ohne US-Listing sind nicht abgedeckt.
- Keine Desktop-App im MVP.
- Keine Echtzeit-Kurse. Kurse sind so aktuell, wie Yahoo sie liefert.

Erwogen und nicht gebaut:

- Kein OCR- oder Vision-Pfad für 6-K-Exhibits, die nur als PDF oder Bild vorliegen. Diese werden als „nicht unterstützt“ markiert. Ändern, wenn das Testset zeigt, dass relevante Firmen betroffen sind.
- Keine Zweitprüfung der KPIs durch ein zweites LLM. Die deterministische Belegprüfung (KTD9) reicht. Ändern, wenn das Testset bestätigte, aber falsch zugeordnete Werte zeigt (richtige Zahl, falscher KPI).
- Kein gemeinsamer Daten-Cache oder Proxy zwischen Nutzern, wegen Yahoo- und SEC-Bedingungen (R22).

#### Deferred to Follow-Up Work

- Gemini- oder weitere Abo-Anbindungen, falls Anbieter offizielle Wege öffnen.
- Mehr Analysten-Historie über FMP- oder Finnhub-Keys.

### Open Questions

Keine offenen Fragen. Entschieden am 2026-11-19:

- **Claude-Adapter im Repo:** `src/fundterm/llm/dev_claude/` bleibt im Repo. Das Repo ist bis zum MVP privat. Wheel und sdist schließen den Adapter weiterhin aus (KTD12). Vor dem Umstellen auf öffentlich erneut prüfen. (session-settled: user-approved)
- **Release-Schwelle für ChatGPT und lokale Modelle:** Keine feste Genauigkeits-Schwelle. Die Genauigkeit wird im README berichtet. Harte Schwelle für jeden veröffentlichten Adapter: 0 Werte mit Status „bestätigt“, die laut Testset falsch sind. Grund: Unbestätigte Werte sind sichtbar markiert. Schaden entsteht nur durch falsch bestätigte Werte. (session-settled: planner-recommended, user deferred)

### Dependencies

- SEC EDGAR (`data.sec.gov`, `www.sec.gov`): höchstens 10 Anfragen pro Sekunde, eindeutige User-Agent-Kennung Pflicht.
- Yahoo über `yfinance` 1.8.x: inoffiziell, kann ohne Vorwarnung brechen.
- OpenAI „Sign in with ChatGPT“: im Preview-Status.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Backend: Python 3.12, FastAPI, DuckDB, `uv`, async `httpx`.** DuckDB speichert spaltenorientiert in einer Datei und eignet sich für Zeitreihen-Abfragen. (session-settled: user-approved — chosen over SQLite und reinen In-Memory-Cache: analytische Abfragen über Zeitreihen, eine Datei)
- KTD2. **Frontend: React + TypeScript + Vite, shadcn/ui, TradingView Lightweight Charts für Kurse, Apache ECharts für Financials.** Fertig gebaut im Python-Wheel enthalten. (session-settled: user-approved — chosen over Streamlit/Dash, Terminal-UI und Desktop-App: sauberste Dashboards und Graphen)
- KTD3. **Auslieferung des Frontends über `app.frontend("/", directory=..., fallback="index.html")` aus FastAPI.** API-Routen unter `/api` haben Vorrang, fehlende Assets liefern echte 404. Ein Hatchling-Build-Hook baut das Frontend in `src/fundterm/web/dist` und meldet es als Build-Artefakt an. Der Hook ist standardmäßig aus, damit Python-only-Entwickler kein Node brauchen. Pfad über `importlib.resources`, nie über das Arbeitsverzeichnis. Quelle: fastapi.tiangolo.com/tutorial/frontend, hatch.pypa.io/latest/config/build.
- KTD4. **Eigene schlanke Daten-Adapter statt `openbb` als Abhängigkeit.** Code aus OpenBB-Providern wird übernommen, wo er passt, mit Apache-Hinweis (R21). (session-settled: user-approved — chosen over `openbb` als Abhängigkeit: großes Paket, viele Abhängigkeiten, wenig Kontrolle über das Schema)
- KTD5. **Ein gemeinsamer Token-Bucket bei 8 Anfragen/Sekunde für alle SEC-Aufrufe.** Die SEC sperrt IPs 10 Minuten lang, wenn das Limit überschritten wird. Ein Bucket für alle Clients verhindert, dass parallele Ladevorgänge sich addieren. User-Agent aus R3.
- KTD6. **XBRL-Normalisierung über Perioden aus `start`/`end`, nicht aus `fy`/`fp`.** Dauer bestimmt die Periode (~90 Tage = Quartal, ~365 = Jahr). Duplikate werden über (Tag, Einheit, Start, Ende) zusammengeführt, das zuletzt eingereichte Filing gewinnt. Q4 = Geschäftsjahr minus 9 Monate nur für Flussgrößen, nie für Bilanzwerte oder EPS. Cashflow-Werte stehen in 10-Qs nur kumuliert seit Jahresbeginn (~180 und ~270 Tage): Q2 = 6 Monate minus Q1, Q3 = 9 Monate minus 6 Monate. Alle so berechneten Werte gelten als abgeleitet. Pro Kennzahl gibt es eine geordnete Liste von Tag-Alternativen (z. B. `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`). IFRS-Fakten (`ifrs-full`) haben eine eigene Zuordnung. Quelle: SEC EDGAR API-Doku.
- KTD7. **Austauschbare Datenprovider über eine gemeinsame Schnittstelle pro Datentyp** (Financials, Kurse, Schätzungen, News). Yahoo kann brechen oder gesperrt werden, darum muss jeder Provider ersetzbar sein und jedes Panel einzeln ausfallen dürfen.
- KTD8. **LLM-Schicht über das offizielle `openai`-SDK mit `base_url`, nicht über LiteLLM.** Ollama, llama-server und OpenRouter bieten OpenAI-kompatible Endpunkte. ChatGPT-Abo und `claude -p` sind eigene Adapter hinter derselben Schnittstelle. LiteLLM wurde 2026 zweimal auf PyPI kompromittiert (März: 1.82.7/1.82.8; Oktober: 1.107.0 mit Schadcode beim Python-Start). Da `uvx` Abhängigkeiten auf jedem Nutzerrechner auflöst, träfe eine solche Version alle Nutzer. `uv.lock` mit Hashes schützt nur Entwicklung und CI, weil `pip` und `uvx` beim Nutzer nur die Wheel-Metadaten lesen. Darum werden alle direkten und transitiven Laufzeit-Abhängigkeiten aus `uv.lock` als exakte `==`-Versionen in die Wheel-Metadaten übernommen. Ein CI-Test (U19) prüft, dass Metadaten und `uv.lock` übereinstimmen.
- KTD9. **Belegprüfung deterministisch, in drei Schritten.**
  1. Text beidseitig normalisieren: HTML zu Text mit Tabellenzeilen, NFKC, Striche und Leerzeichen vereinheitlichen, Fußnotenmarker entfernen.
  2. Zitat suchen: exakter Treffer, sonst unscharfer Vergleich (rapidfuzz `partial_ratio` ≥ 95).
  3. Zahl prüfen: Zahl aus dem Zitat parsen, mit Skala aus Wort oder Tabellenkopf multiplizieren („in millions“), mit dem LLM-Wert in der Genauigkeit des Zitats vergleichen. Klammern = negativ.
  4. Periode prüfen: Enthält das Zitat mehr als eine Zahl (z. B. Tabellenzeile mit Vorjahr und laufendem Jahr), nennt das LLM die Spalte. Die Zahl muss an dieser Position stehen, und der Spaltenkopf muss die angefragte Periode enthalten.
  Fehlschlag in einem Schritt ergibt „unbestätigt“ (R14). Das LLM darf Werte nicht „reparieren“. Wo ein XBRL-Tag existiert (z. B. Umsatz), wird zusätzlich auf 0,5 % gegengeprüft.
- KTD10. **Strukturierte Ausgabe per JSON-Schema, flach und ohne `$ref`.** Ollama (`format`) und llama.cpp (`json_schema`) verwerfen nicht unterstützte Schema-Teile stillschweigend. Darum wird jede Antwort mit Pydantic validiert. Thinking wird für Extraktionsaufrufe abgeschaltet.
- KTD11. **„Sign in with ChatGPT“ über OAuth mit PKCE und dynamischer Registrierung, Aufrufe direkt an `/v1/responses`, ohne Codex-App-Server.** Redirect `http://127.0.0.1:<port>/auth/callback`. Erste Anmeldung mit `client_id=dynamic_agent_client`, die zurückgegebene ID wird gespeichert. Pflicht: `store:false`, `stream:true`, Anweisungen über `instructions` statt System-Rolle, keine `temperature`. Tokens werden atomar mit Dateirechten 0600 gespeichert. Quelle: developers.openai.com/siwc/token-sharing-open-source. (session-settled: user-directed — chosen over Claude-Abo-Anbindung und API-Key als Standard: offizieller Weg, kein Bedingungsverstoß) **Konflikt mit Sitzungsstand:** Besprochen waren ein Client-ID-Antrag und der Codex-App-Server. Die Recherche zeigt, dass Open-Source-Apps sich selbst registrieren (der Antrag ist nur für kommerzielle Partner) und dass der App-Server unnötig ist, weil er das `codex`-Binary voraussetzt. Der Antragstext entfällt damit.
- KTD12. **Claude-Code-Adapter nur bei `FUNDTERM_DEV=1`, in einem eigenen Modul, das der Wheel-Build ausschließt.** Ein Test prüft im gebauten Wheel, dass das Modul fehlt. (session-settled: user-directed — chosen over Veröffentlichung der Claude-CLI-Anbindung: Anthropic verbietet sie für verteilte Apps)
- KTD13. **Lokale Modelle über Ollama als Standard, llama.cpp als Alternative.** Hardware-Erkennung: RAM über `psutil`, NVIDIA über `nvidia-ml-py` (nachgeladen), Apple Silicon mit ~70 % des gemeinsamen RAM als nutzbarem Grafikspeicher. Manuelle Auswahl immer möglich. Kandidaten nach benötigtem Gesamtspeicher inklusive Kontext: `qwen3.5:4b`/`qwen3-vl:4b` (~6 GB), `qwen3.5:9b` (~8 GB), `qwen3-vl:8b` (~12 GB), `qwen3.6:27b` (~18–24 GB). Empfohlen wird der größte Kandidat, dessen Bedarf in den nutzbaren Speicher passt. Nutzbar sind bei Apple Silicon ~70 % des RAM, bei NVIDIA ~90 % des Grafikspeichers. Die Standardempfehlung entscheidet das Testset. Downloads bevorzugt über offizielle Ollama-Tags, Hugging Face (`huggingface_hub`) für GGUF bei llama.cpp. (session-settled: user-directed — vom Nutzer gewünscht, mit Hardware-Erkennung und Hugging-Face-Download)
- KTD14. **Lokale API geschützt: Bindung nur an `127.0.0.1`, Prüfung des `Host`-Headers, verändernde Routen nur mit `Content-Type: application/json`.** Jede Route, die LLM-Aufrufe, KPI-Extraktion oder Modell-Downloads auslöst, ist POST. GET-Routen lösen nie LLM-Aufrufe oder Downloads aus. Ein vorhandener `Origin`-Header, der nicht der eigenen Origin entspricht, wird abgelehnt. Ohne Schutz könnte eine beliebige Webseite per DNS-Rebinding oder Formular-Post LLM-Aufrufe über das ChatGPT-Abo des Nutzers auslösen. Das bemerkt niemand rechtzeitig.
- KTD15. **Dokumente für die KPI-Extraktion: 8-K mit Item 2.02, daraus das Dokument vom Typ `EX-99.1` laut Filing-Index.** Fallback über Dateinamen (`*ex99*`) und `EX-99.2`. 6-K werden zuerst als Ergebnis-Mitteilung oder nicht klassifiziert (Stichwörter, dann LLM), nur Ergebnis-Mitteilungen werden extrahiert.

### High-Level Technical Design

**Komponenten**

```mermaid
flowchart TB
  UI[React-Frontend im Browser] -->|/api JSON| API[FastAPI]
  API --> SVC[Services: Firma, Financials, KPIs, Analysten, News]
  SVC --> DB[(DuckDB)]
  SVC --> PROV[Datenprovider]
  PROV --> SEC[SEC EDGAR + Token-Bucket]
  PROV --> YF[Yahoo / yfinance]
  PROV --> GN[Google News RSS]
  SVC --> KPI[KPI-Pipeline]
  KPI --> LLM[LLM-Schicht]
  LLM --> OLL[Ollama / llama.cpp]
  LLM --> CG[ChatGPT-Abo /v1/responses]
  LLM --> OAI[OpenAI-kompatibler API-Key]
  LLM -.nur FUNDTERM_DEV=1.-> CC[claude -p]
```

**KPI-Pipeline pro Quartal**

```mermaid
flowchart TB
  A[Filings aus submissions] --> B{Formular}
  B -->|8-K Item 2.02| C[EX-99.1 aus Filing-Index]
  B -->|10-Q / 10-K| D[Hauptdokument]
  B -->|6-K| E{Ergebnis-Mitteilung?}
  E -->|nein| X[überspringen]
  E -->|PDF/Bild| U[nicht unterstützt markieren]
  E -->|ja| C
  C --> F[HTML zu normalisiertem Text]
  D --> F
  F --> G[LLM: Wert + exaktes Zitat je KPI, JSON-Schema]
  G --> H{Belegprüfung KTD9}
  H -->|Zitat und Zahl gefunden| I[bestätigt + Offset speichern]
  H -->|nicht gefunden| J[unbestätigt speichern]
```

**Status eines KPI-Werts**

```mermaid
stateDiagram-v2
  [*] --> ausstehend
  ausstehend --> bestaetigt: Belegprüfung bestanden
  ausstehend --> unbestaetigt: Zitat oder Zahl fehlt
  ausstehend --> fehlgeschlagen: LLM-Fehler oder ungültiges JSON
  fehlgeschlagen --> ausstehend: erneut extrahieren
  unbestaetigt --> ausstehend: erneut extrahieren
  bestaetigt --> ausstehend: KPI-Liste geändert oder Prompt-Version neu
```

**Laden einer Firmenseite**

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as DuckDB
  participant S as SEC
  B->>A: GET /api/company/NFLX
  A->>D: Cache und letztes Filing-Datum
  A->>S: submissions (über Token-Bucket)
  alt neues Filing
    A->>S: companyfacts
    A->>D: normalisieren und speichern
  end
  A-->>B: Daten aus DuckDB
  Note over B,A: Kurse, Analysten und News laden pro Panel getrennt und dürfen einzeln ausfallen
```

### Output Structure

```text
fundterm/
  pyproject.toml
  uv.lock
  hatch_build.py
  LICENSE
  NOTICE
  README.md
  src/fundterm/
    __main__.py
    app.py
    config.py
    security.py
    api/
    db/
    providers/
      sec/
      yahoo/
      news/
    services/
    kpi/
      templates/
    llm/
      dev_claude/
    local_models/
    web/dist/          (Build-Artefakt, nicht im Git)
  frontend/
    package.json
    src/
  tests/
    fixtures/
  eval/
    companies/
  docs/
    plan.md
```

### Assumptions

- Die 95-%-Schwelle in Success Criteria ist ein Startwert, den der Nutzer nach dem ersten Testset-Lauf anpassen kann.
- Branchenvorlagen für KPIs entstehen zuerst für die Branchen der Testset-Firmen (Streaming, Mobilität, Halbleiter, Halbleiter-Ausrüstung, Cloud/KI-Infrastruktur) und wachsen danach.
- Kursdaten und Analystendaten haben im Cache eine Gültigkeit von 15 Minuten bzw. 24 Stunden. News 30 Minuten.

### Sequencing

PR1 legt Gerüst, Speicher und SEC-Financials an. PR2 baut darauf die Firmenseite. PR3 ergänzt Yahoo und News. PR4 liefert die KPI-Extraktion mit dem Claude-Code-Adapter für Tests. PR5 ergänzt lokale Modelle, ChatGPT-Anmeldung und die Release-Prüfung. Die KPI-Extraktion kommt erst in PR4, weil sie Filing-Daten aus PR1 und die Oberfläche aus PR2 braucht.

### Risks

| Risiko | Folge | Gegenmaßnahme |
|---|---|---|
| Yahoo sperrt oder ändert Schnittstellen | Kurse, Analysten, News fehlen | Provider-Schnittstelle (KTD7), Cache, Backoff mit Zufallsanteil. Exakte Pins verlängern einen Ausfall bis zum nächsten Release, darum Patch-Release mit neuer `yfinance`-Version. Ein wöchentlicher Lauf von `pytest -m live` außerhalb der PR-CI meldet Brüche |
| SEC sperrt IP | 10 Minuten keine Filings | Token-Bucket (KTD5), Kennung pro Nutzer (R3) |
| „Sign in with ChatGPT“ bleibt Preview oder ändert sich | ChatGPT-Anbindung bricht | Lokales Modell als gleichwertiger Weg, Adapter isoliert |
| Strukturierte Ausgabe über ChatGPT nicht unterstützt | Keine verlässliche KPI-Ausgabe | Früher Test in U17, Fallback über Function-Tool-Schema |
| Kleine lokale Modelle zu ungenau | KPIs oft unbestätigt | Testset misst ehrlich, README nennt Genauigkeit, Belegprüfung verhindert erfundene Zahlen |
| Lieferkettenangriff auf Abhängigkeiten | Schadcode bei allen Nutzern | Wenige Abhängigkeiten, alle Laufzeit-Abhängigkeiten exakt in den Wheel-Metadaten gepinnt (KTD8) |
| Claude-Adapter landet versehentlich im Release | Bedingungsverstoß | Ausschluss im Build plus Test (KTD12) |

### Sources

- Recherche-Dossier: SEC-, Yahoo-, Paketierungs-, LLM- und ChatGPT-Details, Stand 2026-11-19 (lokale Datei, nur auf diesem Rechner).
- SEC EDGAR API: sec.gov/search-filings/edgar-application-programming-interfaces
- OpenAI „Sign in with ChatGPT“: developers.openai.com/siwc/token-sharing-open-source
- Anthropic-Bedingungen zu Abos: code.claude.com/docs/en/legal-and-compliance
- OpenBB-Lizenz (Apache-2.0): github.com/OpenBB-finance/OpenBB/blob/develop/LICENSE
- FastAPI SPA-Auslieferung: fastapi.tiangolo.com/tutorial/frontend
- Ollama Structured Outputs: docs.ollama.com/capabilities/structured-outputs

---

## Implementation Units

| U-ID | Titel | Wichtigste Dateien | Hängt ab von |
|---|---|---|---|
| U1 | Projektgerüst und Paketierung | `pyproject.toml`, `hatch_build.py`, `src/fundterm/app.py` | – |
| U2 | Lokale Sicherheit und Ersteinrichtung | `src/fundterm/security.py`, `src/fundterm/config.py` | U1 |
| U3 | DuckDB-Speicher und Cache | `src/fundterm/db/` | U1 |
| U4 | SEC-Client | `src/fundterm/providers/sec/client.py` | U2, U3 |
| U5 | XBRL-Normalisierung | `src/fundterm/providers/sec/normalize.py` | U4 |
| U6 | Firmen- und Financials-API | `src/fundterm/services/company.py`, `src/fundterm/api/` | U5 |
| U7 | Frontend-Gerüst, Suche, Watchlist | `frontend/src/` | U6 |
| U8 | Financials-Tab und Übersicht | `frontend/src/pages/company/` | U7 |
| U9 | Yahoo-Provider | `src/fundterm/providers/yahoo/` | U3 |
| U10 | News-Zusammenführung | `src/fundterm/providers/news/` | U9 |
| U11 | Tabs Analysten, News, Filings, Kursgraph | `frontend/src/pages/company/` | U8, U9, U10 |
| U12 | LLM-Schicht und Claude-Dev-Adapter | `src/fundterm/llm/` | U2 |
| U13 | Dokument-Pipeline | `src/fundterm/kpi/documents.py` | U4 |
| U14 | KPI-Extraktion und Belegprüfung | `src/fundterm/kpi/extract.py`, `src/fundterm/kpi/verify.py` | U12, U13 |
| U15 | KPI-Listen und KPI-Tab | `src/fundterm/kpi/templates/`, `frontend/src/pages/company/` | U14, U8 |
| U16 | Testset und Messung | `eval/` | U14 |
| U17 | ChatGPT-Anmeldung | `src/fundterm/llm/chatgpt/` | U12, U16 |
| U18 | Lokale Modelle | `src/fundterm/local_models/` | U12, U16 |
| U19 | Release-Prüfung und Dokumentation | `README.md`, `NOTICE`, `tests/test_release.py` | U17, U18 |

### PR1: Gerüst und SEC-Financials

Waits on: –

### U1. Projektgerüst und Paketierung

- **Goal:** Ein installierbares Paket, das mit `fundterm` startet und eine leere Seite im Browser öffnet.
- **Requirements:** R1, R21
- **Dependencies:** –
- **Files:** `pyproject.toml`, `uv.lock`, `hatch_build.py`, `LICENSE`, `NOTICE`, `src/fundterm/__main__.py`, `src/fundterm/app.py`, `frontend/package.json`, `frontend/vite.config.ts`, `frontend/src/main.tsx`, `tests/test_app.py`, `tests/test_wheel.py`
- **Approach:**
  1. `uv`-Projekt mit Hatchling als Build-Backend, Abhängigkeiten gepinnt (KTD8).
  2. Vite-Frontend mit React, TypeScript, Tailwind, shadcn/ui (KTD2).
  3. Build-Hook und Auslieferung nach KTD3.
  4. Startbefehl wählt freien Port, bindet an `127.0.0.1`, öffnet den Browser.
- **Execution note:** Hauptsächlich Paketierung. Rauchtest über Installation des gebauten Wheels in eine frische Umgebung ist wichtiger als Unit-Tests.
- **Test scenarios:**
  - `GET /api/health` liefert 200 mit Versionsnummer.
  - `GET /` liefert `index.html`, `GET /company/NFLX` (SPA-Route) liefert ebenfalls `index.html`.
  - `GET /assets/fehlt.js` liefert 404, nicht `index.html`.
  - Gebautes Wheel enthält `fundterm/web/dist/index.html`.
- **Verification:** `uvx --from dist/fundterm-*.whl fundterm` öffnet die Seite in einer Umgebung ohne Node.

### U2. Lokale Sicherheit und Ersteinrichtung

- **Goal:** Die lokale API ist gegen fremde Webseiten geschützt, und die SEC-Kennung wird beim ersten Start erfasst.
- **Requirements:** R3
- **Dependencies:** U1
- **Files:** `src/fundterm/security.py`, `src/fundterm/config.py`, `src/fundterm/api/settings.py`, `frontend/src/pages/setup/`, `tests/test_security.py`, `tests/test_config.py`
- **Approach:**
  1. Middleware nach KTD14.
  2. Konfiguration in einem Nutzerverzeichnis (`platformdirs`), Datei mit Rechten 0600.
  3. Ersteinrichtungs-Seite für Name und E-Mail. Ohne Kennung sind SEC-Aufrufe gesperrt und die UI leitet zur Einrichtung.
- **Test scenarios:**
  - Anfrage mit `Host: evil.example` liefert 403.
  - POST mit `Content-Type: application/x-www-form-urlencoded` auf eine verändernde Route liefert 415.
  - Ohne gespeicherte Kennung liefert `/api/company/NFLX` einen Fehler „Einrichtung nötig“.
  - Gespeicherte Kennung erscheint nach Neustart wieder, Datei hat Rechte 0600.
  - Ungültige E-Mail wird abgelehnt.
  - GET auf eine KPI-Route startet keine Extraktion.
  - POST mit fremdem `Origin`-Header liefert 403.
- **Verification:** Erster Start zeigt die Einrichtung, zweiter Start nicht mehr.

### U3. DuckDB-Speicher und Cache

- **Goal:** Ein Speicher für Firmen, Fakten, Kurse, Schätzungen, News, Dokumente und KPIs mit Gültigkeitsdauer pro Datentyp.
- **Requirements:** R4
- **Dependencies:** U1
- **Files:** `src/fundterm/db/schema.py`, `src/fundterm/db/migrations/`, `src/fundterm/db/repo.py`, `src/fundterm/db/cache.py`, `tests/test_db.py`
- **Approach:**
  1. Schema mit Versionsnummer und vorwärts gerichteten Migrationen, damit spätere Versionen bestehende Datenbanken übernehmen.
  2. Jeder Datensatz trägt Quelle und Abrufzeit.
  3. KPI-Werte speichern Wert, Einheit, Periode, Status, Dokument, Zitat, Zeichen-Offset, Modell und Prompt-Version.
  4. Ein Schreibzugriff zur Zeit. Gleichzeitige Ladevorgänge für dieselbe Firma werden zusammengelegt.
- **Test scenarios:**
  - Neue Datenbank wird angelegt und auf die aktuelle Schemaversion gebracht.
  - Datenbank mit älterer Schemaversion wird ohne Datenverlust migriert.
  - Cache-Eintrag innerhalb der Gültigkeit wird geliefert, danach als veraltet gemeldet.
  - Zwei gleichzeitige Ladevorgänge für NFLX lösen nur einen Abruf aus.
- **Verification:** Daten bleiben nach Neustart erhalten.

### U4. SEC-Client

- **Goal:** Zuverlässiger, ratenbegrenzter Zugriff auf Ticker-Liste, `submissions`, `companyfacts` und Filing-Dokumente.
- **Requirements:** R3, R5, R9
- **Dependencies:** U2, U3
- **Files:** `src/fundterm/providers/sec/client.py`, `src/fundterm/providers/sec/tickers.py`, `src/fundterm/providers/sec/filings.py`, `tests/providers/test_sec_client.py`, `tests/fixtures/sec/`
- **Approach:**
  1. Token-Bucket und Kennung nach KTD5, `Accept-Encoding: gzip`.
  2. Ticker-Liste (`company_tickers_exchange.json`) täglich zwischenspeichern, Suche über Ticker und Namen.
  3. `submissions` inklusive älterer Seiten (`filings.files[]`).
  4. Filing-Index lesen, um Dokumenttypen (z. B. `EX-99.1`) zu bestimmen.
  5. Bei 403 oder 429: Abruf anhalten, Nutzer im UI informieren, nicht wiederholen, bis 10 Minuten vergangen sind.
- **Patterns to follow:** OpenBB `openbb_sec`-Provider für Endpunkte und Parsing, mit Apache-Hinweis.
- **Test scenarios:**
  - 50 parallele Anfragen werden auf höchstens 8 pro Sekunde verteilt.
  - Jede Anfrage trägt den User-Agent aus der Konfiguration.
  - Suche „netflix“ und „NFLX“ finden dieselbe CIK, auf 10 Stellen aufgefüllt.
  - 403-Antwort sperrt weitere SEC-Aufrufe für 10 Minuten und liefert eine verständliche Fehlermeldung.
  - Filing-Index eines 8-K liefert das Dokument mit Typ `EX-99.1` (Fixture).
- **Verification:** Gegen die echte SEC liefert der Client für NFLX, ASML und NBIS Submissions und Companyfacts.

### U5. XBRL-Normalisierung

- **Goal:** Aus `companyfacts` entstehen saubere Jahres- und Quartalsreihen für GuV, Bilanz und Cashflow.
- **Requirements:** R7, R8
- **Dependencies:** U4
- **Files:** `src/fundterm/providers/sec/normalize.py`, `src/fundterm/providers/sec/concepts.py`, `tests/providers/test_normalize.py`, `tests/fixtures/sec/companyfacts/`
- **Approach:** Regeln nach KTD6. Eine Konzept-Tabelle ordnet jede angezeigte Kennzahl einer geordneten Tag-Liste für us-gaap und ifrs-full zu. Währung bleibt erhalten und wird angezeigt, keine Umrechnung im MVP.
- **Execution note:** Test-first mit echten Companyfacts-Ausschnitten von NFLX, AAPL (abweichendes Geschäftsjahr), ASML (IFRS) und NBIS.
- **Test scenarios:**
  - Ein Fakt, der in drei Filings vorkommt, erscheint einmal mit dem Wert des neuesten Filings.
  - Ein Zeitraum von 91 Tagen wird als Quartal erkannt, 364 Tage als Geschäftsjahr (52/53-Wochen-Jahr).
  - Q4-Umsatz wird als Geschäftsjahr minus 9 Monate abgeleitet und als abgeleitet markiert.
  - Für Bilanzwerte und EPS wird kein Q4 abgeleitet.
  - AAPL-Geschäftsjahr endet im September; Perioden stimmen mit dem Geschäftsjahr überein, nicht mit dem Kalenderjahr.
  - Umsatz von NFLX wird über einen Tag-Wechsel im Lauf der Jahre lückenlos zusammengesetzt.
  - ASML-Umsatz kommt aus `ifrs-full:Revenue` in EUR.
  - Restatement: der neuere Wert wird angezeigt, der ältere bleibt gespeichert.
  - Operativer Cashflow von NFLX für Q2 und Q3 wird aus den kumulierten 6- und 9-Monats-Werten abgeleitet und als abgeleitet markiert.
- **Verification:** Umsatz und Nettogewinn von NFLX der letzten 10 Jahre stimmen mit den 10-K-Werten überein.

### U6. Firmen- und Financials-API

- **Goal:** Endpunkte für Suche, Watchlist, Firmenstammdaten, Financials und Filings.
- **Requirements:** R4, R5, R7, R8, R9
- **Dependencies:** U5
- **Files:** `src/fundterm/services/company.py`, `src/fundterm/services/financials.py`, `src/fundterm/api/company.py`, `src/fundterm/api/watchlist.py`, `tests/api/test_company.py`
- **Approach:** Nachladen nur bei neuem Filing (Ablauf im Sequenzdiagramm). Antworten tragen pro Wert Quelle und das Kennzeichen „abgeleitet“. Ausländische Emittenten werden über die Formulartypen in `submissions` erkannt. Ihre Quartalswerte bleiben in PR1 leer und werden in U9 aus Yahoo ergänzt.
- **Test scenarios:**
  - Erster Aufruf von NFLX lädt Daten von der SEC, zweiter Aufruf ohne neues Filing nicht.
  - Neues Filing in `submissions` löst einen erneuten `companyfacts`-Abruf aus.
  - NBIS wird als ausländischer Emittent erkannt, Quartalswerte sind leer mit Hinweis auf Yahoo bzw. 6-K.
  - Unbekannter Ticker liefert 404.
  - Watchlist: hinzufügen, entfernen, nach Neustart vorhanden.
- **Verification:** API-Antworten für NFLX, ASML und NBIS sind vollständig und korrekt gekennzeichnet.

### PR2: Firmenseite mit Graphen

Waits on: PR1 (Mergereihenfolge). Eigener PR, weil der Nutzer jeden Meilenstein einzeln prüft und PR1 und PR2 zusammen zu groß für eine Prüfung wären.

### U7. Frontend-Gerüst, Suche, Watchlist

- **Goal:** App-Rahmen mit Suchleiste, Watchlist und Firmenseite mit Tabs.
- **Requirements:** R5
- **Dependencies:** U6
- **Files:** `frontend/src/App.tsx`, `frontend/src/components/search/`, `frontend/src/components/watchlist/`, `frontend/src/pages/company/CompanyPage.tsx`, `frontend/src/api/client.ts`, `frontend/src/**/*.test.tsx`
- **Approach:** Routing über URL (`/company/:ticker/:tab`), damit Tabs verlinkbar sind. Daten über einen typisierten API-Client mit Abfrage-Cache (TanStack Query). Helles und dunkles Design.
- **Test scenarios:**
  - Eingabe „net“ zeigt Netflix in den Vorschlägen, Enter öffnet `/company/NFLX/overview`.
  - Stern-Symbol fügt zur Watchlist hinzu, Watchlist zeigt die Firma.
  - Unbekannter Ticker in der URL zeigt eine Nicht-gefunden-Seite.
  - Fehlende SEC-Kennung leitet zur Einrichtung.
- **Verification:** Navigation zwischen Firmen und Tabs funktioniert ohne Neuladen der Seite.

### U8. Financials-Tab und Übersicht

- **Goal:** Financials als Tabelle und Graph sowie eine erste Übersicht mit Kennzahlen.
- **Requirements:** R6, R7, R8
- **Dependencies:** U7
- **Files:** `frontend/src/pages/company/FinancialsTab.tsx`, `frontend/src/pages/company/OverviewTab.tsx`, `frontend/src/components/charts/`, `frontend/src/**/*.test.tsx`
- **Approach:** Umschalter jährlich/quartalsweise, Auswahl einer Zeile zeigt ihren Graph (ECharts). Abgeleitete Werte erhalten eine Markierung mit Tooltip. Quelle pro Wert im Tooltip. Die Übersicht zeigt in PR2 nur SEC-basierte Kennzahlen, Kurs und News folgen in U11.
- **Test scenarios:**
  - Umschalten auf quartalsweise zeigt Quartalsspalten.
  - Abgeleiteter Q4-Wert trägt Markierung und Tooltip „abgeleitet: Geschäftsjahr minus 9 Monate“.
  - Fehlende Werte erscheinen als „–“, nicht als 0.
  - NBIS zeigt bei Quartalswerten einen Hinweis zur Quelle.
- **Verification:** Der Nutzer prüft NFLX, AAPL und ASML visuell.

### PR3: Kurse, News, Analysten

Waits on: PR2 (Mergereihenfolge). Eigener PR wegen der Prüfung pro Meilenstein durch den Nutzer.

### U9. Yahoo-Provider

- **Goal:** Kurse, Quartalszahlen ausländischer Emittenten, Analystendaten und Yahoo-News über eine austauschbare Schnittstelle.
- **Requirements:** R6, R8, R11
- **Dependencies:** U3
- **Files:** `src/fundterm/providers/base.py`, `src/fundterm/providers/yahoo/prices.py`, `src/fundterm/providers/yahoo/analysts.py`, `src/fundterm/providers/yahoo/financials.py`, `src/fundterm/services/analysts.py`, `src/fundterm/services/financials.py`, `src/fundterm/api/analysts.py`, `tests/providers/test_yahoo.py`, `tests/services/test_financials_fpi.py`, `tests/fixtures/yahoo/`
- **Approach:**
  1. Schnittstelle nach KTD7.
  2. `yfinance`-Aufrufe in einem Thread, nacheinander, mit Backoff und Zufallsanteil, Gültigkeitsdauer laut Assumptions.
  3. Analystendaten aus `analyst_price_targets`, `upgrades_downgrades` (Kursziel-Spalten optional), `recommendations`, `earnings_estimate`, `revenue_estimate`, `earnings_history`.
  4. Rating-Verteilung über die Zeit wird lokal fortgeschrieben, weil Yahoo nur wenige Monate liefert.
  5. Für ausländische Emittenten füllt der Financials-Service die Quartalswerte aus Yahoo-Quartalszahlen (R8), mit Quelle „Yahoo“ pro Wert. SEC-Jahreswerte haben Vorrang.
- **Test scenarios:**
  - Kurshistorie für NFLX wird als Zeitreihe gespeichert.
  - `upgrades_downgrades` ohne Kursziel-Spalten wird ohne Fehler verarbeitet, Kursziel bleibt leer.
  - Pro Bank wird nur das neueste Rating angezeigt, mit vorherigem Kursziel und Änderung.
  - `YFRateLimitError` führt zu Backoff und danach zum Fehlerstatus nur für dieses Panel.
  - Konsens-Antwort enthält Durchschnitt, Tief, Hoch und Anzahl Analysten für laufendes und nächstes Geschäftsjahr.
  - NBIS-Financials enthalten Quartalswerte aus Yahoo mit Quelle „Yahoo“, Jahreswerte bleiben aus SEC-XBRL.
- **Verification:** Analysten-API für NVDA liefert plausible Werte, verglichen mit der Yahoo-Webseite.

### U10. News-Zusammenführung

- **Goal:** Eine duplikatfreie News-Liste aus Yahoo und Google News.
- **Requirements:** R10
- **Dependencies:** U9
- **Files:** `src/fundterm/providers/news/google.py`, `src/fundterm/services/news.py`, `src/fundterm/api/news.py`, `tests/providers/test_news.py`, `tests/fixtures/news/`
- **Approach:** Google-News-Abfrage mit Firmennamen in Anführungszeichen plus Ticker, Zeitraum begrenzt. Links bleiben Google-Weiterleitungen. Duplikate über normalisierte Titel mit unscharfem Vergleich. Optional FMP/Finnhub bei vorhandenem Key (R2).
- **Test scenarios:**
  - Derselbe Artikel aus Yahoo und Google erscheint einmal, mit beiden Quellen.
  - Liste ist nach Datum absteigend sortiert.
  - Ausfall von Google News liefert trotzdem Yahoo-News.
  - Ohne Keys werden FMP und Finnhub nicht aufgerufen.
- **Verification:** News für UBER sind aktuell und ohne offensichtliche Duplikate.

### U11. Tabs Analysten, News, Filings, Kursgraph

- **Goal:** Die restlichen Tabs der Firmenseite und der Kursgraph in der Übersicht.
- **Requirements:** R6, R9, R10, R11
- **Dependencies:** U8, U9, U10
- **Files:** `frontend/src/pages/company/AnalystsTab.tsx`, `frontend/src/pages/company/NewsTab.tsx`, `frontend/src/pages/company/FilingsTab.tsx`, `frontend/src/components/charts/PriceChart.tsx`, `frontend/src/**/*.test.tsx`
- **Approach:** Kursgraph mit Lightweight Charts. Analysten-Tab mit Spannengraph (Tief/Konsens/Hoch gegen Kurs), Tabelle pro Bank, gestapeltem Verlauf der Ratings, Konsens-Tabelle und Beat/Miss-Graph. Jedes Panel zeigt bei Ausfall eine eigene Fehlermeldung, der Rest der Seite bleibt nutzbar.
- **Test scenarios:**
  - Spannengraph markiert den aktuellen Kurs relativ zu Tief, Konsens und Hoch.
  - Bank ohne Kursziel zeigt „–“ in der Kursziel-Spalte.
  - Ausfall der Analysten-API zeigt Fehler nur im Analysten-Tab.
  - Filings-Tab verlinkt auf das Original bei der SEC.
- **Verification:** Der Nutzer prüft alle Tabs für NVDA und NBIS.

### PR4: KPI-Extraktion

Waits on: PR3 (Mergereihenfolge). Eigener PR wegen der Prüfung pro Meilenstein durch den Nutzer.

### U12. LLM-Schicht und Claude-Dev-Adapter

- **Goal:** Eine Schnittstelle für strukturierte LLM-Aufrufe mit Adaptern für OpenAI-kompatible Endpunkte und, nur in der Entwicklung, `claude -p`.
- **Requirements:** R18, R19
- **Dependencies:** U2
- **Files:** `src/fundterm/llm/base.py`, `src/fundterm/llm/openai_compat.py`, `src/fundterm/llm/registry.py`, `src/fundterm/llm/dev_claude/adapter.py`, `src/fundterm/api/llm.py`, `frontend/src/pages/settings/LlmSettings.tsx`, `tests/llm/test_openai_compat.py`, `tests/llm/test_dev_claude.py`
- **Approach:**
  1. Schnittstelle: Eingabe Anweisungen, Text und JSON-Schema; Ausgabe validiertes Objekt oder typisierter Fehler (KTD10).
  2. OpenAI-kompatibler Adapter nach KTD8, Endpunkt und Key aus der Konfiguration.
  3. Claude-Adapter nach KTD12: ruft `claude -p` mit `--output-format json` als Unterprozess auf und wird nur registriert, wenn `FUNDTERM_DEV=1` gesetzt ist.
  4. Einstellungsseite zur Wahl des Anbieters.
- **Test scenarios:**
  - Gültige JSON-Antwort wird in das Pydantic-Modell übernommen.
  - Antwort, die nicht zum Schema passt, liefert einen Validierungsfehler, keinen Teilwert.
  - Ohne `FUNDTERM_DEV=1` ist der Claude-Adapter nicht wählbar.
  - Mit `FUNDTERM_DEV=1` und fehlendem `claude`-Befehl erscheint eine verständliche Fehlermeldung.
  - API-Key wird nie im Log oder in API-Antworten ausgegeben.
- **Verification:** Ein Testaufruf über den Claude-Adapter liefert ein validiertes Objekt.

### U13. Dokument-Pipeline

- **Goal:** Für jedes Quartal die richtigen Quelldokumente finden, herunterladen und als normalisierten Text speichern.
- **Requirements:** R13
- **Dependencies:** U4
- **Files:** `src/fundterm/kpi/documents.py`, `src/fundterm/kpi/text.py`, `src/fundterm/kpi/classify_6k.py`, `tests/kpi/test_documents.py`, `tests/kpi/test_text.py`, `tests/fixtures/filings/`
- **Approach:** Auswahl nach KTD15, Normalisierung nach KTD9 Schritt 1. Der normalisierte Text und die Zuordnung zu Zeichen-Offsets im Original werden gespeichert, damit R15 die Fundstelle anzeigen kann. PDF- oder Bild-Exhibits werden als „nicht unterstützt“ gespeichert.
- **Test scenarios:**
  - NFLX-8-K mit Item 2.02 liefert das Dokument `EX-99.1`.
  - 8-K ohne Item 2.02 wird übergangen.
  - Earnings-Mitteilung als `EX-99.2` wird über den Fallback gefunden.
  - NBIS-6-K mit Quartalszahlen wird als Ergebnis-Mitteilung erkannt, ein 6-K zur Hauptversammlung nicht.
  - Tabelle im HTML wird zu Textzeilen mit Trennzeichen, `(1,234)` bleibt erhalten.
  - Geschütztes Leerzeichen und Minuszeichen `−` werden vereinheitlicht.
- **Verification:** Für alle Testset-Firmen werden die Dokumente der letzten 8 Quartale gefunden.

### U14. KPI-Extraktion und Belegprüfung

- **Goal:** Aus einem Dokument und einer KPI-Liste entstehen KPI-Werte mit Status „bestätigt“ oder „unbestätigt“.
- **Requirements:** R13, R14
- **Dependencies:** U12, U13
- **Files:** `src/fundterm/kpi/extract.py`, `src/fundterm/kpi/verify.py`, `src/fundterm/kpi/numbers.py`, `src/fundterm/kpi/prompts/`, `src/fundterm/services/kpi.py`, `src/fundterm/api/kpi.py`, `tests/kpi/test_verify.py`, `tests/kpi/test_numbers.py`, `tests/kpi/test_extract.py`
- **Approach:**
  1. Prompt mit Versionsnummer, liefert pro KPI Wert, Einheit, Periode und exaktes Zitat, oder „nicht gefunden“.
  2. Lange Dokumente werden in Abschnitte geteilt, Treffer zusammengeführt.
  3. Belegprüfung nach KTD9, Status nach dem Zustandsdiagramm.
  4. Extraktion läuft im Hintergrund, die UI fragt den Fortschritt ab. Ein Abbruch speichert bereits fertige Quartale.
- **Execution note:** Belegprüfung und Zahlen-Parser test-first. Sie sind die Schutzschicht gegen erfundene Zahlen.
- **Test scenarios:**
  - Zitat „Trips grew 18% year-over-year to 3.12 billion“ mit Wert 3 120 000 000 wird bestätigt.
  - Gleiches Zitat mit Wert 3 210 000 000 wird als unbestätigt gespeichert.
  - Tabellenzeile mit laufendem Quartal und Vorjahresquartal: ein LLM-Wert gleich der Vorjahreszahl wird als unbestätigt gespeichert.
  - Zitat, das im Dokument nicht vorkommt, ergibt unbestätigt.
  - Tabellenwert „1,234“ unter Kopf „(in millions)“ wird als 1 234 000 000 erkannt.
  - `(45)` wird als −45 gelesen.
  - „12.5%“ wird als 0,125 gespeichert, „250 bps“ getrennt als Basispunkte.
  - Europäisches Format „1.234,5“ in einem 6-K wird korrekt gelesen.
  - Kleine Abweichung durch Zeilenumbruch in einer Tabellenzelle wird über den unscharfen Vergleich gefunden.
  - Ungültiges JSON vom LLM ergibt Status „fehlgeschlagen“, kein Wert wird gespeichert.
  - KPI, die im Dokument nicht vorkommt, wird als „nicht berichtet“ gespeichert, nicht als 0.
  - Umsatz-KPI, der mehr als 0,5 % vom XBRL-Wert abweicht, wird als unbestätigt markiert.
- **Verification:** Für NFLX entstehen über den Claude-Adapter 8 Quartale KPIs mit Status und Beleg.

### U15. KPI-Listen und KPI-Tab

- **Goal:** Pro Firma eine bearbeitbare KPI-Liste und ein KPI-Tab mit Zeitreihen, Status und Fundstelle.
- **Requirements:** R12, R13, R15
- **Dependencies:** U14, U8
- **Files:** `src/fundterm/kpi/templates/*.yaml`, `src/fundterm/kpi/propose.py`, `frontend/src/pages/company/KpiTab.tsx`, `frontend/src/components/kpi/SourceViewer.tsx`, `tests/kpi/test_propose.py`, `frontend/src/**/*.test.tsx`
- **Approach:**
  1. Branchenvorlagen als YAML laut Assumptions.
  2. Das LLM schlägt aus Vorlage und neuester Earnings-Mitteilung eine Liste vor. Der Nutzer bestätigt oder ändert sie, bevor extrahiert wird.
  3. Eine Änderung der Liste stößt nur für neue oder geänderte KPIs eine Extraktion an.
  4. KPI-Tab: Tabelle mit Quartalen als Spalten, Graph pro KPI, Status-Symbol, Klick öffnet die Fundstelle mit hervorgehobenem Zitat (Offsets aus U13). Die Fundstelle zeigt den normalisierten Text als reinen Text, nie das Original-HTML. Auch unbestätigte Werte zeigen das gelieferte Zitat.
  5. Zustände pro Zelle nach dem Zustandsdiagramm plus „nicht berichtet“, mit Fortschrittsanzeige während der Extraktion und „erneut versuchen“ bei Fehlern.
  6. Beim ersten Öffnen erscheint der Listenvorschlag als bearbeitbare Liste (hinzufügen, umbenennen, entfernen). Erst die Bestätigung startet die Extraktion.
  7. Knopf „ältere Quartale laden“.
- **Test scenarios:**
  - Für UBER enthält der Vorschlag Trips und Gross Bookings.
  - Bestätigung der vorgeschlagenen Liste startet die Extraktion, vorher läuft keine.
  - Fehlgeschlagene Zelle zeigt „erneut versuchen“, Klick startet die Extraktion nur für diese Zelle.
  - Hinzugefügter KPI löst Extraktion nur für diesen KPI aus.
  - Unbestätigter Wert trägt Warnsymbol und ist im Graph anders dargestellt.
  - Klick auf einen bestätigten Wert öffnet den Text und markiert das Zitat.
  - Ohne konfiguriertes LLM erklärt der Tab, wie man eines einrichtet.
- **Verification:** Der Nutzer prüft KPI-Tab und Fundstellen für NFLX und UBER.

### U16. Testset und Messung

- **Goal:** Ein wiederholbarer Genauigkeits-Test pro Modell und Prompt-Version.
- **Requirements:** R20
- **Dependencies:** U14
- **Files:** `eval/companies/*.yaml`, `eval/run.py`, `eval/report.py`, `tests/test_eval_report.py`
- **Approach:** Rund 10 Firmen (NFLX, UBER, NVDA, ASML, NBIS plus fünf aus anderen Branchen) mit von Hand geprüften KPI-Werten für 4–8 Quartale. Die Quelldokumente werden lokal zwischengespeichert, damit Läufe vergleichbar sind. Bericht: Treffer, falsch bestätigt, unbestätigt, fehlend, pro Firma und Modell. Läufe mit dem Claude-Adapter in kleinen Häppchen wegen Abo-Limits. Die Sollwerte gleicht der Nutzer ab, bevor sie als Referenz gelten.
- **Test scenarios:**
  - Bericht zählt einen bestätigten, aber falschen Wert als „falsch bestätigt“, getrennt von „unbestätigt“.
  - Lauf mit `--companies NFLX` misst nur NFLX.
  - Zwei Läufe mit unterschiedlicher Prompt-Version erscheinen getrennt im Bericht.
- **Verification:** Ein vollständiger Lauf mit dem Claude-Adapter liefert einen Bericht. Die Schwelle aus Success Criteria wird geprüft.

### PR5: Lokale Modelle, ChatGPT, Release

Waits on: PR4 (benötigt vor Start: U18 nutzt das Testset aus U16 zur Modellwahl). Eigener PR wegen der Prüfung pro Meilenstein durch den Nutzer.

### U17. ChatGPT-Anmeldung

- **Goal:** Anmeldung mit dem ChatGPT-Abo und strukturierte LLM-Aufrufe darüber.
- **Requirements:** R17
- **Dependencies:** U12, U16
- **Files:** `src/fundterm/llm/chatgpt/oauth.py`, `src/fundterm/llm/chatgpt/adapter.py`, `src/fundterm/llm/chatgpt/tokens.py`, `frontend/src/pages/settings/ChatGptLogin.tsx`, `tests/llm/test_chatgpt_oauth.py`, `tests/llm/test_chatgpt_adapter.py`
- **Approach:**
  1. Früher Test als erster Schritt: Unterstützt `/v1/responses` mit Abo-Token `text.format` als JSON-Schema? Wenn nicht, Function-Tool-Schema als Ausgabeformat. Wenn beides scheitert, gilt die Stop condition. Im selben Test: Akzeptiert die gespeicherte Client-ID einen anderen Loopback-Port? Wenn nicht, bekommt der Callback einen festen, konfigurierbaren Port.
  2. OAuth-Ablauf und Aufrufe nach KTD11.
  3. Modelle aus `GET /v1/models` des Kontos.
  4. Fehler `subscription_sharing_usage_limit_exceeded` als verständliche Meldung „Abo-Limit erreicht“.
  5. Knopf „Weiter mit ChatGPT“ nach den OpenAI-UI-Richtlinien.
  6. Testset-Lauf mit dem ChatGPT-Adapter (U16). Die Genauigkeit steht im README. Release-Bedingung: 0 falsch bestätigte Werte.
- **Test scenarios:**
  - Callback mit falschem `state` wird abgelehnt.
  - Erste Anmeldung speichert die dynamisch vergebene Client-ID, die zweite nutzt sie.
  - Abgelaufenes Access-Token wird über das Refresh-Token erneuert, neues Refresh-Token wird gespeichert.
  - Token-Datei hat Rechte 0600 und wird atomar geschrieben.
  - Anfrage enthält `store:false` und `stream:true`, keine `temperature` und keine System-Rolle.
  - Limit-Fehler erscheint als „Abo-Limit erreicht“.
- **Verification:** Anmeldung mit einem echten ChatGPT-Konto und eine KPI-Extraktion für NFLX gelingen.

### U18. Lokale Modelle

- **Goal:** Hardware erkennen, passendes Modell empfehlen, herunterladen und für die Extraktion nutzen.
- **Requirements:** R16
- **Dependencies:** U12, U16
- **Files:** `src/fundterm/local_models/hardware.py`, `src/fundterm/local_models/catalog.py`, `src/fundterm/local_models/ollama.py`, `src/fundterm/local_models/hf.py`, `frontend/src/pages/settings/LocalModels.tsx`, `tests/local_models/test_hardware.py`, `tests/local_models/test_catalog.py`
- **Approach:**
  1. Hardware-Erkennung und Kandidaten nach KTD13.
  2. Ollama: prüfen, ob installiert und erreichbar. Wenn nicht, Installationsanleitung zeigen statt selbst zu installieren. Modelle über die Ollama-API laden, Fortschritt in der UI.
  3. llama.cpp: GGUF über `huggingface_hub`, `llama-server` als OpenAI-kompatibler Endpunkt.
  4. Testset-Läufe für alle Kandidaten. Das Ergebnis bestimmt die Standardempfehlung pro Speicherstufe.
- **Test scenarios:**
  - Mac mit Apple Silicon und 16 GB RAM: Empfehlung höchstens ~11 GB Modellgröße.
  - NVIDIA-GPU mit 12 GB: empfohlen wird der größte Kandidat mit Bedarf bis ~10,8 GB, nicht `qwen3-vl:8b`.
  - Ohne GPU und mit 8 GB RAM: kleinstes Modell mit Hinweis auf geringe Genauigkeit.
  - `nvidia-ml-py` nicht installiert: Erkennung fällt auf RAM zurück, ohne Fehler.
  - Ollama nicht erreichbar: UI zeigt Anleitung.
  - Manuelle Modellwahl überschreibt die Empfehlung.
- **Verification:** Extraktion für NFLX mit dem empfohlenen lokalen Modell läuft auf dem Rechner des Nutzers. Testset-Ergebnis steht im Bericht.

### U19. Release-Prüfung und Dokumentation

- **Goal:** Das Paket ist veröffentlichungsbereit, ohne Claude-Adapter, mit Lizenz- und Datenhinweisen.
- **Requirements:** R19, R21, R22
- **Dependencies:** U17, U18
- **Files:** `README.md`, `NOTICE`, `pyproject.toml`, `tests/test_release.py`, `.github/workflows/ci.yml`
- **Approach:**
  1. Ausschluss von `fundterm/llm/dev_claude` aus Wheel und sdist (KTD12).
  2. CI baut das Wheel und prüft: `index.html` vorhanden, `dev_claude` fehlt.
  3. NOTICE listet übernommenen OpenBB-Code. Geänderte Dateien tragen einen Hinweis.
  4. README: Installation, Einrichtung, Datenquellen, Hinweis zu Yahoo (R22), Testset-Ergebnisse, Hinweis, dass Claude-Abos nicht unterstützt werden.
  5. Hinweis zu Yahoo-Daten im Footer der UI.
- **Test scenarios:**
  - Gebautes Wheel enthält keine Datei unter `fundterm/llm/dev_claude`.
  - Gebautes Wheel enthält `fundterm/web/dist/index.html`.
  - Wheel-Metadaten enthalten jede Laufzeit-Abhängigkeit aus `uv.lock` mit exakter Version.
  - Jede Datei mit übernommenem OpenBB-Code trägt Copyright-Hinweis und Änderungsvermerk.
- **Verification:** CI ist grün. Installation aus dem Wheel in einer frischen Umgebung funktioniert ohne `FUNDTERM_DEV`.

---

## Verification Contract

| Prüfung | Befehl | Wann |
|---|---|---|
| Python-Tests | `uv run pytest` | jeder Unit |
| Lint und Format | `uv run ruff check` und `uv run ruff format --check` | jeder Unit |
| Typprüfung | `uv run mypy src` | jeder Unit |
| Frontend-Tests | `npm --prefix frontend test` | Units mit Frontend |
| Frontend-Build | `npm --prefix frontend run build` | Units mit Frontend |
| Wheel-Rauchtest | Wheel bauen, in frischer Umgebung mit `uvx` starten | U1, U19 |
| Live-Rauchtest SEC/Yahoo | `uv run pytest -m live` (nicht in CI) | U4, U5, U9, U10 |
| Testset | `uv run python eval/run.py --model <name>` | U14, U16, U18, jede Prompt-Änderung |

Tests gegen echte Dienste tragen die Markierung `live` und laufen nicht in CI. CI nutzt nur gespeicherte Fixtures.

---

## Definition of Done

- Alle Prüfungen aus dem Verification Contract laufen für die Units des PRs durch.
- Jede R-ID ist durch mindestens eine Unit abgedeckt und durch einen Test oder eine Nutzerprüfung belegt.
- Das Testset erreicht die Schwelle aus Success Criteria mit dem Claude-Adapter. Die Genauigkeit des empfohlenen lokalen Modells und des ChatGPT-Adapters ist dokumentiert. Keiner der beiden erzeugt falsch bestätigte Werte.
- Der Nutzer hat jeden PR geprüft.
- Das gebaute Wheel enthält keinen Claude-Adapter.
- Code aus verworfenen Ansätzen ist entfernt und nicht im Diff.

Pro Meilenstein:

| PR | Fertig, wenn |
|---|---|
| PR1 | API liefert für NFLX, ASML und NBIS korrekte Financials aus SEC-Daten, Wheel startet ohne Node |
| PR2 | Firmenseite mit Suche, Watchlist, Übersicht und Financials-Graphen läuft im Browser |
| PR3 | Tabs Analysten, News, Filings und Kursgraph funktionieren, Ausfälle betreffen nur das jeweilige Panel |
| PR4 | KPI-Tab zeigt für NFLX, UBER und NVDA 8 Quartale mit Belegen, Testset-Bericht liegt vor |
| PR5 | ChatGPT-Anmeldung und lokales Modell funktionieren, Release-Prüfung grün, README vollständig |
