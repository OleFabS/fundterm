import { describe, expect, it } from "vitest";
import type { ChartCatalog, ChartPoint, ChartSeries } from "../../api/client";
import { addSelection, chartData, searchSeries, type ChartSetup } from "./chartData";

const point = (end: string, value: number, stack_component = true): ChartPoint => ({
  end, value, calendar_quarter: end.startsWith("2025") ? "2025-Q1" : "2024-Q4",
  source: "SEC", derived: false, confirmed: null, reason: null, stack_component,
  accessions: [], conversions: {},
});
const series = (id: string, name: string, points: ChartPoint[], unit = "USD", group?: string): ChartSeries => ({
  id, name, unit, group, kind: group ? "segment" : "financial",
  points: { annual: [], ltm: [], quarter: points },
});
const revenue = "financial:revenue:USD";
const catalog = (ticker: string, fiscal_year_end: string, series: ChartSeries[]): ChartCatalog =>
  ({ ticker, fiscal_year_end, series });
const setup: ChartSetup = {
  tickers: ["NFLX"], cadence: "quarter", selections: [],
  start: "", end: "", title: "",
};

describe("chart builder data", () => {
  it("searches across catalog kinds and enforces the selection limit", () => {
    const rows = [series(revenue, "Total Revenues", []), series("region", "EMEA", [], "USD", "Total Revenues nach Region")];
    expect(searchSeries(rows, "revenue region").map(row => row.id)).toEqual(["region"]);
    const selected = rows.reduce((items, row) => addSelection(items, row.id), setup.selections);
    expect(addSelection(selected, revenue)).toEqual(selected);
    let filled = selected;
    for (let i = 0; i < 10; i++) filled = addSelection(filled, String(i));
    expect(filled).toHaveLength(8);
  });

  it("aligns NFLX and NVDA by calendar quarter, flags fiscal years and uses both units", () => {
    const selections = addSelection([], revenue);
    const plotted = chartData({ ...setup, tickers: ["NFLX", "NVDA"], selections }, [
      catalog("NFLX", "1231", [series(revenue, "Total Revenues", [point("2025-03-31", 10)])]),
      catalog("NVDA", "0126", [series("financial:revenue:EUR", "Total Revenues", [point("2025-01-26", 11)], "EUR")]),
    ]);
    expect(plotted.categories).toEqual(["2025-Q1"]);
    expect(plotted.lines.map(line => line.points[0]?.value)).toEqual([10, 11]);
    expect(plotted.units).toEqual(["USD", "EUR"]);
    expect(plotted.fiscalMismatch).toBe(true);
  });

  it("keeps component bars aligned with the segment total and leaves gaps", () => {
    const region = "Total Revenues nach Region";
    const rows = [
      series("EMEA", "EMEA", [point("2024-12-31", 7), point("2025-03-31", 10)], "USD", region),
      series("UCAN", "UCAN", [point("2024-12-31", 8), point("2025-03-31", 20)], "USD", region),
      series("US", "USA", [point("2024-12-31", 2), point("2025-03-31", 15, false)], "USD", region),
    ];
    const selections = rows.map(row => ({ id: row.id, style: "bar" as const, transform: "value" as const, stack: true }));
    const plotted = chartData({ ...setup, selections }, [catalog("NFLX", "1231", rows)]);
    expect(plotted.lines[0].stack).toBe(plotted.lines[1].stack);
    expect(plotted.lines.map(line => line.points.map(cell => cell?.value))).toEqual([
      [7, 10], [8, 20], [2, undefined],
    ]);
    expect(plotted.lines.reduce((sum, line) => sum + (line.points[1]?.value ?? 0), 0)).toBe(30);
  });
});

it("retains actual observation dates in the daily valuation view", () => {
  const ratio = { ...series("ratio:forward_pe", "Forward-KGV", [
    point("2025-01-26", 20), point("2025-02-26", 25),
  ], "×"), kind: "ratio" as const, observation: true };
  const result = chartData({
    ...setup, cadence: "daily", selections: addSelection([], ratio.id),
  }, [catalog("NVDA", "0126", [ratio])]);
  expect(result.categories).toEqual(["2025-01-26", "2025-02-26"]);
  expect(result.lines[0].points.map(cell => cell?.value)).toEqual([20, 25]);
});

it("applies a template to a second company and names an unavailable series", async () => {
  const { applyTemplate } = await import("./chartTemplates");
  const selections = [
    { ...addSelection([], revenue)[0], transform: "growth" as const, label: "Total Revenues" },
    { ...addSelection([], "segment-only")[0], label: "Streaming · UCAN" },
  ];
  const transferred = applyTemplate({
    name: "Quartale", setup: { ...setup, start: "2024-01-01", selections },
  }, "NVDA");
  expect(transferred.tickers).toEqual(["NVDA"]);
  expect(transferred.start).toBe("2024-01-01");
  expect(transferred.selections[0].transform).toBe("growth");
  const result = chartData(transferred, [
    catalog("NVDA", "0126", [series(revenue, "Total Revenues", [{ ...point("2025-01-26", 10), conversions: { growth: { ...point("2025-01-26", 10), unit: "%" } } }])]),
  ]);
  expect(result.lines.map(line => line.name)).toEqual(["NVDA · Total Revenues · Year-over-year growth"]);
  expect(result.missing).toEqual(["NVDA · Streaming · UCAN"]);
});
