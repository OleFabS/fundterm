import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { api, type ChartSeries, type Financials, type SegmentBlock } from "../../api/client";
import { FinancialTable, downloadTable, type TableProps, type TableRow } from "../../components/financials/FinancialTable";
import { FinancialToolbar } from "../../components/financials/FinancialToolbar";
import {
  currencyOf, defaultFilters, periodColumns, sections, tableRows, type FinancialSection, type Filters,
} from "../../components/financials/workspaceData";
import { DailyRatioChart, RatiosTab } from "./RatiosTab";
import { SegmentTables } from "./SegmentTable";
import { KpiTab } from "./KpiTab";
import { addFinancialSelection, financialChart, type FinancialSelection } from "../../components/financials/financialChart";
import { moveRow } from "../../components/charts/seriesDisplay";

const ChartWorkspace = lazy(() => import("../../components/charts/ChartWorkspace").then(module => ({ default: module.ChartWorkspace })));

const emptyRows: ChartSeries[] = [];

export function FinancialsTab({ data, ticker, companyName, cik = "", initial = "income" }: {
  data?: Financials; ticker: string; companyName?: string; cik?: string; initial?: FinancialSection;
}) {
  const [section, setSection] = useState(initial);
  const [filters, setFilters] = useState(defaultFilters);
  const [selection, setSelection] = useState<FinancialSelection[]>([]);
  const catalog = useQuery({
    queryKey: ["chart-series", ticker], queryFn: ({ signal }) => api.chartSeries(ticker, signal),
    staleTime: 300_000,
  });
  const allRows = catalog.data?.series ?? emptyRows;
  const currencyRows = allRows.filter(row => !filters.currency || !currencyOf(row.unit) || currencyOf(row.unit) === filters.currency);
  const periods = periodColumns(allRows, filters.cadence);
  const visible = periods.filter(period => (!filters.start || period.end >= filters.start) && (!filters.end || period.end <= filters.end));
  const selected = selection.map(item => item.id);
  const colors = new Map(selection.map(item => [item.id, item.color]));
  const selectedRows = selection.flatMap(item => {
    const series = currencyRows.find(row => row.id === item.id);
    return series ? [{ series }] : [];
  });
  const chart = financialChart(selection, currencyRows, visible, filters);
  const ltm = visible.filter(period => period.id === "LTM");
  const regular = visible.filter(period => period.id !== "LTM");
  const columns = filters.reverse ? [...regular, ...ltm] : [...ltm, ...regular.reverse()];
  const rows = tableRows(currencyRows, section);

  function update(patch: Partial<Filters>) {
    setFilters(current => ({ ...current, ...patch }));
  }

  function toggle(id: string) {
    const row = allRows.find(item => item.id === id);
    const currency = currencyOf(row?.unit ?? "");
    if (currency && filters.currency && currency !== filters.currency) update({ currency });
    if (row && !selected.includes(id) && !selection.length && !row.points[filters.cadence].length) {
      const cadence = (["quarter", "annual", "ltm"] as const).find(period => row.points[period].length);
      if (cadence && !(filters.cadence === "annual" && cadence === "ltm")) update({ cadence, start: "", end: "" });
    }
    setSelection(current => current.some(item => item.id === id)
      ? current.filter(item => item.id !== id) : addFinancialSelection(current, id));
  }

  const tableProps: TableProps = { columns, filters, selected, colors, toggle, cik };
  return <section className="financial-workspace" aria-label="Financials">
    {selection.length > 0 && <Suspense fallback={<p role="status">Chart wird geladen …</p>}>
      <ChartWorkspace data={chart} title={companyName ? `${companyName} (${ticker})` : ticker} tickers={[ticker]}
        change={(line, patch) => setSelection(current => current.map(item => item.id === line.id ? { ...item, ...patch } : item))}
        remove={line => toggle(line.id)} clear={() => setSelection([])} />
    </Suspense>}
    {selectedRows.length > 0 && <div className="chart-selected-table">
      <FinancialTable {...tableProps} title="Ausgewählte Kennzahlen" rows={selectedRows}
        reorder={(from, to) => setSelection(current => moveRow(current, from, to))} />
    </div>}
    <FinancialToolbar filters={filters} update={update} periods={periods} rows={allRows} selected={selected}
      toggle={toggle} reset={() => { setSelection([]); setFilters(defaultFilters); }}
      download={() => downloadTable(ticker, rows, columns, filters)} />
    <div className="financial-tabs segmented" role="tablist" aria-label="Financials-Bereiche">
      {(Object.keys(sections) as FinancialSection[]).map(item =>
        <button type="button" className="control" role="tab" aria-selected={section === item} key={item}
          onClick={() => setSection(item)}>{sections[item]}</button>,
      )}
    </div>
    {catalog.isPending && <p role="status">Reihen werden geladen …</p>}
    {catalog.isError && <p role="alert">{catalog.error.message}{" "}
      <button type="button" className="control" onClick={() => void catalog.refetch()}>Erneut versuchen</button>
    </p>}
    {catalog.data?.warnings?.map(warning => <p role="status" className="notice" key={warning}>{warning}</p>)}
    {filters.cadence === "quarter" && data?.quarterly_note && <p className="notice">{data.quarterly_note}</p>}
    {filters.cadence === "quarter" && data?.quarterly_stale && <p className="notice">Yahoo-Quartalswerte aus dem Cache.</p>}
    <div role="tabpanel" aria-label={sections[section]}>
      {section === "ratios" ? <RatiosTab ticker={ticker} workspace={{ cadence: filters.cadence, render: ratioData =>
        grouped(rows, series => series.section ?? "Kennzahlen").map(([group, groupRows]) =>
          <FinancialTable key={group} {...tableProps} title={group} rows={groupRows.map(series => ({ series }))}
            rowDetail={series => {
              const definition = ratioData?.rows.find(row => `ratio:${row.key}` === series.id);
              return definition && series.daily ? <DailyDetails ticker={ticker} definition={definition} /> : null;
            }} />,
        ),
      }} /> : section === "kpis" ? <>
        <SegmentTables ticker={ticker} cik={cik} renderBlocks={blocks =>
          grouped(rows.filter(row => row.kind === "segment"), series => series.group ?? "Segmente").map(([title, groupRows]) =>
            <SegmentBlockTable key={title} title={title} rows={groupRows} blocks={blocks} tableProps={tableProps} />,
          )} />
        <KpiTab ticker={ticker} renderTable={openSource => {
          const kpis = rows.filter(row => row.kind === "kpi");
          return kpis.length ? <FinancialTable {...tableProps} openSource={openSource} title="KPIs"
            rows={kpis.map(series => ({ series }))} /> : null;
        }} />
      </> : rows.length ? <FinancialTable key={section} {...tableProps} title={sections[section]}
        rows={rows.map(series => ({ series }))} /> : catalog.isSuccess && <p className="notice">
        {data?.hint ?? "Keine Werte für diesen Zeitraum verfügbar."}
      </p>}
    </div>
  </section>;
}

function grouped(rows: ChartSeries[], key: (series: ChartSeries) => string) {
  const groups = new Map<string, ChartSeries[]>();
  for (const row of rows) {
    const group = key(row);
    const groupRows = groups.get(group) ?? [];
    groupRows.push(row);
    groups.set(group, groupRows);
  }
  return [...groups];
}

function SegmentBlockTable({ title, rows, blocks, tableProps }: {
  title: string; rows: ChartSeries[]; blocks: SegmentBlock[]; tableProps: TableProps;
}) {
  const relevant = blocks.filter(block => block.title === title);
  const segments = relevant.flatMap(block => block.rows);
  const labels = new Map(segments.map(row => [row.member, row.label]));
  const table: TableRow[] = rows.map(series => {
    const row = segments.find(item => item.label === series.name);
    const label = row?.parent ? labels.get(row.parent) : undefined;
    const parent = rows.find(item => item.name === label && item.unit === series.unit)?.id;
    return { series, parent };
  });
  return <section className="segment-block" aria-label={title}>
    {relevant.flatMap((block, index) => block.warning ? <p className="notice" key={index}>{block.warning}</p> : [])}
    <FinancialTable {...tableProps} title={title} rows={table} />
  </section>;
}

function DailyDetails({ ticker, definition }: {
  ticker: string; definition: Parameters<typeof DailyRatioChart>[0]["row"];
}) {
  const [open, setOpen] = useState(false);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Täglich</summary>
    {open && <DailyRatioChart ticker={ticker} row={definition} />}
  </details>;
}
