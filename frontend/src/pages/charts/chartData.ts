import { copy } from "../../text";
import type { ChartCatalog, ChartPoint, ChartSeries, ChartTransform, ChartValue, RatioCadence } from "../../api/client";

export const MAX_LINES = 8;
export const MAX_COMPANIES = 5;
export const tickerInput = (ticker: string) => ticker.trim().toUpperCase().replaceAll(".", "-");
export const validTicker = (ticker: string) => /^[A-Z0-9][A-Z0-9-]{0,15}$/.test(ticker);
export const transforms: Record<ChartTransform, string> = {
  value: copy.value, growth: copy.yearOverYearGrowth, margin: copy.shareOfRevenue, per_share: copy.perShare,
};
export type ChartCadence = RatioCadence | "daily";
export const cadences: Record<ChartCadence, string> = {
  annual: copy.annual, quarter: copy.quarterly, ltm: "LTM", daily: copy.dailyValuation,
};
export const kinds: Record<ChartSeries["kind"], string> = {
  financial: copy.financials, segment: copy.segments, kpi: copy.kpis, ratio: copy.ratios,
};

export type SeriesStyle = "line" | "bar" | "stack";
export type CompanySeriesOptions = Partial<Omit<SeriesDisplay, "color">> & { style?: SeriesStyle; removed?: boolean };
export type Selection = {
  id: string;
  label?: string;
  style: "line" | "bar";
  transform: ChartTransform;
  stack: boolean;
  companies?: Record<string, CompanySeriesOptions>;
};
export type ChartSetup = {
  tickers: string[];
  selections: Selection[];
  cadence: ChartCadence;
  start: string;
  end: string;
  title: string;
};

export function addSelection(current: Selection[], id: string): Selection[] {
  return current.length >= MAX_LINES || current.some(item => item.id === id)
    ? current
    : [...current, { id, style: "line", transform: "value", stack: false }];
}

export function searchSeries(series: ChartSeries[], query: string): ChartSeries[] {
  const tokens = query.toLowerCase().trim().split(/\s+/);
  return series.filter(row => {
    const label = [row.name, row.group, row.unit, kinds[row.kind], row.id].join(" ").toLowerCase();
    return tokens.every(token => label.includes(token));
  });
}

export function label(row: ChartSeries): string {
  return row.group ? `${row.group} · ${row.name}` : row.name;
}

function seriesParts(id: string): string[] {
  try {
    const parts: unknown = JSON.parse(id);
    return Array.isArray(parts) && parts.every(part => typeof part === "string") ? parts : [];
  } catch {
    return [];
  }
}

export function selectionName(id: string): string {
  return seriesParts(id).slice(1, id.startsWith('["segment",') ? 3 : 2).join(" · ") || id;
}

function identity(id: string): string {
  if (id.startsWith("financial:")) return id.split(":").slice(0, -1).join(":");
  const parts = seriesParts(id);
  if (parts.length) return JSON.stringify(parts.filter((_, index) => index !== (parts[0] === "segment" ? 3 : 2)));
  return id;
}

export function matchingSeries(catalog: ChartCatalog, id: string): ChartSeries | undefined {
  const exact = catalog.series.find(row => row.id === id);
  if (exact) return exact;
  const matches = catalog.series.filter(row => identity(row.id) === identity(id));
  return matches.length === 1 ? matches[0] : undefined;
}

export type PlottedPoint = ChartValue & Pick<
  ChartPoint, "end" | "document" | "status" | "estimated_end" | "convention" | "estimate" | "analysts"
>;
export const guideNames = { mean: copy.mean, median: copy.median, low: copy.minimum, high: copy.maximum } as const;
export type ChartGuide = keyof typeof guideNames;
export type SeriesDisplay = {
  color: string;
  ownAxis: boolean;
  inverse: boolean;
  labels: boolean;
  hidden: boolean;
  guides: ChartGuide[];
};

export type ChartLine = {
  id: string;
  name: string;
  unit: string;
  points: (PlottedPoint | undefined)[];
  style: Selection["style"];
  stack?: string;
  observation?: boolean;
  cadence?: ChartCadence;
  frequency?: "daily" | "period";
  formula?: string;
  display?: SeriesDisplay;
  selectionId?: string;
  ticker?: string;
  scale?: string;
  decimals?: number;
};

export type ChartData = {
  categories: string[];
  periodEnds?: string[];
  latestPeriodIndex?: number;
  units: string[];
  missing: string[];
  skipped: string[];
  unavailable: string[];
  fiscalMismatch: boolean;
  lines: ChartLine[];
  display?: { cadence: ChartCadence; decimals: number };
};

function slot(point: ChartPoint, cadence: ChartCadence, compare: boolean): string {
  if (cadence === "daily") return point.end;
  return compare ? point.calendar_quarter : cadence === "annual" ? point.end.slice(0, 4)
    : point.calendar_quarter;
}

function timeline(first: string, last: string): string[] {
  if (!first) return [];
  const quarter = first.includes("-Q");
  const index = (label: string) => quarter
    ? Number(label.slice(0, 4)) * 4 + Number(label.slice(-1)) - 1
    : Number(label);
  const start = index(first);
  return Array.from({ length: index(last) - start + 1 }, (_, step) => {
    const value = start + step;
    return quarter ? `${Math.floor(value / 4)}-Q${value % 4 + 1}` : String(value);
  });
}

export function dailyKey(ticker: string, row: ChartSeries): string {
  return `${ticker}:${row.id}`;
}

export function chartData(setup: ChartSetup, catalogs: ChartCatalog[], daily: Record<string, ChartPoint[]> = {}): ChartData {
  const units: string[] = [];
  const missing: string[] = [];
  const skipped: string[] = [];
  const unavailable: string[] = [];
  const dates = new Set<string>();
  const compare = setup.tickers.length > 1;
  const fiscalEnds = catalogs.map(catalog => catalog.fiscal_year_end).filter(Boolean);
  // 52/53-week companies may report different month days at the same fiscal anchor.
  const fiscalMismatch = new Set(fiscalEnds).size > 1;
  const pending: (Omit<ChartLine, "points"> & { byDate: Map<string, PlottedPoint> })[] = [];

  for (const selection of setup.selections) {
    const original = catalogs.map(catalog => matchingSeries(catalog, selection.id)).find(Boolean);
    for (const catalog of catalogs) {
      const companyOptions = selection.companies?.[catalog.ticker];
      if (companyOptions?.removed) continue;
      const row = matchingSeries(catalog, selection.id);
      if (!row) {
        missing.push(`${catalog.ticker} · ${original ? label(original) : selection.label || selectionName(selection.id)}`);
        continue;
      }
      const unit = selection.transform === "value" ? row.unit
        : selection.transform === "per_share" ? `${row.unit}/shares` : "%";
      const name = `${catalog.ticker} · ${label(row)}${selection.transform === "value" ? "" : ` · ${transforms[selection.transform]}`}`;
      const available = setup.cadence === "daily"
        ? row.observation ? row.points.quarter : daily[dailyKey(catalog.ticker, row)] ?? []
        : row.points[setup.cadence];
      const points = available.filter(point =>
        (!setup.start || point.end >= setup.start) && (!setup.end || point.end <= setup.end),
      );
      const style = companyOptions?.style ?? selection.style;
      const segmentStack = row.kind === "segment" && !row.total;
      const autoStack = !companyOptions?.style && selection.stack && style === "bar" && segmentStack;
      const stack = autoStack || style === "stack"
        ? JSON.stringify([catalog.ticker, segmentStack ? row.group_key ?? row.group : "", unit, selection.transform]) : undefined;
      const byDate = new Map<string, PlottedPoint>();
      for (const point of points) {
        const date = slot(point, setup.cadence, compare);
        dates.add(date);
        if (autoStack && !point.stack_component) continue;
        const cell = selection.transform === "value" ? point : point.conversions[selection.transform];
        if (!cell) continue;
        // An observed series can have several intraperiod samples. Use the latest usable one.
        const previous = byDate.get(date);
        if (cell.value !== null || !previous || previous.value === null) byDate.set(date, { ...point, ...cell });
      }
      if (!byDate.size) {
        skipped.push(`${name} (${copy.noValuesInThisPeriod})`);
        continue;
      }
      if ([...byDate.values()].every(point => point.value === null)) {
        const reasons = [...new Set([...byDate.values()].map(point => point.reason).filter(Boolean))];
        unavailable.push(`${name} (${reasons.join(" · ") || copy.noValuesInThisPeriod})`);
      }
      if (!units.includes(unit)) units.push(unit);
      pending.push({
        id: JSON.stringify([catalog.ticker, selection.id]), name, unit,
        selectionId: selection.id, ticker: catalog.ticker, style: style === "line" ? "line" : "bar",
        stack, observation: row.observation, cadence: setup.cadence, formula: row.formula, byDate,
      });
    }
  }
  const sorted = [...dates].sort();
  const categories = setup.cadence === "daily" || (compare && setup.cadence === "annual")
    ? sorted : timeline(sorted[0], sorted.at(-1) ?? "");
  return {
    categories, units, missing, skipped, unavailable, fiscalMismatch,
    lines: pending.map(({ byDate, ...line }): ChartLine => ({
      ...line, points: categories.map(date => byDate.get(date)),
    })),
  };
}
