import type { ChartPoint, ChartSeries } from "../../api/client";
import { defaultDisplay, seriesColor } from "../charts/seriesDisplay";
import type { ChartData, ChartLine, PlottedPoint, SeriesDisplay, SeriesStyle } from "../../pages/charts/chartData";
import { periodPoints, type Filters, type TablePeriod } from "./workspaceData";

export type FinancialSelection = SeriesDisplay & { id: string; style: SeriesStyle; frequency?: "daily" | "period" };

export function addFinancialSelection(current: FinancialSelection[], id: string, row?: ChartSeries): FinancialSelection[] {
  let index = 0;
  const used = new Set(current.map(item => item.color));
  while (used.has(seriesColor(index))) index++;
  const display = defaultDisplay(seriesColor(index));
  return [...current, {
    id, ...display,
    style: row?.daily || row?.observation ? "line" : "bar",
    labels: row?.daily ? false : display.labels,
    frequency: row?.daily ? "daily" : undefined,
  }];
}

export function financialChart(
  selected: FinancialSelection[],
  rows: ChartSeries[],
  columns: TablePeriod[],
  filters: Filters,
  daily: Record<string, ChartPoint[]> = {},
  from = "",
): ChartData {
  const lookup = new Map(rows.map(series => [series.id, series]));
  const dates = new Map<string, TablePeriod>();
  const series = selected.flatMap(selection => {
    const row = lookup.get(selection.id);
    if (!row) return [];
    const isDaily = selection.frequency === "daily";
    let periods = columns;
    let indexedRow = row;
    if (isDaily || row.observation) {
      const byDay = new Map<string, ChartPoint>();
      const observations = isDaily ? daily[row.id] ?? [] : row.points[filters.cadence];
      for (const point of observations) byDay.set(point.end, point);
      if (row.observation && row.current?.value != null) {
        const end = row.current.quote_end ?? row.current.end;
        byDay.set(end, { ...row.current, end });
      }
      const points = [...byDay.values()].filter(point =>
        point.end >= from && (!filters.end || point.end <= filters.end),
      );
      periods = points.map(point => ({
        id: point.end, end: point.end, label: point.end, cadence: filters.cadence,
      }));
      indexedRow = { ...row, observation: false, points: { ...row.points, [filters.cadence]: points } };
    }
    for (const period of periods) dates.set(period.id, period);
    const cells = periodPoints(indexedRow, periods, filters);
    const unit = cells[0]?.unit ?? row.unit;
    const byPeriod = new Map<string, PlottedPoint>();
    cells.forEach((cell, index) => {
      if (cell.point && cell.provenance) {
        byPeriod.set(periods[index].id, { ...cell.point, ...cell.provenance, value: cell.value });
      }
    });
    const line: Omit<ChartLine, "points"> = {
      id: selection.id, name: row.name, unit, formula: row.formula,
      scale: cells[0]?.scale, decimals: cells[0]?.decimals,
      style: selection.style === "line" || isDaily || row.observation ? "line" : "bar",
      stack: selection.style === "stack" && !isDaily && !row.observation
        ? JSON.stringify([row.kind === "segment" && !row.total ? row.group_key ?? row.group : "", unit]) : undefined,
      frequency: selection.frequency,
      cadence: isDaily ? "daily" : filters.cadence,
      observation: row.observation,
      display: selection,
    };
    return [{ line, byPeriod }];
  });
  const timeline = [...dates.values()].sort((a, b) => a.end.localeCompare(b.end) ||
    Number(a.id === "LTM") - Number(b.id === "LTM"));
  const lines = series.map(({ line, byPeriod }) => ({
    ...line, points: timeline.map(period => byPeriod.get(period.id)),
  }));
  return {
    categories: timeline.map(period => period.label),
    periodEnds: timeline.map(period => period.end),
    latestPeriodIndex: timeline.findIndex(period => period.id === "LTM"),
    lines, units: [...new Set(lines.map(line => line.unit))],
    missing: [], skipped: [], unavailable: [], fiscalMismatch: false,
    display: { cadence: filters.cadence, decimals: filters.decimals },
  };
}
