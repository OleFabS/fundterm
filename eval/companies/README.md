# Sollwerte für die KPI-Auswertung

Eine Datei pro Ticker. `periods` enthält pro Quartal `period` (Spaltenbezeichnung
für die Extraktion), `period_end` (ISO-Datum für den XBRL-Abgleich), `accession`,
`document` (Dateiname), `source` (SEC-URL), `targets` und `must_not_confirm`.
Die Dateien behalten bis zur Sichtprüfung den Status `ungeprueft`. Nach Prüfung
aller Werte einer Firma `status: geprüft` setzen. Der Status kann auch je
Quartal gesetzt werden.

Ein Zielwert enthält `name`, `value`, `unit` und `evidence` (Originalsatz oder
normalisierte Tabellenzeile). `status: nicht_berichtet` mit `reason` ersetzt
`value` und `unit` für nicht ausgewiesene KPIs. Sie fehlen in der Basis der
Genauigkeit. Bestätigt die Belegprüfung trotzdem einen Wert, zählt das als
falsche Bestätigung. `must_not_confirm` enthält Werte aus Vergleichsspalten
oder Prognosen, jeweils mit `name`, `value`, `why` und bei abweichender
Fundstelle eigener `evidence`.

```sh
PYTHONPATH=src uv run python eval/review_set.py --xbrl
FUNDTERM_DEV=1 PYTHONPATH=src uv run python eval/run.py --provider claude --document-cache eval/cache --companies NFLX --json eval/results/nflx-low.json
```

`--companies` und `--periods` teilen einen Lauf auf. Der Cache liegt unter
`<Cache>/<Ticker>/<Accession>/<Dokument>`. Abrufe und XBRL-Abgleich verwenden
den SEC-Client und die Identität aus dem Fundterm-Setup oder
`FUNDTERM_SEC_NAME` und `FUNDTERM_SEC_EMAIL`. Der Runner schreibt auch bei
einer falschen Bestätigung den Teilbericht und endet mit Exit-Code 1.
