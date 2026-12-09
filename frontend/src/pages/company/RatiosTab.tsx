import { formatDate, numberFormatter } from "../../format";
import { copy } from "../../text";
import { ChartLink } from "../charts/ChartLink";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { api, type RatioCadence, type RatioCellData, type RatioDefinition, type RatioInput, type RatioPoint, type RatioTable } from "../../api/client";
import { formatValue } from "./financialData";

const MetricChart = lazy(() => import("../../components/charts/MetricChart"));
const cadences = [["annual", copy.annual], ["quarter", copy.quarterly], ["ltm", "LTM"]] as const;
const overviewKeys = ["pe", "forward_pe", "ev_ebitda", "fcf_yield"] as const;
const ratioNumber = numberFormatter({ maximumFractionDigits: 2 });
const percent = numberFormatter({ style: "percent", maximumFractionDigits: 2 });

export function ratioProvenance(input: RatioInput): string[] {
  const value = input.unit.endsWith("/shares") ? ratioNumber.format(input.value) : formatValue(input.value);
  return [
    `${input.name ?? input.metric ?? input.tag ?? input.formula ?? input.source} · ${value} ${input.unit}`,
    [
      input.source,
      input.tag && [input.namespace, input.tag].filter(Boolean).join(":"),
      input.end && (input.start ? `${formatDate(input.start)} ${copy.toLowercase} ${formatDate(input.end)}` : formatDate(input.end)),
      input.filed && `${copy.availableFrom} ${formatDate(input.filed)}`,
      input.availability,
      ...(input.accessions ?? []),
      input.observed && `${copy.observedOn} ${formatDate(input.observed)}`,
      input.weight != null && `${copy.weight} ${percent.format(input.weight)}`,
      input.analysts != null ? `${input.analysts} ${copy.analysts.toLowerCase()}` :
        input.weight != null ? copy.analystCountUnavailable : null,
    ].filter(Boolean).join(" · "),
    ...(input.formula && input.name ? [input.formula] : []),
    ...(input.derivation ? [
      input.derivation.formula ?? copy.differenceBetweenReportedPeriods,
      ...(input.derivation.periods ?? []).map(([start, end], index) =>
        `${input.derivation?.tags?.[index] ?? ""} · ${[start, end].filter(Boolean).map(formatDate).join(` ${copy.toLowercase} `)}`),
    ] : []),
    ...(input.components ?? []).flatMap(ratioProvenance),
  ];
}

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
  if (result.isPending) return <p role="status">{copy.loadingDailyValues}</p>;
  if (result.isError) return <p role="alert">{result.error.message}</p>;
  const last = [...result.data.points].reverse().find(point => point.value != null);
  return <>
    {last?.value != null && <p className="summary-period">
      {ratioNumber.format(last.value)} {row.unit} · {basisLabel(last, row.key)}
    </p>}
    <RatioChart row={row} points={result.data.points} />
  </>;
}

export function RatiosTab({ ticker, workspace }: {
  ticker: string; workspace?: { cadence: RatioCadence; render: (data?: RatioTable) => ReactNode };
}) {
  const [localCadence, setCadence] = useState<RatioCadence>("annual");
  const cadence = workspace?.cadence ?? localCadence;
  const [selected, setSelected] = useState("");
  const [daily, setDaily] = useState(false);
  const result = useQuery({
    queryKey: ["ratios", ticker, cadence],
    queryFn: ({ signal }) => api.ratios(ticker, cadence, signal),
    staleTime: 60_000,
    retry: false,
  });
  const active = result.data?.rows.find(row => row.key === selected) ?? result.data?.rows[0];
  const select = (key: string) => {
    setSelected(key);
    setDaily(false);
  };
  if (workspace) return <>{workspace.render(result.data)}
    {result.data?.stale && <p className="notice" role="status">{copy.usingCachedSecData}</p>}
  </>;
  return <section className="financials" aria-label={copy.ratios}>
    <div className="financial-toolbar">
      <div className="segmented" role="group" aria-label={copy.dateRange}>
        {cadences.map(([key, label]) => <button key={key} type="button" className="control"
          aria-pressed={cadence === key} onClick={() => setCadence(key)}>{label}</button>)}
      </div>
    </div>
    {result.isPending ? <p role="status">{copy.loadingRatios}</p> :
      result.isError ? <p role="alert">{result.error.message}</p> :
      <>
        {result.data.stale && <p className="notice" role="status">{copy.usingCachedSecData}</p>}
        <RatioTables data={result.data} active={active?.key} select={select} ticker={ticker} cadence={cadence} />
        {active && <section className="chart-panel" aria-labelledby="ratio-chart-title">
          <h2 id="ratio-chart-title">{active.name} <small>{active.unit}</small></h2>
          {active.group === copy.valuation && <div className="segmented" role="group" aria-label={copy.chartFrequency}>
            <button type="button" className="control" aria-pressed={!daily} onClick={() => setDaily(false)}>{copy.tableValues}</button>
            <button type="button" className="control" aria-pressed={daily} onClick={() => setDaily(true)}>{copy.daily}</button>
          </div>}
          {daily && active.group === copy.valuation ? <DailyRatioChart ticker={ticker} row={active} /> :
            <RatioChart row={active} discrete={active.group === "Forward"}
              points={active.group === "Forward" ? result.data.forward[active.key] ?? [] : [...active.cells].reverse()} />}
        </section>}
      </>}
  </section>;
}

function RatioTables({ data, active, select, ticker, cadence }: {
  data: RatioTable; active?: string; select: (key: string) => void; ticker: string; cadence: RatioCadence;
}) {
  const groups = new Map<string, RatioTable["rows"]>();
  for (const row of data.rows) {
    const group = groups.get(row.group) ?? [];
    group.push(row);
    groups.set(row.group, group);
  }
  return <>{[...groups].map(([group, rows]) => {
    const forward = group === "Forward";
    return <section className="ratio-group" key={group} aria-label={group}>
      <h2>{group}</h2>
      <div className="table-scroll" tabIndex={0} aria-label={`${group} · ${copy.values}`}>
        <table>
          <thead><tr><th scope="col">{copy.metric}</th>
            {forward ? <th scope="col">{copy.lastUpdated}<small>{formatDate(data.current[rows[0].key]?.end)}</small></th> :
              data.columns.map(day => <th scope="col" key={day}>{day}</th>)}
          </tr></thead>
          <tbody>{rows.map(row => <tr key={row.key} data-selected={active === row.key}>
            <th scope="row"><button type="button" className="metric-button" aria-pressed={active === row.key}
              onClick={() => select(row.key)}>{row.name} <small>{row.unit}</small></button>
              <ChartLink ticker={ticker} id={`ratio:${row.key}`} cadence={cadence} />
            </th>
            {forward ? <td><RatioCell cell={data.current[row.key]} ratio={row} /></td> :
              row.cells.map(cell => <td key={cell.end}><RatioCell cell={cell} ratio={row} /></td>)}
          </tr>)}</tbody>
        </table>
      </div>
    </section>;
  })}</>;
}
