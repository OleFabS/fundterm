import { formatMonthYear, scaleLabels } from "../../format";
import { copy } from "../../text";
import type { ChartPoint, ChartSeries, ForwardHorizon, RatioCadence, Statement } from "../../api/client";

export type FinancialSection = Statement | "ratios" | "kpis";
export const sections: Record<FinancialSection, string> = {
  income: copy.incomeStatement, balance: copy.balanceSheet, cashflow: copy.cashFlow, ratios: copy.ratios, kpis: copy.segmentsKpis,
};

export type TablePeriod = {
  id: string; end: string; label: string; cadence: RatioCadence; horizon?: ForwardHorizon; estimate?: boolean;
};
export type Scale = "1" | "1000" | "1000000" | "1000000000";
export const scales: Record<Scale, string> = scaleLabels;
export const defaultFilters = {
  cadence: "annual" as RatioCadence, start: "", end: "", currency: "", scale: "1000000" as Scale,
  decimals: 0, reverse: false, common: false, estimates: true, growth: "" as "" | "growth" | "quarter_growth",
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
  const ordered = rows.filter(row => sectionOf(row) === section);
  if (section === "kpis" || section === "ratios") return ordered;
  ordered.sort((a, b) => (a.order ?? orderedMetrics.indexOf(metric(a))) - (b.order ?? orderedMetrics.indexOf(metric(b))));
  const ids = new Set(ordered.map(row => row.id));
  const children = new Map<string, ChartSeries[]>();
  for (const row of ordered) {
    if (!row.parent || !ids.has(row.parent)) continue;
    const siblings = children.get(row.parent) ?? [];
    siblings.push(row);
    children.set(row.parent, siblings);
  }
  const tree: ChartSeries[] = [];
  const visited = new Set<string>();
  function visit(row: ChartSeries) {
    if (visited.has(row.id)) return;
    visited.add(row.id);
    tree.push(row);
    children.get(row.id)?.forEach(visit);
  }
  ordered.filter(row => !row.parent || !ids.has(row.parent)).forEach(visit);
  ordered.forEach(visit);
  return tree;
}

export function periodLabel(end: string, cadence: RatioCadence, estimate = false) {
  const monthYear = formatMonthYear(end);
  if (estimate) return `${monthYear} (E)`;
  return cadence === "ltm" ? `LTM · ${monthYear}` : monthYear;
}

export function periodColumns(rows: ChartSeries[], cadence: RatioCadence, includeEstimates = true): TablePeriod[] {
  const statements = rows.filter(row => row.kind === "financial");
  const reported = new Set<string>();
  const estimated = new Set<string>();
  const collect = (period: RatioCadence) => {
    for (const row of statements) {
      for (const point of row.points[period]) {
        if (point.value == null && !(period === "ltm" && point.reason)) continue;
        if (point.estimate) estimated.add(point.end);
        else reported.add(point.end);
      }
    }
  };
  collect(cadence);
  const allDates = [...new Set([...reported, ...(includeEstimates ? estimated : [])])].sort();
  const periods: TablePeriod[] = allDates.map(end => {
    const estimate = !reported.has(end) && estimated.has(end);
    return { id: end, end, cadence, estimate: estimate || undefined, label: periodLabel(end, cadence, estimate) };
  });
  if (cadence === "annual") {
    const ltmDates = [...new Set(statements.flatMap(row =>
      row.points.ltm.filter(point => point.value != null || point.reason).map(point => point.end),
    ))].sort();
    const latest = ltmDates.at(-1);
    if (latest) periods.push({ id: "LTM", end: latest, cadence: "ltm", label: "LTM" });
  }
  return periods;
}

export function periodRange(periods: TablePeriod[], filters: Filters) {
  const ordinary = periods.filter(period => period.id !== "LTM");
  const historical = ordinary.filter(period => !period.estimate);
  const estimateCount = ordinary.length - historical.length;
  const limit = filters.cadence === "annual"
    ? 10 + estimateCount
    : filters.cadence === "quarter"
      ? 12 + estimateCount
      : ordinary.length;
  return {
    from: filters.start || ordinary.slice(-limit)[0]?.end || periods[0]?.end || "",
    to: filters.end || periods.at(-1)?.end || "",
  };
}

export function financialUnit(row: ChartSeries, filters: Filters) {
  const unit = filters.common && row.kind === "financial" ? "%" : row.unit;
  const scalable = /^[A-Z]{3}$/.test(unit) || unit === "shares" || unit === "count";
  return { unit, scale: scalable && filters.scale !== "1" ? scales[filters.scale] : "" };
}

export function financialDecimals(unit: string, adjustment: number) {
  if (unit.endsWith("/shares")) return 2;
  const base = ["%", "×", "bps", "pure"].includes(unit) ? 1 : 0;
  return Math.max(0, Math.min(8, base + adjustment));
}

export function periodPoints(row: ChartSeries, columns: TablePeriod[], filters: Filters) {
  const indexed = new Map<string, ChartPoint>();
  for (const cadence of new Set(columns.map(column => column.cadence))) {
    for (const point of row.points[cadence]) {
      indexed.set(`${cadence}:${point.end}`, point);
    }
  }
  const section = sectionOf(row);
  return columns.map(column => {
    const point = column.horizon ? row.consensus?.[column.horizon]
      : column.id === "LTM" && (row.kind === "ratio" && (row.current || row.daily || row.observation))
        ? row.current
        : row.observation ? undefined : indexed.get(`${column.cadence}:${column.end}`);
    const common = filters.common && row.kind === "financial";
    const conversion = common ? point?.conversions[section === "balance" ? "asset_share" : "margin"] : undefined;
    const { unit, scale } = financialUnit(row, filters);
    const value = common ? conversion?.value ?? null : point?.value ?? null;
    return {
      point, unit, decimals: financialDecimals(unit, filters.decimals + Number(
        row.kind === "ratio" && unit === "shares" && Boolean(scale),
      )), value: value == null ? null : value / (scale ? Number(filters.scale) : 1),
      growth: filters.growth ? point?.conversions[filters.growth] : undefined,
      provenance: conversion ?? point,
      scale,
    };
  });
}
