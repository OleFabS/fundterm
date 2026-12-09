import { copy } from "../../text";
import type { Financials } from "../../api/client";
import { FinancialCell } from "./FinancialCell";
import { financialGrid, metricName, periodLabel } from "./financialData";

export function OverviewTab({ data }: { data: Financials }) {
  const income = financialGrid(data.values, "income", "annual");
  const balance = financialGrid(data.values, "balance", "annual");
  const cashflow = financialGrid(data.values, "cashflow", "annual");
  const metrics = [
    ["revenue", income], ["net_income", income], ["assets", balance], ["operating_cash_flow", cashflow],
  ] as const;
  return <section aria-labelledby="overview-title">
    <h2 id="overview-title">{copy.secFinancialMetrics}</h2>
    {data.hint ? <p className="notice">{data.hint}</p> : <dl className="summary-grid">
      {metrics.map(([metric, grid]) => {
        const rows = grid.rows.filter(([, row]) => row.metric === metric);
        const latest = grid.columns.flatMap(column =>
          rows.map(([, row]) => row.cells.get(column.end)),
        ).find(Boolean);
        return <div className="summary-card" key={metric}>
          <dt>{metricName(metric)}</dt>
          <dd><FinancialCell value={latest} /></dd>
          {latest && <dd className="summary-period">{periodLabel(latest, "annual")} · {latest.unit}</dd>}
        </div>;
      })}
    </dl>}
  </section>;
}
