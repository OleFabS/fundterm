import { formatDate } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { useQueries, useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useId, useState } from "react";
import { api, type ChartSeries, type SegmentBlock } from "../../api/client";
import { FinancialTable, downloadTable, type ExpansionState, type TableProps, type TableRow } from "../../components/financials/FinancialTable";
import { FilingEvidencePanel, type EvidenceTarget } from "../../components/kpi/SourceViewer";
import { FinancialToolbar } from "../../components/financials/FinancialToolbar";
import {
  currencyOf, defaultFilters, periodColumns, periodPoints, periodRange, sections, tableRows, type FinancialSection, type Filters,
} from "../../components/financials/workspaceData";
import { RatioGroups, consensusPeriods } from "./RatiosTab";
import { SegmentTables } from "./SegmentTable";
import { KpiTab } from "./KpiTab";
import { addFinancialSelection, financialChart, type FinancialSelection } from "../../components/financials/financialChart";
import { moveRow } from "../../components/charts/seriesDisplay";

const ChartWorkspace = lazy(() => import("../../components/charts/ChartWorkspace").then(module => ({ default: module.ChartWorkspace })));

const emptyRows: ChartSeries[] = [];
const tabs = Object.keys(sections) as FinancialSection[];

export function FinancialsTab({ ticker, companyName, cik = "", initial = "income" }: {
  ticker: string; companyName?: string; cik?: string; initial?: FinancialSection;
}) {
  const [section, setSection] = useState(initial);
  const tabId = useId();
  const [filters, setFilters] = useState(defaultFilters);
  const [selection, setSelection] = useState<FinancialSelection[]>([]);
  const [expansionBySection, setExpansionBySection] = useState<Partial<Record<FinancialSection, ExpansionState>>>({});
  const catalog = useQuery({
    queryKey: ["chart-series", ticker], queryFn: ({ signal }) => api.chartSeries(ticker, signal),
    staleTime: 300_000,
    refetchInterval: revalidateInterval,
  });
  const allRows = catalog.data?.series ?? emptyRows;
  const notes = catalog.data?.financial_notes;
  const currencyRows = allRows.filter(row => !filters.currency || !currencyOf(row.unit) || currencyOf(row.unit) === filters.currency);
  const periods = periodColumns(allRows, filters.cadence, filters.estimates);
  const { from, to } = periodRange(periods, filters);
  const visible = periods.filter(period => period.end >= from && period.end <= to);
  const selected = selection.map(item => item.id);
  const colors = new Map(selection.map(item => [item.id, item.color]));
  const selectedRows = selection.flatMap(item => {
    const series = currencyRows.find(row => row.id === item.id);
    return series ? [{ series }] : [];
  });
  const dailySelections = selection.filter(item => item.frequency === "daily");
  const dailyResults = useQueries({
    queries: dailySelections.map(item => ({
      queryKey: ["chart-daily", ticker, item.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.chartDaily(ticker, item.id.slice("ratio:".length), signal),
      staleTime: 300_000,
      retry: false,
    })),
  });
  const dailyPoints = Object.fromEntries(dailySelections.map((item, index) =>
    [item.id, dailyResults[index].data?.points ?? []],
  ));
  const chart = financialChart(selection, currencyRows, visible, filters, dailyPoints, from);
  const ltm = visible.filter(period => period.id === "LTM");
  const historical = visible.filter(period => period.id !== "LTM" && !period.estimate);
  const estimates = visible.filter(period => period.estimate);
  const columns = filters.reverse
    ? [...historical, ...ltm, ...estimates]
    : [...[...estimates].reverse(), ...ltm, ...[...historical].reverse()];
  const sectionRows = tableRows(currencyRows, section);
  const statement = section !== "ratios" && section !== "kpis";
  const rows = statement ? sectionRows.filter(row =>
    periodPoints(row, columns, filters).some(cell => cell.point?.value != null || cell.point?.reason),
  ) : sectionRows;
  const sectionColumns = columns.filter(column =>
    !column.estimate || rows.some(row => periodPoints(row, [column], filters)[0]?.point?.value != null),
  );
  const byId = new Map(sectionRows.map(row => [row.id, row]));
  const visibleIds = new Set(rows.map(row => row.id));

  function statementParent(row: ChartSeries) {
    const seen = new Set([row.id]);
    for (let parent = row.parent; parent && !seen.has(parent); parent = byId.get(parent)?.parent) {
      if (visibleIds.has(parent)) return parent;
      seen.add(parent);
    }
  }

  function update(patch: Partial<Filters>) {
    setFilters(current => ({ ...current, ...patch }));
  }

  function toggle(id: string) {
    const row = allRows.find(item => item.id === id);
    const currency = currencyOf(row?.unit ?? "");
    if (currency && filters.currency && currency !== filters.currency) update({ currency: "" });
    if (row && !selected.includes(id) && !selection.length && !row.points[filters.cadence].length) {
      const cadence = (["quarter", "annual", "ltm"] as const).find(period => row.points[period].length);
      if (cadence && !(filters.cadence === "annual" && cadence === "ltm")) update({ cadence, start: "", end: "" });
    }
    setSelection(current => current.some(item => item.id === id)
      ? current.filter(item => item.id !== id) : addFinancialSelection(current, id, row));
  }

  const [evidence, setEvidence] = useState<EvidenceTarget | null>(null);
  const tableProps: TableProps = { columns: sectionColumns, filters, selected, colors, toggle, cik, openEvidence: setEvidence };
  const forwardColumns = consensusPeriods(rows, filters.cadence);
  const selectedConsensus = consensusPeriods(selectedRows.map(row => row.series), filters.cadence);
  const selectedVisibleColumns = columns.filter(column =>
    !column.estimate || selectedRows.some(row => periodPoints(row.series, [column], filters)[0]?.point?.value != null),
  );
  const selectedColumns = selectedRows.every(row => row.series.observation)
    ? selectedConsensus : [...selectedVisibleColumns, ...selectedConsensus];
  const statementRows: TableRow[] = statement
    ? rows.map(series => ({ series, parent: statementParent(series) }))
    : [];
  const statementParents = new Map(statementRows.map(row => [row.series.id, row.parent]));
  const statementExpandable = new Set(
    statementRows.flatMap(row => row.parent && statementParents.has(row.parent) ? [row.parent] : []),
  );
  const sectionExpansion: ExpansionState = expansionBySection[section] ?? { all: true, exceptions: new Set<string>() };
  const allStatementExpanded = [...statementExpandable].every(
    id => sectionExpansion.all !== sectionExpansion.exceptions.has(id),
  );
  const dailyError = dailyResults.find(result => result.isError)?.error;
  return <section className="financial-workspace" aria-label={copy.financials}>
    {selection.length > 0 && <Suspense fallback={<p role="status">{copy.loadingChart}</p>}>
      <ChartWorkspace data={chart} title={companyName ? `${companyName} (${ticker})` : ticker} tickers={[ticker]}
        loadingDaily={dailyResults.some(result => result.isPending)} dailyError={dailyError?.message}
        change={(line, patch) => setSelection(current => current.map(item => item.id === line.id ? { ...item, ...patch } : item))}
        remove={line => toggle(line.id)} clear={() => setSelection([])} />
    </Suspense>}
    {selectedRows.length > 0 && <div className="chart-selected-table">
      <FinancialTable {...tableProps} title={copy.selectedMetrics} rows={selectedRows} columns={selectedColumns}
        reorder={(from, to) => setSelection(current => moveRow(current, from, to))} />
    </div>}
    <FinancialToolbar filters={filters} update={update} periods={periods} rows={allRows} selected={selected}
      toggle={toggle} reset={() => { setSelection([]); setFilters(defaultFilters); }}
      download={() => downloadTable(ticker, rows, [...sectionColumns, ...forwardColumns], filters)} />
    <div className="financial-tabs-row">
      <div className="financial-tabs segmented" role="tablist" aria-label={copy.financialsSections}>
        {tabs.map((item, index) =>
          <button type="button" className="control" role="tab" aria-selected={section === item} key={item}
            id={`${tabId}-${item}`} aria-controls={`${tabId}-panel`} tabIndex={section === item ? 0 : -1}
            onClick={() => setSection(item)}
            onKeyDown={event => {
              const targets: Record<string, number> = {
                ArrowLeft: (index + tabs.length - 1) % tabs.length, ArrowRight: (index + 1) % tabs.length,
                Home: 0, End: tabs.length - 1,
              };
              const next = tabs[targets[event.key]];
              if (!next) return;
              event.preventDefault();
              setSection(next);
              document.getElementById(`${tabId}-${next}`)?.focus();
            }}>{sections[item]}</button>,
        )}
      </div>
      {statement && statementExpandable.size > 0 && (
        <button
          type="button"
          className="control"
          onClick={() => setExpansionBySection(current => ({
            ...current,
            [section]: { all: !allStatementExpanded, exceptions: new Set<string>() },
          }))}
        >
          {allStatementExpanded ? copy.collapseAll : copy.expandAll}
        </button>
      )}
    </div>
    {catalog.isPending && <LoadingStatus label={copy.loadingSeries} />}
    {catalog.isError && <p role="alert">{catalog.error.message}{" "}
      <button type="button" className="control" onClick={() => void catalog.refetch()}>{copy.tryAgain}</button>
    </p>}
    {catalog.data?.warnings?.map(warning => <p role="status" className="notice" key={warning}>{warning}</p>)}
    {notes?.stale && !catalog.data?.refreshing && <p className="notice" role="status">{copy.usingCachedSecData}
      {notes.fetched_at && ` ${copy.lastUpdated} ${formatDate(notes.fetched_at * 1000)}`}
    </p>}
    {filters.cadence === "quarter" && notes?.quarterly_note && <p className="notice">{notes.quarterly_note}</p>}
    {filters.cadence === "quarter" && notes?.quarterly_stale && <p className="notice">{copy.usingCachedQuarterlyDataFromYahoo}</p>}
    <div role="tabpanel" id={`${tabId}-panel`} aria-labelledby={`${tabId}-${section}`}>
      {section === "ratios" ? <RatioGroups rows={rows} tableProps={tableProps} forwardColumns={forwardColumns} /> : section === "kpis" ? <>
        <SegmentTables ticker={ticker} cik={cik} renderBlocks={blocks =>
          blocks.map(block => {
            const key = block.group_key ?? JSON.stringify([block.tag, block.axis, block.fixed_axis ?? "", block.fixed_member ?? "", block.title]);
            const groupRows = rows.filter(row => row.kind === "segment" && (row.group_key ?? row.group) === (row.group_key ? key : block.title));
            return <SegmentBlockTable key={key} block={block} rows={groupRows} tableProps={tableProps} />;
          })} />
        <KpiTab ticker={ticker} renderTable={openSource => {
          const kpis = rows.filter(row => row.kind === "kpi");
          return kpis.length ? <FinancialTable {...tableProps} openSource={openSource} title={copy.kpis}
            rows={kpis.map(series => ({ series }))} /> : null;
        }} />
      </> : rows.length ? <FinancialTable
        key={section}
        {...tableProps}
        statement
        hideActions
        expansion={sectionExpansion}
        onExpansionChange={next => setExpansionBySection(current => ({ ...current, [section]: next }))}
        title={sections[section]}
        rows={statementRows}
      /> : catalog.isSuccess && <p className="notice">
        {notes?.hint ?? copy.noValuesAvailableForThisPeriod}
      </p>}
      {evidence && <FilingEvidencePanel ticker={ticker} target={evidence} onClose={() => setEvidence(null)} />}
    </div>
  </section>;
}

function SegmentBlockTable({ block, rows, tableProps }: {
  block: SegmentBlock; rows: ChartSeries[]; tableProps: TableProps;
}) {
  const labels = new Map(block.rows.map(row => [row.member, row.label]));
  const table: TableRow[] = rows.map(series => {
    const row = block.rows.find(item => item.label === series.name);
    const label = row?.parent ? labels.get(row.parent) : undefined;
    const parent = rows.find(item => item.name === label && item.unit === series.unit)?.id;
    return { series, parent };
  });
  if (!table.length && !block.warning) return null;
  return <section className="segment-block" aria-label={block.title}>
    {block.warning && <p className="notice">{block.title} · {block.warning}</p>}
    {table.length > 0 && <FinancialTable {...tableProps} title={block.title} rows={table} />}
  </section>;
}
