import { formatPercent } from "../../format";
import { copy } from "../../text";
import { cadences, type ChartCadence, type ChartGuide, type ChartLine, type SeriesDisplay } from "../../pages/charts/chartData";

const colors = ["#9ad36d", "#ec9a6d", "#ada2f5", "#5ec7d4", "#e7c96d", "#f593b2", "#84aaf2", "#62cba0"];

export function seriesColor(index: number) {
  return colors[index] ?? `hsl(${Math.round(index * 137.508) % 360}, 64%, 65%)`;
}

export function defaultDisplay(color: string): SeriesDisplay {
  return { color, ownAxis: false, inverse: false, labels: true, hidden: false, guides: [] };
}

const dayMs = 86_400_000;

function percent(value: number | undefined) {
  return value == null || !Number.isFinite(value) ? "–" : formatPercent(value, 1);
}

function elapsedYears(start: string, end: string) {
  if (start.slice(5) === end.slice(5)) return Number(end.slice(0, 4)) - Number(start.slice(0, 4));
  return (Date.parse(end) - Date.parse(start)) / (365.2425 * dayMs);
}

export function legendLabel(line: ChartLine, cadence: ChartCadence) {
  const values = line.points.filter(point => point?.value != null);
  const first = values[0];
  const last = values.at(-1);
  const years = first && last ? elapsedYears(first.end, last.end) : 0;
  const start = first?.value ?? 0;
  const end = last?.value ?? 0;
  const change = years > 0 && start !== 0 ? (end - start) / Math.abs(start) * 100 : undefined;
  const cagr = years > 0 && start > 0 && end >= 0 ? ((end / start) ** (1 / years) - 1) * 100 : undefined;
  const period = line.cadence ?? cadence;
  const frequency = line.observation ? copy.consensusSnapshots : period === "daily" ? copy.daily : cadences[period];
  return `${line.name} (${frequency}) (${[line.scale, line.unit].filter(Boolean).join(" ")}) (${copy.totalChange}: ${percent(change)}) (${copy.cagr}: ${percent(cagr)})`;
}

export function guideValue(guide: ChartGuide, line: ChartLine) {
  const values = line.points.flatMap(point => point?.value == null ? [] : [point.value]).sort((a, b) => a - b);
  const middle = Math.floor(values.length / 2);
  if (!values.length) return undefined;
  switch (guide) {
    case "mean": return values.reduce((sum, value) => sum + value, 0) / values.length;
    case "median": return values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2;
    case "low": return values[0];
    case "high": return values.at(-1);
  }
}

export function moveRow<T extends { id: string }>(rows: T[], from: string, to: string): T[] {
  const fromIndex = rows.findIndex(row => row.id === from);
  const toIndex = rows.findIndex(row => row.id === to);
  if (fromIndex === -1 || toIndex === -1 || fromIndex === toIndex) return rows;
  const next = [...rows];
  next.splice(toIndex, 0, ...next.splice(fromIndex, 1));
  return next;
}
