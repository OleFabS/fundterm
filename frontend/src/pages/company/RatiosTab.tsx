import { formatDate, numberFormatter } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { api, type ChartSeries, type ForwardHorizon, type RatioCadence, type RatioCellData, type RatioDefinition, type RatioPoint } from "../../api/client";
import { ratioProvenance } from "../../components/financials/ratioProvenance";
import { FinancialTable, type TableProps } from "../../components/financials/FinancialTable";
import type { TablePeriod } from "../../components/financials/workspaceData";

const MetricChart = lazy(() => import("../../components/charts/MetricChart"));
const overviewKeys = ["pe", "forward_pe", "ev_ebitda", "fcf_yield", "peg"] as const;
const ratioNumber = numberFormatter({ maximumFractionDigits: 2 });

function basisLabel(cell: RatioPoint, key: string): string {
  if (!cell.basis_end) return "";
  const end = formatDate(cell.basis_end);
  if (cell.basis_start) return copy.blendedBasis(formatDate(cell.basis_start), end);
  return key === "price_book" ? `${copy.balanceSheetAt} ${end}` : `${copy.ltmThrough} ${end}`;
}

function RatioCell({ cell, ratio }: { cell?: RatioCellData; ratio: RatioDefinition }) {
  const value = cell?.value;
  const available = value != null;
  const display = available ? ratioNumber.format(value) : copy.nA;
  const basis = available && cell ? basisLabel(cell, ratio.key) : "";
  const detail = [
    ratio.formula,
    cell?.reason ?? (!available ? copy.noValueAvailable : ""),
    available && cell?.derived ? copy.derived : "",
    ...(cell?.inputs ?? []).flatMap(ratioProvenance),
  ].filter(Boolean).join("\n");
  return <details className="provenance">
    <summary className={available ? undefined : "missing"} title={detail}
      aria-label={[display, basis, detail].filter(Boolean).join(" · ")}>
      {display}{available && cell?.derived && <sup aria-hidden="true"> †</sup>}
      {basis && <small className="ratio-basis">{basis}</small>}
    </summary>
    <div className="source-detail">{detail}</div>
  </details>;
}

export function useRatioOverview(ticker: string) {
  return useQuery({
    queryKey: ["ratio-overview", ticker],
    queryFn: ({ signal }) => api.ratioOverview(ticker, signal),
    staleTime: 60_000,
    refetchInterval: revalidateInterval,
    retry: false,
  });
}

export function RatioOverview({ ticker }: { ticker: string }) {
  const result = useRatioOverview(ticker);
  return <section aria-labelledby="valuation-summary">
    <h2 id="valuation-summary">{copy.valuation}</h2>
    {result.isPending ? <p role="status">{copy.loadingValuation}</p> :
      result.isError ? <p role="alert">{result.error.message}</p> :
      <dl className="summary-grid">{overviewKeys.map(key => {
        const ratio = result.data.rows.find(row => row.key === key);
        if (!ratio) return null;
        const cell = result.data.current[key];
        return <div key={key} className="summary-card">
          <dt>{ratio.name}</dt>
          <dd><RatioCell ratio={ratio} cell={cell} /></dd>
          {cell && <dd className="summary-period">{formatDate(cell.end)} · {ratio.unit}</dd>}
        </div>;
      })}</dl>}
  </section>;
}

function RatioChart({ row, points, discrete = false }: {
  row: RatioDefinition; points: RatioPoint[]; discrete?: boolean;
}) {
  if (!points.some(point => point.value != null)) {
    return <p className="notice">{copy.noValuesAvailableForThisChart}</p>;
  }
  return <Suspense fallback={<p role="status">{copy.loadingChart}</p>}>
    <MetricChart label={row.name} unit={row.unit} discrete={discrete}
      points={points.map(point => ({ date: point.end, value: point.value }))} />
  </Suspense>;
}

export function DailyRatioChart({ ticker, row }: { ticker: string; row: RatioDefinition }) {
  const result = useQuery({
    queryKey: ["daily-ratio", ticker, row.key],
    queryFn: ({ signal }) => api.dailyRatio(ticker, row.key, signal),
    staleTime: 60_000,
    retry: false,
  });
  if (result.isPending) return <LoadingStatus label={copy.loadingDailyValues} />;
  if (result.isError) return <p role="alert">{result.error.message}</p>;
  const last = [...result.data.points].reverse().find(point => point.value != null);
  return <>
    {last?.value != null && <p className="summary-period">
      {ratioNumber.format(last.value)} {row.unit} · {basisLabel(last, row.key)}
    </p>}
    <RatioChart row={row} points={result.data.points} />
  </>;
}

const ratioGroups = [
  "Trailing Valuation", "Forward Valuation", "Realized Forward Valuation", "Dividends",
  "Margins", "Capital Efficiency", "Financial Health", "Per Share", "Growth", "Common Size",
];
const forwardGroup = ratioGroups[1];
const dividendGroup = ratioGroups[3];

export function consensusPeriods(rows: ChartSeries[], cadence: RatioCadence): TablePeriod[] {
  const forecasts = rows.filter(row => row.observation);
  if (!forecasts.length) return [];
  const horizons: [ForwardHorizon, string][] = [
    ["current_fy", copy.currentFiscalYear], ["next_fy", copy.nextFiscalYear], ["ntm", "NTM"],
  ];
  return horizons.map(([horizon, title]) => {
    const fiscalEnd = forecasts.find(row => row.consensus?.[horizon]?.fiscal_end)
      ?.consensus?.[horizon]?.fiscal_end;
    return {
      id: horizon, horizon, cadence, end: fiscalEnd ?? "",
      label: fiscalEnd ? `${title} · ${fiscalEnd.slice(0, 4)}` : title,
    };
  });
}

export function RatioGroups({ rows, tableProps, forwardColumns }: {
  rows: ChartSeries[]; tableProps: TableProps; forwardColumns: TablePeriod[];
}) {
  const grouped = new Map<string, ChartSeries[]>();
  for (const row of rows) {
    const group = row.section ?? copy.ratios;
    const entries = grouped.get(group) ?? [];
    entries.push(row);
    grouped.set(group, entries);
  }
  const dividendYield = rows.find(row => row.id === "ratio:dividend_yield");
  if (dividendYield) grouped.set(dividendGroup, [dividendYield, ...(grouped.get(dividendGroup) ?? [])]);

  return <div className="ratio-groups">
    {[...new Set([...ratioGroups, ...grouped.keys()])].map((group, index) => {
      const entries = grouped.get(group);
      if (!entries?.length) return null;
      return <details className="ratio-group" key={group} open={index < 2 || !ratioGroups.includes(group)}>
        <summary>{group}</summary>
        <FinancialTable {...tableProps} title={copy.metric} rows={entries.map(series => ({ series }))}
          columns={group === forwardGroup ? forwardColumns : tableProps.columns} />
      </details>;
    })}
  </div>;
}
