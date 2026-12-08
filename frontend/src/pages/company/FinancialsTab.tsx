import { ChartLink } from "../charts/ChartLink";
import { lazy, Suspense, useMemo, useState } from "react";
import type { Financials, Statement } from "../../api/client";
import { FinancialCell } from "./FinancialCell";
import { financialGrid, metricName, periodLabel, statements } from "./financialData";

import { RatiosTab } from "./RatiosTab";
import { SegmentTables } from "./SegmentTable";
import { KpiTab } from "./KpiTab";

const sections = { income: "GuV", balance: "Bilanz", cashflow: "Cashflow", ratios: "Kennzahlen", kpis: "Segmente & KPIs" } as const;
export type FinancialSection = keyof typeof sections;

export function FinancialsTab({ data, ticker, cik = "", initial = "income" }: {
  data: Financials; ticker: string; cik?: string; initial?: FinancialSection;
}) {
  const [section, setSection] = useState(initial);
  return <section aria-label="Financials">
    <div className="segmented" role="tablist" aria-label="Financials-Bereiche">
      {(Object.keys(sections) as FinancialSection[]).map(item =>
        <button type="button" className="control" role="tab" aria-selected={section === item} key={item}
          onClick={() => setSection(item)}>{sections[item]}</button>,
      )}
    </div>
    <div role="tabpanel" aria-label={sections[section]}>
      {section === "ratios" ? <RatiosTab ticker={ticker} /> : section === "kpis" ? <>
        <SegmentTables ticker={ticker} cik={cik} /><KpiTab ticker={ticker} />
      </> : <StatementTable data={data} ticker={ticker} statement={section} />}
    </div>
  </section>;
}

const MetricChart = lazy(() => import("../../components/charts/MetricChart"));

function StatementTable({ data, ticker, statement }: { data: Financials; ticker: string; statement: Statement }) {
  const [cadence, setCadence] = useState<"annual" | "quarter">("annual");
  const [selected, setSelected] = useState("");
  const grid = useMemo(() => financialGrid(data.values, statement, cadence, data.ltm), [data.values, data.ltm, statement, cadence]);
  const active = grid.rows.find(([key]) => key === selected) ?? grid.rows[0];
  const points = useMemo(() => [...grid.columns].reverse().map(column => ({
    date: column.period === "ltm" ? `LTM · ${column.end}` : column.end,
    value: active?.[1].cells.get(column.end)?.value ?? null,
  })), [grid.columns, active]);
  const note = cadence === "quarter" ? data.quarterly_note : null;

  return <section className="financials" aria-label="Financials">
    <div className="financial-toolbar">
      <div className="segmented" role="group" aria-label="Zeitraum">
        <button type="button" className="control" aria-pressed={cadence === "annual"} onClick={() => setCadence("annual")}>Jährlich</button>
        <button type="button" className="control" aria-pressed={cadence === "quarter"} onClick={() => setCadence("quarter")}>Quartalsweise</button>
      </div>
    </div>
    {note && <p className="notice" role="status">{note}</p>}
    {cadence === "quarter" && data.quarterly_stale &&
      <p className="notice" role="status">Yahoo-Quartalswerte aus dem Cache.</p>}
    {grid.rows.length === 0 ?
      (!note && <p className="notice">{data.hint ?? "Keine Werte für diesen Zeitraum verfügbar."}</p>) :
      <>
        <div className="table-scroll" tabIndex={0} aria-label={statements[statement]}>
          <table>
            <thead><tr><th scope="col">Kennzahl</th>{grid.columns.map(column =>
              <th key={column.end} scope="col">{periodLabel(column, cadence)}<small>{column.end}</small></th>,
            )}</tr></thead>
            <tbody>{grid.rows.map(([key, row]) => <tr key={key} data-selected={key === active[0]}>
              <th scope="row">
                <button type="button" className="metric-button" aria-pressed={key === active[0]} onClick={() => setSelected(key)}>
                  {metricName(row.metric)} <small>{row.unit}</small>
                </button>
                <ChartLink ticker={ticker} id={`financial:${key}`} cadence={cadence} />
              </th>
              {grid.columns.map(column => <td key={column.end}><FinancialCell value={row.cells.get(column.end)} /></td>)}
            </tr>)}</tbody>
          </table>
        </div>
        <section className="chart-panel" aria-labelledby="metric-title">
          <h2 id="metric-title">{metricName(active[1].metric)} <small>{active[1].unit}</small></h2>
          <Suspense fallback={<p role="status">Graph wird geladen …</p>}>
            <MetricChart label={metricName(active[1].metric)} unit={active[1].unit} points={points} />
          </Suspense>
        </section>
      </>}
  </section>;
}
