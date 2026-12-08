import type { Financials, FinancialValue, Statement } from "../../api/client";

export const statements: Record<Statement, string> = {
  income: "Gewinn- und Verlustrechnung",
  balance: "Bilanz",
  cashflow: "Kapitalflussrechnung",
};

const labels: Record<string, string> = {
  revenue: "Umsatz",
  cost_of_revenue: "Umsatzkosten",
  gross_profit: "Bruttoergebnis",
  operating_income: "Betriebsergebnis",
  net_income: "Nettoergebnis",
  eps_basic: "Ergebnis je Aktie (unverwässert)",
  eps_diluted: "Ergebnis je Aktie (verwässert)",
  assets: "Vermögen",
  current_assets: "Kurzfristiges Vermögen",
  liabilities: "Verbindlichkeiten",
  current_liabilities: "Kurzfristige Verbindlichkeiten",
  equity: "Eigenkapital",
  cash: "Zahlungsmittel",
  operating_cash_flow: "Operativer Cashflow",
  investing_cash_flow: "Cashflow aus Investitionen",
  financing_cash_flow: "Cashflow aus Finanzierung",
  capital_expenditure: "Investitionsausgaben",
};

export const metricName = (metric: string) => labels[metric] ?? metric;
export const seriesKey = (value: FinancialValue) => `${value.metric}:${value.unit}`;

const number = new Intl.NumberFormat("de-DE", { maximumSignificantDigits: 17 });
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
  if (value.fiscal_year === null) return value.end;
  if (cadence === "annual") return `GJ ${value.fiscal_year}`;
  return value.fiscal_quarter ? `Q${value.fiscal_quarter} ${value.fiscal_year}` : value.end;
}

export function provenance(value: FinancialValue) {
  const derivation = value.derivation;
  const method = value.fiscal_quarter === 4
    ? "abgeleitet: Geschäftsjahr minus 9 Monate"
    : "abgeleitet: kumulierter Wert minus vorheriger kumulierter Wert";
  return [
    `Quelle: ${[value.source, [value.namespace, value.tag].filter(Boolean).join(":")].filter(Boolean).join(" · ")}`,
    value.accessions.filter(Boolean).length ? `Einreichung: ${value.accessions.filter(Boolean).join(", ")}` : "",
    value.filed ? `Eingereicht am ${value.filed}` : "",
    derivation && (derivation.formula ? `abgeleitet: ${derivation.formula}` : method),
    derivation?.periods?.map(([start, end], index) =>
      `${derivation.tags?.[index] ?? ""} (${start} bis ${end})`).join(" − "),
  ].filter(Boolean).join("\n");
}
