import type { ChartSeries } from "../../api/client";
import { defaultDisplay, seriesColor } from "../charts/seriesDisplay";
import type { ChartData, ChartLine, SeriesDisplay, SeriesStyle } from "../../pages/charts/chartData";
import { periodPoints, type Filters, type TablePeriod } from "./workspaceData";

export type FinancialSelection = SeriesDisplay & { id: string; style: SeriesStyle };

export function addFinancialSelection(current: FinancialSelection[], id: string): FinancialSelection[] {
  let index = 0;
  const used = new Set(current.map(item => item.color));
  while (used.has(seriesColor(index))) index++;
  return [...current, { id, style: "bar", ...defaultDisplay(seriesColor(index)) }];
}

export function financialChart(
  selected: FinancialSelection[],
  rows: ChartSeries[],
  columns: TablePeriod[],
  filters: Filters,
): ChartData {
  const lookup = new Map(rows.map(series => [series.id, series]));
  const lines = selected.flatMap((selection): ChartLine[] => {
    const row = lookup.get(selection.id);
    if (!row) return [];
    const cells = periodPoints(row, columns, filters);
    const unit = cells[0]?.unit ?? row.unit;
    return [{
      id: selection.id,
      name: row.name,
      unit,
      scale: cells[0]?.scale, decimals: cells[0]?.decimals,
      style: selection.style === "line" ? "line" : "bar",
      stack: selection.style === "stack" ? JSON.stringify([row.kind === "segment" && !row.total ? row.group_key ?? row.group : "", unit]) : undefined,
      display: selection,
      points: cells.map(cell => cell.point && cell.provenance && { ...cell.point, ...cell.provenance, value: cell.value }),
    }];
  });
  return {
    categories: columns.map(column => column.label),
    periodEnds: columns.map(column => column.end),
    latestPeriodIndex: columns.findIndex(column => column.id === "LTM"),
    lines, units: [...new Set(lines.map(line => line.unit))],
    missing: [], skipped: [], unavailable: [], fiscalMismatch: false,
    display: { cadence: filters.cadence, decimals: filters.decimals },
  };
}
