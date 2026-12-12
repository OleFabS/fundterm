import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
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

  if (view.isPending) return <LoadingStatus label={copy.loadingKpis} />;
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
        ? copy.languageModelUnavailable
        : copy.noLanguageModelConfigured}</h2>
      <p className="description">{data.llm_unavailable_reason ??
        copy.configureAModelWithAnOpenaiCompatibleEndpointToExtractKpis}</p>
      <Link className="control" to="/settings">{copy.languageModelSettings}</Link>
    </section></>;
  }

  return <section className="kpis" aria-label={copy.kpis}>
    {!confirmed && !draft && <div className="kpi-confirm">
      <h2>{copy.configureMetrics(ticker)}</h2>
      <p className="description">
 {copy.fundtermSuggestsMetricsFromTheEarningsReportOrTheIndustryTemplateReviewTheListBeforeExtractionWhichUsesItForAllQuarters}
      </p>
      <button type="button" className="control" disabled={propose.isPending}
        onClick={() => propose.mutate()}>
        {propose.isPending ? copy.suggestingMetrics : copy.suggestMetrics}
      </button>
      <button type="button" className="control" onClick={() => setDraft(DEFAULT_ENTRIES)}>
 {copy.startFromScratch}
      </button>
      {propose.isError && <p role="alert">{propose.error.message}</p>}
    </div>}

    {draft && <div className="kpi-editor">
      <h2>{copy.editKpiList}</h2>
      {propose.data && <p role="status">
        {propose.data.source === "template" ? copy.template : copy.adaptedByTheModel}
        {" · "}{propose.data.reason}
      </p>}
      <ul>
        {entries.map((entry, index) => <li key={`${entry.name}-${index}`}>
          <input aria-label={`${copy.metric} ${index + 1}`} value={entry.name}
            onChange={event => setDraft(entries.map((item, position) =>
              position === index ? { ...item, name: event.target.value } : item))} />
          <input aria-label={`${copy.unit} ${index + 1}`} value={entry.unit}
            onChange={event => setDraft(entries.map((item, position) =>
              position === index ? { ...item, unit: event.target.value } : item))} />
          <button type="button" className="control" aria-label={`${copy.remove} ${entry.name}`}
            onClick={() => setDraft(entries.filter((_, position) => position !== index))}>
 {copy.remove}
          </button>
        </li>)}
      </ul>
      <button type="button" className="control"
        disabled={entries.length >= MAX_KPI_ENTRIES}
        onClick={() => setDraft([...entries, { name: "", unit: "" }])}>{copy.addMetric}</button>
      <button type="button" className="control" disabled={save.isPending || entries.length === 0 || entries.length > MAX_KPI_ENTRIES ||
          !entries.every(entry => entry.name.trim())}
        onClick={() => save.mutate(entries.filter(entry => entry.name.trim()))}>
 {copy.confirmList}
      </button>
      <button type="button" className="control" onClick={() => { propose.reset(); setDraft(null); }}>{copy.cancel}</button>
      {entries.length >= MAX_KPI_ENTRIES && <p>{copy.metricLimit(MAX_KPI_ENTRIES)}</p>}
      {save.isError && <p role="alert">{save.error.message}</p>}
    </div>}

    {confirmed && <JobStatus job={job ?? null} onRetry={() => extract.mutate({ quarters: 8 })} />}

    {workspaceTable}
    {confirmed && !renderTable && <div className="kpi-table table-scroll" tabIndex={0}>
      <table>
        <thead><tr><th scope="col">{copy.metric}</th>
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
                : <span className="missing" aria-label={copy.notYetExtracted}>·</span>}
            </td>;
          })}
        </tr>)}</tbody>
      </table>
    </div>}

    {confirmed && !renderTable && active && points.some(point => point.value !== null) &&
      <section className="chart-panel" aria-labelledby="kpi-chart-title">
        <h2 id="kpi-chart-title">{active.entry.name} <small>{active.entry.unit}</small></h2>
        <Suspense fallback={<p role="status">{copy.loadingChart}</p>}>
          <MetricChart label={active.entry.name} unit={active.entry.unit} points={points} />
        </Suspense>
      </section>}

    {confirmed && <div className="kpi-actions">
      <button type="button" className="control" disabled={extract.isPending}
        onClick={() => extract.mutate({ quarters: 8 })}>{copy.extractEightQuarters}</button>
      <button type="button" className="control" disabled={extract.isPending}
        onClick={() => extract.mutate({ quarters: 16 })}>{copy.loadOlderQuarters}</button>
      <button type="button" className="control" onClick={() => setDraft(data.entries)}>{copy.editList}</button>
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
        ? copy.extractionProgress(job.done, job.total)
        : copy.findingFilingsAndSections}
      {job.filing && ` · ${job.filing.form} ${job.filing.accession}`}
      {job.period && ` · ${job.period}`}
    </p>;
  }
  if (job.state === "fehlgeschlagen") {
    return <p role="alert">
 {copy.extractionFailed} {job.errors.at(-1)}
      <button type="button" className="control" onClick={onRetry}>{copy.tryAgain}</button>
    </p>;
  }
  return <>
    <p className="notice" role="status">{copy.extractionComplete}</p>
    {job.errors.length > 0 && <details className="job-errors">
      <summary>{job.errors.length} {copy.notices}</summary>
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
  const evidence = useQuery({
    queryKey: ["kpiEvidence", ticker, value.document, value.quote ?? ""],
    queryFn: ({ signal }) => api.evidence(ticker, {
      accession: value.document ?? "",
      quote: value.quote ?? undefined,
      value: value.value ?? undefined,
      label: value.name,
    }, signal),
    enabled: Boolean(value.document),
    retry: false,
  });
  if (source.isPending) return <p role="status">{copy.loadingSourceExcerpt}</p>;
  if (source.isError) return <p role="alert">{source.error.message}</p>;
  return <SourceViewer
    text={source.data.text}
    value={value}
    excerptHtml={evidence.data?.excerpt_html}
    url={evidence.data?.url}
    matched={evidence.data?.matched}
    onClose={onClose}
  />;
}
