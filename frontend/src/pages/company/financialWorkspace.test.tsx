// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type ChartCatalog, type ChartPoint, type ChartSeries } from "../../api/client";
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
  xAxis: { data: string[] };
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

function currencyRow(id: string, name: string, millions: number[]) {
  const series = row(id, name, millions);
  for (const point of series.points.annual) point.value! *= 1_000_000;
  return series;
}

const catalog: ChartCatalog = {
  ticker: "META", fiscal_year_end: "1231",
  series: [
    currencyRow("financial:revenue:USD", "Total Revenues", [1000, 2000, 4000]),
    currencyRow("financial:gross_profit:USD", "Gross Profit", [600, 1400, 2400]),
    currencyRow("financial:operating_income:USD", "Operatives Ergebnis", [300, 800, 1400]),
    row("ratio:pe", "KGV", [12, 14, 16], "×", "ratio"),
  ],
};
catalog.series[0].points.annual[2].conversions.margin!.value = 100;
catalog.series[1].points.annual[2].conversions.margin!.value = 60;

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

async function withFinancials(run: (container: HTMLDivElement) => Promise<void>, fixture = catalog) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["chart-series", "META"], fixture);
  vi.spyOn(api, "chartSeries").mockResolvedValue(fixture);
  const container = document.createElement("div");
  document.body.append(container);
  vi.spyOn(api, "ratios").mockResolvedValue({
    stale: false, rows: [], columns: [], current: {}, forward: {},
  } as unknown as Awaited<ReturnType<typeof api.ratios>>);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <FinancialsTab ticker="META" />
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
    expect(value()).toBe("2,400");
    const common = container.querySelector<HTMLInputElement>('input[aria-label="Common Size"]');
    expect(common).not.toBeNull();
    await act(async () => common!.click());
    expect(value()).toBe("60.0%");
    const reverse = container.querySelector<HTMLButtonElement>('button[aria-label="Reverse column order"]')!;
    await act(async () => reverse.click());
    expect(value()).toBe("60.0%");
    expect(container.querySelector("thead th:nth-child(2)")?.textContent).toBe("Dec '21");
  });
});

it("builds three colored META bars from the table and hides the chart after the last removal", async () => {
  await withFinancials(async container => {
    expect(container.querySelector(".builder-chart")).toBeNull();
    const names = ["Total Revenues", "Gross Profit", "Operatives Ergebnis"];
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

it("mixes Ratios and Income Statement, with an independent reversible ratio axis", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Total Revenues"]');
    const ratios = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')].find(item => item.textContent === "Ratios")!;
    await act(async () => ratios.click());
    await click(container, '[role="tabpanel"] input[aria-label="KGV"]');
    await click(container, '[aria-label="Own axis · KGV"]');
    await click(container, '[aria-label="Invert values · KGV"]');
    const options = chartOption();
    expect(options.series).toHaveLength(2);
    expect(options.series[1].yAxisIndex).not.toBe(options.series[0].yAxisIndex);
    expect(options.yAxis[options.series[1].yAxisIndex].inverse).toBe(true);
    expect(options.yAxis[options.series[0].yAxisIndex].inverse).toBe(false);
  });
});

it("updates the mean and legend statistics when the period changes", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Total Revenues"]');
    await click(container, '[aria-label="Mean · Total Revenues"]');
    expect(chartOption().series[0].markLine?.data[0].yAxis).toBeCloseTo(7000 / 3);
    const legend = () => container.querySelector(".chart-series-legend")?.textContent;
    expect(legend()).toContain("Total Change: 300%");
    expect(legend()).toContain("CAGR: 100%");

    const range = container.querySelector<HTMLInputElement>('input[aria-label="Start of date range"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(range, "1");
      range.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(chartOption().series[0].markLine?.data[0].yAxis).toBe(3000);
    expect(legend()).toContain("Total Change: 100%");
    expect(legend()).toContain("CAGR: 100%");
  });
});

it("orders the chart and its legend when selected rows are dragged", async () => {
  await withFinancials(async container => {
    await click(container, '[role="tabpanel"] input[aria-label="Total Revenues"]');
    await click(container, '[role="tabpanel"] input[aria-label="Gross Profit"]');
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
    expect(chartOption().series.map(series => series.name)).toEqual(["Gross Profit", "Total Revenues"]);
    expect([...container.querySelectorAll(".chart-series-name")].map(node => node.textContent)).toEqual(["Gross Profit", "Total Revenues"]);
  });
});

it("opens statement rows expanded and supports all-row and per-row toggles", async () => {
  const rd = { ...currencyRow("financial:research_and_development:USD", "Forschung und Entwicklung", [8, 9]),
    order: 2, parent: "financial:operating_expenses:USD" };
  const costs = { ...row("financial:operating_expenses:USD", "Betriebliche Aufwendungen gesamt", [16, 20]),
    order: 3, total: true };
  const revenue = { ...catalog.series[0], order: 1 };
  const empty = { ...row("financial:dividend_per_share:USD", "Dividende je Aktie", []), order: 4 };
  const history = { ...row("financial:other_income:USD", "Sonstiges Ergebnis", [5]), order: 5 };
  await withFinancials(async container => {
    const labels = () => [...container.querySelectorAll('[role="tabpanel"] tbody input')]
      .map(input => input.getAttribute("aria-label"));
    const collapseAll = () => [...container.querySelectorAll<HTMLButtonElement>(".financial-tabs-row button")]
      .find(button => /^(?:Collapse|Expand) all$/.test(button.textContent ?? ""))!;
    const expected = ["Total Revenues", costs.name, rd.name, history.name];
    expect(labels()).toEqual(expected);
    expect(collapseAll().textContent).toBe("Collapse all");
    expect(Array.from(container.querySelectorAll(".financial-total")).map(item => item.textContent).join(" ")).toContain(costs.name);
    await act(async () => collapseAll().click());
    expect(labels()).toEqual(["Total Revenues", costs.name, history.name]);
    expect(collapseAll().textContent).toBe("Expand all");
    await act(async () => collapseAll().click());
    expect(labels()).toEqual(expected);
    await click(container, `button[aria-label="Subitems of ${costs.name}"]`);
    expect(labels()).toEqual(["Total Revenues", costs.name, history.name]);
    await click(container, `button[aria-label="Subitems of ${costs.name}"]`);
    expect(labels()).toEqual(expected);
    await click(container, `[role="tabpanel"] input[aria-label="${rd.name}"]`);
    expect(chartOption().series[0].data.map(point => point.value).filter(value => value != null)).toEqual([8, 9]);
    const range = container.querySelector<HTMLInputElement>('input[aria-label="Start of date range"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(range, "1");
      range.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(labels()).toEqual(["Total Revenues", costs.name, rd.name]);
    await click(container, '[role="tabpanel"] input[aria-label="Forschung und Entwicklung"]');
    const search = container.querySelector<HTMLInputElement>('input[type="search"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(search, "Forschung");
      search.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await click(container, '[aria-label="Search results"] button');
    expect(chartOption().series[0].name).toContain(rd.name);

    const createObjectURL = vi.fn((_blob: Blob) => "blob:statement");
    vi.stubGlobal("URL", class extends window.URL {
      static createObjectURL = createObjectURL;
      static revokeObjectURL = vi.fn();
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await act(async () => {
      [...container.querySelectorAll("button")].find(button => button.textContent === "CSV")!.click();
    });
    const blob = createObjectURL.mock.lastCall?.[0] as unknown as Blob;
    const csv = await new Promise<string>(resolve => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob);
    });
    expect(csv).toContain(rd.name);
    expect(csv).not.toContain(history.name);
  }, { ...catalog, series: [costs, history, empty, rd, revenue] });
});

it("shows the common unit in the header and keeps exceptions beside their row names", async () => {
  const eps = row("financial:eps_basic:USD/shares", "EPS", [1.25], "USD/shares");
  const shares = row("financial:basic_shares:shares", "Aktienzahl", [2_521_000_000], "shares");
  await withFinancials(async container => {
    const panel = container.querySelector('[role="tabpanel"]')!;
    expect(panel.querySelector("thead th")?.textContent).toBe("Income Statement · M USD");
    const cells = [...panel.querySelectorAll("tbody th")];
    expect(cells.find(cell => cell.textContent === "Total Revenues")).toBeDefined();
    expect(cells.find(cell => cell.textContent?.includes("EPS"))?.textContent).toContain("USD/shares");
    const count = cells.find(cell => cell.textContent?.includes("Aktienzahl"))!;
    expect(count.textContent).toContain("M shares");
    expect(count.parentElement?.textContent).toContain("2,521");
  }, { ...catalog, series: [...catalog.series, eps, shares] });
});

it("plots each trading close by default and switches a valuation series to period values", async () => {
  const ratio = { ...catalog.series[3], daily: true, section: "Trailing Valuation" };
  const last = ratio.points.annual.at(-1)!;
  const daily = [1, 2, 3].map(day => ({ ...last, end: `2023-01-0${day}`, value: 20 + day }));
  const request = vi.spyOn(api, "chartDaily").mockResolvedValue({ points: daily });
  await withFinancials(async container => {
    const tab = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')]
      .find(button => button.textContent === "Ratios")!;
    await act(async () => tab.click());
    expect(container.querySelector('[role="tabpanel"] summary')?.textContent).toBe("Trailing Valuation");
    await click(container, '[role="tabpanel"] input[aria-label="KGV"]');
    await vi.waitFor(() => {
      expect(chartOption().series[0].type).toBe("line");
      expect(chartOption().series[0].data.map(point => point.value)).toEqual([21, 22, 23]);
    });
    expect(request).toHaveBeenCalled();
    await click(container, '[aria-label="Period values · KGV"]');
    expect(chartOption().series[0].data.map(point => point.value)).toEqual([12, 14, 16]);
    expect(chartOption().series[0].label?.show).toBe(true);
  }, { ...catalog, series: [...catalog.series.slice(0, 3), ratio] });
});

it("shows only loading while daily values are pending and shows empty after a successful empty response", async () => {
  const ratio = { ...catalog.series[3], daily: true, section: "Trailing Valuation" };
  let resolve!: (result: { points: ChartPoint[] }) => void;
  vi.spyOn(api, "chartDaily").mockReturnValue(new Promise(done => { resolve = done; }));
  await withFinancials(async container => {
    const tab = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')]
      .find(button => button.textContent === "Ratios")!;
    await act(async () => tab.click());
    await click(container, '[role="tabpanel"] input[aria-label="KGV"]');
    expect(container.textContent).toContain("Loading daily values…");
    expect(container.textContent).not.toContain("No visible values in the selected date range.");
    expect(container.querySelector(".chart-series-legend")?.textContent).toContain("KGV (Daily) (×)");

    await act(async () => resolve({ points: [] }));
    await vi.waitFor(() => {
      expect(container.textContent).not.toContain("Loading daily values…");
      expect(container.textContent).toContain("No visible values in the selected date range.");
    });
  }, { ...catalog, series: [...catalog.series.slice(0, 3), ratio] });
});

it("renders analyst estimate columns with (E) suffix, styles estimate bars, and toggles visibility", async () => {
  const revenue = catalog.series[0];
  const withEstimates: ChartCatalog = {
    ...catalog,
    series: [
      {
        ...revenue,
        points: {
          ...revenue.points,
          annual: [
            ...revenue.points.annual,
            {
              end: "2025-12-31", calendar_quarter: "2025-Q4", value: 180e6, source: "Yahoo · earningsTrend",
              derived: false, confirmed: null, reason: null, accessions: [], conversions: {},
              estimate: true, analysts: 24, estimate_low: 170e6, estimate_high: 190e6, observed: "2025-05-01",
            },
          ],
        },
      },
      ...catalog.series.slice(1),
    ],
  };
  await withFinancials(async container => {
    const headers = () => [...container.querySelectorAll("thead th")].map(th => th.textContent);
    expect(headers()).toContain("Dec '25 (E)");
    expect(container.querySelector("thead th.financial-estimate-col")?.textContent).toBe("Dec '25 (E)");

    await click(container, `input[aria-label="${revenue.name}"]`);
    const option = chartOption();
    expect(option.xAxis.data.at(-1)).toBe("Dec '25 (E)");
    expect(option.series[0].data.at(-1)?.value).toBe(180);

    await click(container, 'input[aria-label="Estimates"]');
    expect(headers()).not.toContain("Dec '25 (E)");
    expect(chartOption().xAxis.data).not.toContain("Dec '25 (E)");
  }, withEstimates);
});
