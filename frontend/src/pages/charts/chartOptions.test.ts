import { expect, it } from "vitest";
import { defaultDisplay } from "../../components/charts/seriesDisplay";
import type { ChartData, ChartLine, PlottedPoint } from "./chartData";
import { chartOptions } from "./chartOptions";

function point(value: number, overrides: Partial<PlottedPoint> = {}): PlottedPoint {
  return { value, end: "2026-09-30", source: "SEC", derived: false, confirmed: null, reason: null,
    accessions: [], ...overrides };
}

function options(lines: ChartLine[], width: number) {
  const categories = [...Array.from({ length: 10 }, (_, index) => `FY ${2016 + index}`), "LTM"];
  const data: ChartData = {
    categories, periodEnds: categories, latestPeriodIndex: 10, lines, units: ["USD"],
    missing: [], skipped: [], unavailable: [], fiscalMismatch: false,
  };
  return chartOptions(data, "Test", { width });
}

const line = (id: string, value: PlottedPoint, color = "#407f20"): ChartLine => ({
  id, name: id, unit: "USD", scale: "M", decimals: 0, style: "bar",
  points: Array.from({ length: 11 }, () => value),
  display: defaultDisplay(color),
});

it("fills derived and LTM bars and reserves dashed outlines for unconfirmed points", () => {
  const chart = options([
    line("Revenue", point(241_605, { derived: true })),
    line("KPI", point(18, { confirmed: false })),
  ], 1080);
  expect(chart.series[0].data[0].itemStyle).toMatchObject({ color: "#407f20", borderType: "solid" });
  expect(chart.series[0].data[10].itemStyle?.color).toBe("#407f20");
  expect(chart.series[1].data[0].itemStyle?.borderType).toBe("dashed");
  expect(chart.tooltip.formatter([{ dataIndex: 10 }])).toContain("241,605 †");
});

it("labels all three grouped series when they fit and shrinks labels in narrower slots", () => {
  const lines = [
    line("Revenue", point(241_605)),
    line("Gross profit", point(195_782)),
    line("Operating income", point(79_380)),
  ];
  const wide = options(lines, 1080);
  const label = (chart: ReturnType<typeof options>, index: number, value: number) =>
    chart.series[index].label.formatter({ value, dataIndex: 10 });
  expect(label(wide, 0, 241_605)).toContain("241,605");
  expect(label(wide, 1, 195_782)).toContain("195,782");
  expect(label(wide, 2, 79_380)).toContain("79,380");
  const narrow = options(lines, 860);
  expect(label(narrow, 1, 195_782)).toContain("{small|");
});

it("places compact daily labels at calendar boundaries and keeps full dates in tooltips", () => {
  const days = ["2017-01-03", "2017-01-04", "2017-12-29", "2018-01-02", "2018-01-03"];
  const series: ChartLine = {
    ...line("P/E", point(22)), style: "line", cadence: "daily",
    points: days.map(end => point(22, { end })),
  };
  const chart = chartOptions({
    categories: days, periodEnds: days, lines: [series], units: ["×"],
    missing: [], skipped: [], unavailable: [], fiscalMismatch: false,
  }, "Test", { width: 240 });
  expect(days.filter((_, index) => {
    const interval = chart.xAxis.axisLabel.interval;
    return typeof interval === "function" && interval(index);
  })).toEqual(["2017-01-03", "2018-01-02"]);
  expect(chart.xAxis.axisLabel.formatter(days[3], 3)).toBe("Jan '18");
  expect(chart.tooltip.formatter([{ dataIndex: 3 }])).toContain("Jan 2, 2018");
});
