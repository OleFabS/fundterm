import type { ChartPoint, ChartSeries, RatioCadence, Statement } from "../../api/client";

export type FinancialSection = Statement | "ratios" | "kpis";
export const sections: Record<FinancialSection, string> = {
  income: "GuV", balance: "Bilanz", cashflow: "Cashflow", ratios: "Kennzahlen", kpis: "Segmente & KPIs",
};

export type TablePeriod = { id: string; end: string; label: string; cadence: RatioCadence };
export type Scale = "1" | "1000" | "1000000" | "1000000000";
export const scales: Record<Scale, string> = { "1": "Einheiten", "1000": "Tsd.", "1000000": "Mio.", "1000000000": "Mrd." };
export const defaultFilters = {
  cadence: "annual" as RatioCadence, start: "", end: "", currency: "", scale: "1" as Scale,
  decimals: 0, reverse: false, common: false, growth: "" as "" | "growth" | "quarter_growth",
};
export type Filters = typeof defaultFilters;

const totalMetrics = new Set([
  "revenue", "gross_profit", "operating_income", "net_income", "assets", "liabilities", "equity", "operating_cash_flow",
]);
const orderedMetrics = [
  "revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income", "eps_basic", "eps_diluted",
  "assets", "current_assets", "liabilities", "current_liabilities", "equity", "cash",
  "operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capital_expenditure",
];
const metric = (row: ChartSeries) => row.id.split(":")[1];
export const currencyOf = (unit: string) => /^([A-Z]{3})(?:\/shares)?$/.exec(unit)?.[1];
export const isTotal = (row: ChartSeries) => row.total || (row.kind === "financial" && totalMetrics.has(metric(row)));

export function sectionOf(row: ChartSeries): FinancialSection {
  if (row.kind === "ratio") return "ratios";
  if (row.kind !== "financial") return "kpis";
  if (row.statement) return row.statement;
  const index = orderedMetrics.indexOf(metric(row));
  return index >= 13 ? "cashflow" : index >= 7 ? "balance" : "income";
}

export function tableRows(rows: ChartSeries[], section: FinancialSection) {
  return rows.filter(row => sectionOf(row) === section)
    .sort((a, b) => section === "kpis" || section === "ratios" ? 0
      : (a.order ?? orderedMetrics.indexOf(metric(a))) - (b.order ?? orderedMetrics.indexOf(metric(b))));
}

export function periodColumns(rows: ChartSeries[], cadence: RatioCadence): TablePeriod[] {
  const anchors = new Map<string, string>();
  for (const row of rows) {
    if (row.observation) continue;
    for (const point of row.points[cadence]) {
      const current = anchors.get(point.calendar_quarter);
      if (!current || (row.kind === "financial" && point.end > current)) anchors.set(point.calendar_quarter, point.end);
    }
  }
  const dates = new Set(rows.flatMap(row => row.points[cadence].flatMap(point => point.value == null ? [] : [
    row.observation ? anchors.get(point.calendar_quarter) ?? point.end : point.end,
  ])));
  const periods = [...dates].sort().map(end => ({
    id: end, end, cadence, label: cadence === "ltm" ? `LTM · ${end}` : end,
  }));
  if (cadence === "annual") {
    const financialEnds = rows.filter(row => row.kind === "financial").flatMap(row => row.points.ltm.map(point => point.end));
    const latest = (financialEnds.length ? financialEnds : rows.flatMap(row => row.points.ltm.map(point => point.end))).sort().at(-1);
    if (latest) periods.push({ id: "LTM", end: latest, cadence: "ltm", label: "LTM" });
  }
  return periods.sort((a, b) => a.end.localeCompare(b.end) || Number(a.id === "LTM") - Number(b.id === "LTM"));
}

export function periodPoints(row: ChartSeries, columns: TablePeriod[], filters: Filters) {
  const indexed = new Map<string, ChartPoint>();
  for (const cadence of new Set(columns.map(column => column.cadence))) {
    for (const point of row.points[cadence]) {
      indexed.set(`${cadence}:${point.end}`, point);
      if (row.observation) indexed.set(`${cadence}:${point.calendar_quarter}`, point);
    }
  }
  const section = sectionOf(row);
  return columns.map(column => {
    const quarter = `${column.end.slice(0, 4)}-Q${Math.ceil(Number(column.end.slice(5, 7)) / 3)}`;
    const point = indexed.get(`${column.cadence}:${column.end}`) ??
      (row.observation ? indexed.get(`${column.cadence}:${quarter}`) : undefined);
    const common = filters.common && row.kind === "financial";
    const conversion = common ? point?.conversions[section === "balance" ? "asset_share" : "margin"] : undefined;
    const unit = common ? "%" : row.unit;
    const scalable = currencyOf(unit) || (row.kind === "kpi" && !["", "%", "bps", "×", "pure"].includes(unit));
    const scaled = !common && Boolean(scalable) && !unit.includes("/") && filters.scale !== "1";
    const value = common ? conversion?.value ?? null : point?.value ?? null;
    return {
      point, unit, value: value == null ? null : value / (scaled ? Number(filters.scale) : 1),
      growth: filters.growth ? point?.conversions[filters.growth] : undefined,
      provenance: conversion ?? point,
      scale: scaled ? scales[filters.scale] : "",
    };
  });
}
