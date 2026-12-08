import { ChartLink } from "../charts/ChartLink";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, type KpiEntry, type KpiJob, type KpiValue } from "../../api/client";
import { SourceViewer } from "../../components/kpi/SourceViewer";
import { formatKpi, kpiGrid, STATUS_LABEL, statusSymbol } from "./kpiData";

const MetricChart = lazy(() => import("../../components/charts/MetricChart"));
const MAX_KPI_ENTRIES = 150;
const DEFAULT_ENTRIES: KpiEntry[] = [{ name: "Revenue", unit: "USD" }];

export function KpiTab({ ticker, renderTable }: {
  ticker: string;
  renderTable?: (openSource: (name: string, period: string, document?: string) => void) => ReactNode;
}) {
  const cache = useQueryClient();
  const view = useQuery({
    queryKey: ["kpis", ticker],
    queryFn: ({ signal }) => api.kpis(ticker, signal),
  });
  const [draft, setDraft] = useState<KpiEntry[] | null>(null);
  const [source, setSource] = useState<KpiValue | null>(null);
  const [selected, setSelected] = useState("");

  // Poll while a job runs; the tab otherwise reads only what is stored.
  const job = view.data?.job;
  useEffect(() => {
    if (!job || job.state !== "laeuft") return;
    const timer = setInterval(() => {
      void cache.invalidateQueries({ queryKey: ["kpis", ticker] });
      void cache.invalidateQueries({ queryKey: ["chart-series", ticker] });
    }, 2000);
    return () => clearInterval(timer);
  }, [cache, job, ticker]);

  const propose = useMutation({
    mutationFn: () => api.proposeKpis(ticker),
    onSuccess: data => setDraft(data.entries),
  });
  const save = useMutation({
    mutationFn: (entries: KpiEntry[]) => api.saveKpiList(ticker, entries),
    onSuccess: async () => {
      propose.reset();
      setDraft(null);
      if (!view.data?.entries.length) extract.mutate({ quarters: 8 });
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["kpis", ticker] }),
        cache.invalidateQueries({ queryKey: ["chart-series", ticker] }),
      ]);
    },
  });
  const extract = useMutation({
    mutationFn: (body: { entries?: KpiEntry[]; quarters?: number; only?: string[] }) =>
      api.extractKpis(ticker, body),
    onSuccess: () => cache.invalidateQueries({ queryKey: ["kpis", ticker] }),
  });

  if (view.isPending) return <p role="status">KPIs werden geladen …</p>;
  if (view.isError) return <p role="alert">{view.error.message}</p>;
  const data = view.data;
  const confirmed = data.entries.length > 0;
  const entries = draft ?? data.entries;
  const grid = kpiGrid(entries, data.values);
  const active = grid.rows.find(row => row.entry.name === selected) ?? grid.rows[0];
  const points = active
    ? grid.periods.map(period => ({ date: period, value: cellValue(active.cells.get(period)) }))
    : [];

  const workspaceTable = renderTable?.((name, period, document) => {
    const value = data.values.find(item => item.name === name && item.period === period && item.document === document);
    if (value?.quote) setSource(value);
  });
  const sourcePanel = source && <SourcePanel ticker={ticker} value={source} onClose={() => setSource(null)} />;

  if (!data.llm_configured) {
    return <>{workspaceTable}{sourcePanel}<section className="kpi-setup">
      <h2>{data.llm_unavailable_reason
        ? "Sprachmodell eingerichtet, aber nicht verfügbar"
        : "Kein Sprachmodell eingerichtet"}</h2>
      <p className="description">{data.llm_unavailable_reason ??
        "Richte für die KPI-Extraktion ein Modell über einen OpenAI-kompatiblen Endpunkt ein."}</p>
      <Link className="control" to="/settings">Sprachmodell-Einstellungen</Link>
    </section></>;
  }

  return <section className="kpis" aria-label="KPIs">
    {!confirmed && !draft && <div className="kpi-confirm">
      <h2>Kennzahlen für {ticker} festlegen</h2>
      <p className="description">
        fundterm schlägt Kennzahlen aus dem Ergebnisbericht oder der Branchenvorlage vor. Prüfe sie, bevor die
        Extraktion startet: ausgehend von dieser Liste werden alle Quartale ausgelesen.
      </p>
      <button type="button" className="control" disabled={propose.isPending}
        onClick={() => propose.mutate()}>
        {propose.isPending ? "Vorschlag wird erstellt …" : "Liste vorschlagen"}
      </button>
      <button type="button" className="control" onClick={() => setDraft(DEFAULT_ENTRIES)}>
        Leer beginnen
      </button>
      {propose.isError && <p role="alert">{propose.error.message}</p>}
    </div>}

    {draft && <div className="kpi-editor">
      <h2>KPI-Liste bearbeiten</h2>
      {propose.data && <p role="status">
        {propose.data.source === "template" ? "Vorlage" : "Vom Modell angepasst"}
        {" · "}{propose.data.reason}
      </p>}
      <ul>
        {entries.map((entry, index) => <li key={`${entry.name}-${index}`}>
          <input aria-label={`Kennzahl ${index + 1}`} value={entry.name}
            onChange={event => setDraft(entries.map((item, position) =>
              position === index ? { ...item, name: event.target.value } : item))} />
          <input aria-label={`Einheit ${index + 1}`} value={entry.unit}
            onChange={event => setDraft(entries.map((item, position) =>
              position === index ? { ...item, unit: event.target.value } : item))} />
          <button type="button" className="control" aria-label={`${entry.name} entfernen`}
            onClick={() => setDraft(entries.filter((_, position) => position !== index))}>
            Entfernen
          </button>
        </li>)}
      </ul>
      <button type="button" className="control"
        disabled={entries.length >= MAX_KPI_ENTRIES}
        onClick={() => setDraft([...entries, { name: "", unit: "" }])}>Kennzahl hinzufügen</button>
      <button type="button" className="control" disabled={save.isPending || entries.length === 0 || entries.length > MAX_KPI_ENTRIES ||
          !entries.every(entry => entry.name.trim())}
        onClick={() => save.mutate(entries.filter(entry => entry.name.trim()))}>
        Liste bestätigen
      </button>
      <button type="button" className="control" onClick={() => { propose.reset(); setDraft(null); }}>Abbrechen</button>
      {entries.length >= MAX_KPI_ENTRIES && <p>Maximal {MAX_KPI_ENTRIES} Kennzahlen pro Liste.</p>}
      {save.isError && <p role="alert">{save.error.message}</p>}
    </div>}

    {confirmed && <JobStatus job={job ?? null} onRetry={() => extract.mutate({ quarters: 8 })} />}

    {workspaceTable}
    {confirmed && !renderTable && <div className="kpi-table table-scroll" tabIndex={0}>
      <table>
        <thead><tr><th scope="col">Kennzahl</th>
          {grid.periods.map(period => <th key={period} scope="col">{period}</th>)}
        </tr></thead>
        <tbody>{grid.rows.map(({ entry, cells }) => <tr key={entry.name}>
          <th scope="row">
            <button type="button" className="metric-button" aria-pressed={entry.name === active?.entry.name}
              onClick={() => setSelected(entry.name)}>
              {entry.name} <small>{entry.unit}</small>
            </button>
            <ChartLink ticker={ticker} cadence="quarter" id={JSON.stringify(["kpi", entry.name, entry.unit])} />
          </th>
          {grid.periods.map(period => {
            const value = cells.get(period);
            return <td key={period}>
              {value
                ? <button type="button" className={`kpi-value ${value.status}`}
                    title={STATUS_LABEL[value.status] ?? value.status}
                    onClick={() => value.quote && setSource(value)}>
                    {formatKpi(value)}
                    <sup aria-hidden="true">{statusSymbol(value)}</sup>
                    <span className="sr-only">{STATUS_LABEL[value.status] ?? value.status}</span>
                  </button>
                : <span className="missing" aria-label="Noch nicht extrahiert">·</span>}
            </td>;
          })}
        </tr>)}</tbody>
      </table>
    </div>}

    {confirmed && !renderTable && active && points.some(point => point.value !== null) &&
      <section className="chart-panel" aria-labelledby="kpi-chart-title">
        <h2 id="kpi-chart-title">{active.entry.name} <small>{active.entry.unit}</small></h2>
        <Suspense fallback={<p role="status">Graph wird geladen …</p>}>
          <MetricChart label={active.entry.name} unit={active.entry.unit} points={points} />
        </Suspense>
      </section>}

    {confirmed && <div className="kpi-actions">
      <button type="button" className="control" disabled={extract.isPending}
        onClick={() => extract.mutate({ quarters: 8 })}>8 Quartale extrahieren</button>
      <button type="button" className="control" disabled={extract.isPending}
        onClick={() => extract.mutate({ quarters: 16 })}>Ältere Quartale laden</button>
      <button type="button" className="control" onClick={() => setDraft(data.entries)}>Liste bearbeiten</button>
      {extract.isError && <p role="alert">{extract.error.message}</p>}
    </div>}

    {sourcePanel}
  </section>;
}

/**
 * A chart is only as honest as its missing values: an unconfirmed or unreported
 * cell breaks the line instead of drawing through it.
 */
function cellValue(value: KpiValue | undefined): number | null {
  return value && value.status === "bestaetigt" ? value.value : null;
}

function JobStatus({ job, onRetry }: { job: KpiJob | null; onRetry: () => void }) {
  if (!job) return null;
  if (job.state === "laeuft") {
    return <p className="notice" role="status">
      {job.total > 0
        ? `Extraktion läuft · ${job.done} von ${job.total} Modellaufrufen`
        : "Filings und Abschnitte werden ermittelt …"}
      {job.filing && ` · ${job.filing.form} ${job.filing.accession}`}
      {job.period && ` · ${job.period}`}
    </p>;
  }
  if (job.state === "fehlgeschlagen") {
    return <p role="alert">
      Extraktion fehlgeschlagen: {job.errors.at(-1)}
      <button type="button" className="control" onClick={onRetry}>Erneut versuchen</button>
    </p>;
  }
  return <>
    <p className="notice" role="status">Extraktion abgeschlossen.</p>
    {job.errors.length > 0 && <details className="job-errors">
      <summary>{job.errors.length} Hinweise</summary>
      <ul>{job.errors.map((error, index) => <li key={index}>{error}</li>)}</ul>
    </details>}
  </>;
}

function SourcePanel({ ticker, value, onClose }: {
  ticker: string; value: KpiValue; onClose: () => void;
}) {
  const source = useQuery({
    queryKey: ["kpiSource", ticker, value.document],
    queryFn: ({ signal }) => api.kpiSource(ticker, value.document ?? "", signal),
    enabled: Boolean(value.document),
  });
  if (source.isPending) return <p role="status">Fundstelle wird geladen …</p>;
  if (source.isError) return <p role="alert">{source.error.message}</p>;
  return <SourceViewer text={source.data.text} value={value} onClose={onClose} />;
}
