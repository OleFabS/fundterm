import { expect, it } from "vitest";
import type { ChartPoint, ChartSeries } from "../../api/client";
import { defaultFilters, periodColumns, periodLabel, periodPoints, periodRange } from "./workspaceData";

function point(end: string, value: number): ChartPoint {
  return {
    end, value, calendar_quarter: `${end.slice(0, 4)}-Q${Math.ceil(Number(end.slice(5, 7)) / 3)}`,
    source: "SEC", derived: false, confirmed: null, reason: null, accessions: [], conversions: {},
  };
}

function series(unit: string, points: Partial<ChartSeries["points"]>, kind: ChartSeries["kind"] = "financial"): ChartSeries {
  return { id: `${kind}:value:${unit}`, name: "Value", kind, unit, points: { annual: [], quarter: [], ltm: [], ...points } };
}

it("uses statement periods in the selected cadence and appends the latest statement LTM in annual view", () => {
  const statement = series("USD", {
    annual: [point("2025-12-31", 1)],
    quarter: [point("2026-09-30", 2)],
    ltm: [point("2026-09-30", 3)],
  });
  const observation = {
    ...series("×", { annual: [point("2025-12-30", 13), point("2026-12-08", 12)],
      quarter: [point("2026-11-08", 12)], ltm: [point("2026-12-08", 12)] }, "ratio"),
    observation: true, current: point("2026-12-09", 11.5),
  };
  const supplemental = series("USD", { annual: [point("2025-12-30", 4)] }, "segment");
  const rows = [observation, supplemental, statement];
  const annual = periodColumns(rows, "annual");
  expect(annual.map(column => [column.id, column.end])).toEqual([
    ["2025-12-31", "2025-12-31"], ["LTM", "2026-09-30"],
  ]);
  expect(periodPoints(observation, annual, defaultFilters).map(cell => cell.value)).toEqual([null, 11.5]);
  expect(periodColumns(rows, "quarter").map(column => column.end)).toEqual(["2026-09-30"]);
  expect(periodColumns(rows, "ltm").map(column => column.end)).toEqual(["2026-09-30"]);
});

it("formats compact period labels and keeps full dates on the columns", () => {
  expect(periodLabel("2025-12-31", "annual")).toBe("Dec '25");
  expect(periodLabel("2026-09-30", "quarter")).toBe("Sep '26");
  expect(periodLabel("2026-09-30", "ltm")).toBe("LTM · Sep '26");
  const [column] = periodColumns([series("USD", { annual: [point("2025-12-31", 1)] })], "annual");
  expect(column).toMatchObject({ label: "Dec '25", end: "2025-12-31" });
});

it("defaults currency to millions, keeps per-share precision, and adjusts decimals relative to each unit", () => {
  const currency = series("USD", { annual: [point("2025-12-31", 241_606_000_000)] });
  const eps = series("USD/shares", { annual: [point("2025-12-31", 5.25)] });
  const shares = series("shares", { annual: [point("2025-12-31", 1_234_000)] });
  const ratio = series("×", { annual: [point("2025-12-31", 12.5)] }, "ratio");
  const columns = periodColumns([currency], "annual");
  const cell = (row: ChartSeries, filters = defaultFilters) => periodPoints(row, columns, filters)[0];
  expect(cell(currency)).toMatchObject({ value: 241_606, scale: "M", decimals: 0 });
  expect(cell(currency, { ...defaultFilters, decimals: 1 }).decimals).toBe(1);
  expect(cell(eps, { ...defaultFilters, scale: "1000000000", decimals: 3 }))
    .toMatchObject({ value: 5.25, scale: "", decimals: 2 });
  expect(cell(shares)).toMatchObject({ value: 1.234, scale: "M", decimals: 0 });
  expect(cell(ratio)).toMatchObject({ value: 12.5, scale: "", decimals: 1 });
  expect(cell(ratio, { ...defaultFilters, decimals: -1 }).decimals).toBe(0);
});

it("defaults to ten fiscal years plus LTM or twelve quarters and retains earlier dates for the slider", () => {
  const statement = series("USD", {
    annual: Array.from({ length: 16 }, (_, index) => point(`${2010 + index}-12-31`, 1)),
    quarter: Array.from({ length: 5 }, (_, index) => ["03-31", "06-30", "09-30", "12-31"]
      .map(day => point(`${2021 + index}-${day}`, 1))).flat(),
    ltm: [point("2026-09-30", 1)],
  });
  const annual = periodColumns([statement], "annual");
  expect(annual).toHaveLength(17);
  expect(periodRange(annual, defaultFilters)).toEqual({ from: "2016-12-31", to: "2026-09-30" });
  expect(periodRange(annual, { ...defaultFilters, start: "2010-12-31" }).from).toBe("2010-12-31");
  const quarterly = periodColumns([statement], "quarter");
  expect(quarterly).toHaveLength(20);
  expect(periodRange(quarterly, { ...defaultFilters, cadence: "quarter" }))
    .toEqual({ from: "2023-03-31", to: "2025-12-31" });
});
