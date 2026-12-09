import { formatDate, numberFormatter } from "../../format";
import { copy } from "../../text";
import type { Financials, FinancialValue, Statement } from "../../api/client";

export const statements: Record<Statement, string> = {
  income: copy.incomeStatement,
  balance: copy.balanceSheet,
  cashflow: copy.cashFlow,
};

const labels: Record<string, string> = {
  revenue: copy.totalRevenues,
  cost_of_revenue: copy.costOfRevenues,
  gross_profit: copy.grossProfit,
  operating_income: copy.operatingProfit,
  net_income: copy.netIncome,
  eps_basic: copy.basicEps,
  eps_diluted: copy.dilutedEps,
  assets: copy.totalAssets,
  current_assets: copy.currentAssets,
  liabilities: copy.totalLiabilities,
  current_liabilities: copy.currentLiabilities,
  equity: copy.equity,
  cash: copy.cashAndCashEquivalents,
  operating_cash_flow: copy.operatingCashFlow,
  investing_cash_flow: copy.investingCashFlow,
  financing_cash_flow: copy.financingCashFlow,
  capital_expenditure: copy.capitalExpenditures,
};

export const metricName = (metric: string) => labels[metric] ?? metric;
export const seriesKey = (value: FinancialValue) => `${value.metric}:${value.unit}`;

const number = numberFormatter({ maximumSignificantDigits: 17 });
const metricOrder = Object.keys(labels);
export const formatValue = (value: number) => number.format(value);

export function financialGrid(values: FinancialValue[], statement: Statement, cadence: "annual" | "quarter", ltm?: Financials["ltm"]) {
  const series = new Map<string, { metric: string; unit: string; cells: Map<string, FinancialValue> }>();
  const periods = new Map<string, Pick<FinancialValue, "end" | "period" | "fiscal_year" | "fiscal_quarter">>();
  const trailing = cadence === "annual" ? ltm : null;
  for (const value of [...values, ...(trailing?.values ?? [])]) {
    if (value.statement !== statement) continue;
    const matching = value.period === "instant"
      ? cadence === "quarter" || value.end === value.fiscal_year_end
      : value.period === cadence;
    if (!matching && !(trailing && value.period === "ltm")) continue;

    const key = seriesKey(value);
    const row = series.get(key) ?? { metric: value.metric, unit: value.unit, cells: new Map() };
    const previous = row.cells.get(value.end);
    if (!previous || (previous.derived && !value.derived) ||
      (previous.derived === value.derived && (value.filed ?? "") > (previous.filed ?? ""))) {
      row.cells.set(value.end, value);
    }
    series.set(key, row);
    if (!periods.has(value.end)) periods.set(value.end, value);
  }

  if (trailing) periods.set(trailing.end, { end: trailing.end, period: "ltm", fiscal_year: null, fiscal_quarter: null });
  return {
    columns: [...periods.values()].sort((a, b) => b.end.localeCompare(a.end)),
    rows: [...series.entries()].sort(([, a], [, b]) => {
      return metricOrder.indexOf(a.metric) - metricOrder.indexOf(b.metric) || a.unit.localeCompare(b.unit);
    }),
  };
}

export function periodLabel(value: Pick<FinancialValue, "end" | "period" | "fiscal_year" | "fiscal_quarter">, cadence: "annual" | "quarter") {
  if (value.period === "ltm") return "LTM";
  if (value.fiscal_year === null) return formatDate(value.end);
  if (cadence === "annual") return `${copy.fy} ${value.fiscal_year}`;
  return value.fiscal_quarter ? `Q${value.fiscal_quarter} ${value.fiscal_year}` : formatDate(value.end);
}

export function provenance(value: FinancialValue) {
  const derivation = value.derivation;
  const method = value.fiscal_quarter === 4
    ? copy.derivedFiscalYearMinusNineMonths
    : copy.derivedCumulativeValueMinusPreviousCumulativeValue;
  return [
    `${copy.source}: ${[value.source, [value.namespace, value.tag].filter(Boolean).join(":")].filter(Boolean).join(" · ")}`,
    value.accessions.filter(Boolean).length ? `${copy.filing}: ${value.accessions.filter(Boolean).join(", ")}` : "",
    value.filed ? `${copy.filedOn} ${formatDate(value.filed)}` : "",
    derivation && (derivation.formula ? `${copy.derived}: ${derivation.formula}` : method),
    derivation?.periods?.map(([start, end], index) =>
      `${derivation.tags?.[index] ?? ""} (${formatDate(start)} ${copy.toLowercase} ${formatDate(end)})`).join(" − "),
  ].filter(Boolean).join("\n");
}
