// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type ChartCatalog, type ChartPoint, type ChartSeries, type Financials } from "../../api/client";
import { FinancialsTab } from "./FinancialsTab";

const setOption = vi.hoisted(() => vi.fn());
vi.mock("../charts/chartOptions", async importOriginal => ({
  ...await importOriginal<typeof import("../charts/chartOptions")>(),
  init: () => ({ setOption, resize: vi.fn(), dispose: vi.fn() }),
}));

beforeEach(async () => {
  await import("../../components/charts/ChartWorkspace");
  setOption.mockClear();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
});

type Option = {
  series: {
    name: string; type: string; itemStyle: { color: string }; label: { show: boolean };
    data: { value: number }[]; yAxisIndex: number; markLine?: { data: { yAxis: number }[] };
  }[];
  yAxis: { position: string; inverse: boolean }[];
};

const chartOption = () => setOption.mock.lastCall?.[0] as Option;

async function click(container: HTMLElement, selector: string) {
  const button = container.querySelector<HTMLElement>(selector);
  expect(button, selector).not.toBeNull();
  await act(async () => button!.click());
}

function row(id: string, name: string, values: number[], unit = "USD", kind: ChartSeries["kind"] = "financial"): ChartSeries {
  const annual = values.map((value, index): ChartPoint => ({
    end: `${2021 + index}-12-31`, calendar_quarter: `${2021 + index}-Q4`, value,
    source: "SEC", derived: false, confirmed: null, reason: null, accessions: [],
    conversions: { margin: { value: value / (index + 1) / 10, unit: "%", source: "SEC",
      derived: false, confirmed: null, reason: null, accessions: [] } },
  }));
  return { id, kind, name, unit, points: { annual, quarter: [], ltm: [] } };
}

const catalog: ChartCatalog = {
  ticker: "META", fiscal_year_end: "1231",
  series: [
    row("financial:revenue:USD", "Umsatz", [1000, 2000, 4000]),
    row("financial:gross_profit:USD", "Bruttoergebnis", [600, 1400, 2400]),
    row("financial:operating_income:USD", "Operatives Ergebnis", [300, 800, 1400]),
    row("ratio:pe", "KGV", [12, 14, 16], "×", "ratio"),
  ],
};
catalog.series[0].points.annual[2].conversions.margin!.value = 100;
catalog.series[1].points.annual[2].conversions.margin!.value = 60;

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

async function withFinancials(run: (container: HTMLDivElement) => Promise<void>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["chart-series", "META"], catalog);
  vi.spyOn(api, "chartSeries").mockResolvedValue(catalog);
  const container = document.createElement("div");
  document.body.append(container);
  vi.spyOn(api, "ratios").mockResolvedValue({
    stale: false, rows: [], columns: [], current: {}, forward: {},
  } as unknown as Awaited<ReturnType<typeof api.ratios>>);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <FinancialsTab data={{ values: [] } as unknown as Financials} ticker="META" />
    </QueryClientProvider>));
    await run(container);
  } finally {
    await act(async () => root.unmount());
    client.clear();
    container.remove();
  }
}

it("shows same-period common size values and lets the user reverse the table columns", async () => {
  await withFinancials(async container => {
    const value = () => container.querySelectorAll("tbody tr")[1]?.querySelector("td summary")?.textContent;
    expect(value()).toBe("2.400");
    const common = container.querySelector<HTMLInputElement>('input[aria-label="Common Size"]');
    expect(common).not.toBeNull();
    await act(async () => common!.click());
    expect(value()).toBe("60 %");
    const reverse = container.querySelector<HTMLButtonElement>('button[aria-label="Spaltenreihenfolge umkehren"]')!;
    await act(async () => reverse.click());
    expect(value()).toBe("60 %");
    expect(container.querySelector("thead th:nth-child(2)")?.textContent).toContain("2021");
  });
});

it("builds three colored META bars from the table and hides the chart after the last removal", async () => {
  await withFinancials(async container => {
    expect(container.querySelector(".builder-chart")).toBeNull();
    const names = ["Umsatz", "Bruttoergebnis", "Operatives Ergebnis"];
    for (const name of names) await click(container, `input[aria-label="${name}"]`);
    const options = chartOption();
    expect(options.series.map(series => series.type)).toEqual(["bar", "bar", "bar"]);
    expect(options.series.map(series => series.data.map(point => point.value))).toEqual([
      [1000, 2000, 4000], [600, 1400, 2400], [300, 800, 1400],
    ]);
    expect(options.yAxis[0].position).toBe("right");
    expect(options.series.every(series => series.label.show)).toBe(true);
    for (const [index, name] of names.entries()) {
      const input = container.querySelector<HTMLInputElement>(`[role="tabpanel"] input[aria-label="${name}"]`)!;
      expect(input.style.accentColor).toBe(options.series[index].itemStyle.color);
    }
    for (const name of names.reverse()) await click(container, `[role="tabpanel"] input[aria-label="${name}"]`);
    expect(container.querySelector(".builder-chart")).toBeNull();
  });
});

it("mixes Kennzahlen and GuV, with an independent reversible ratio axis", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Umsatz"]');
    const ratios = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')].find(item => item.textContent === "Kennzahlen")!;
    await act(async () => ratios.click());
    await click(container, '[role="tabpanel"] input[aria-label="KGV"]');
    await click(container, '[aria-label="Eigene Achse für KGV"]');
    await click(container, '[aria-label="Werte umkehren für KGV"]');
    const options = chartOption();
    expect(options.series).toHaveLength(2);
    expect(options.series[1].yAxisIndex).not.toBe(options.series[0].yAxisIndex);
    expect(options.yAxis[options.series[1].yAxisIndex].inverse).toBe(true);
    expect(options.yAxis[options.series[0].yAxisIndex].inverse).toBe(false);
  });
});

it("updates the mean and legend statistics when the period changes", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Umsatz"]');
    await click(container, '[aria-label="Durchschnitt für Umsatz"]');
    expect(chartOption().series[0].markLine?.data[0].yAxis).toBeCloseTo(7000 / 3);
    const legend = () => container.querySelector(".chart-series-legend")?.textContent;
    expect(legend()).toContain("Gesamtveränderung: 300 %");
    expect(legend()).toContain("CAGR: 100 %");

    const range = container.querySelector<HTMLInputElement>('input[aria-label="Zeitraum Start"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(range, "1");
      range.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(chartOption().series[0].markLine?.data[0].yAxis).toBe(3000);
    expect(legend()).toContain("Gesamtveränderung: 100 %");
    expect(legend()).toContain("CAGR: 100 %");
  });
});

it("orders the chart and its legend when selected rows are dragged", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Umsatz"]');
    await click(container, '[role="tabpanel"] input[aria-label="Bruttoergebnis"]');
    const grips = container.querySelectorAll(".chart-row-grip");
    const rows = container.querySelectorAll(".chart-selected-table tbody tr");
    const transfer = new Map<string, string>();
    const dataTransfer = { setData: transfer.set.bind(transfer), getData: transfer.get.bind(transfer) };
    await act(async () => {
      const start = new Event("dragstart", { bubbles: true });
      Object.defineProperty(start, "dataTransfer", { value: dataTransfer });
      grips[0].dispatchEvent(start);
      const drop = new Event("drop", { bubbles: true, cancelable: true });
      Object.defineProperty(drop, "dataTransfer", { value: dataTransfer });
      rows[1].dispatchEvent(drop);
    });
    expect(chartOption().series.map(series => series.name)).toEqual(["Bruttoergebnis", "Umsatz"]);
    expect([...container.querySelectorAll(".chart-series-name")].map(node => node.textContent)).toEqual(["Bruttoergebnis", "Umsatz"]);
  });
});
