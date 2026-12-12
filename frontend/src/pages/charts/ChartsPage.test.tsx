// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, type ChartCatalog } from "../../api/client";
import ChartsPage from "./ChartsPage";

vi.mock("./ChartPreview", () => ({
  ChartPreview: ({ data }: { data: { categories: string[]; lines: unknown[] } }) =>
    <div role="img">{data.categories.join(", ")} · {data.lines.length} Series</div>,
}));

it("selects a series from the catalog and compares a second fiscal calendar", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient();
  cache.setQueryData(["chart-templates"], []);
  const templates = vi.spyOn(api, "chartTemplates").mockResolvedValue([]);
  for (const [ticker, end, fiscal_year_end] of [
    ["NFLX", "2025-03-31", "1231"], ["NVDA", "2025-01-26", "0126"],
  ]) {
    cache.setQueryData<ChartCatalog>(["chart-series", ticker], {
      ticker, fiscal_year_end, series: [{
        id: "financial:revenue:USD", kind: "financial", name: "Total Revenues", unit: "USD",
        points: { annual: [], ltm: [], quarter: [{
          end, calendar_quarter: "2025-Q1", value: 10, source: "SEC",
          derived: false, confirmed: null, reason: null, accessions: [], conversions: {},
        }] },
      }],
    });
  }
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={cache}>
      <MemoryRouter initialEntries={["/charts?ticker=NFLX"]}><ChartsPage /></MemoryRouter>
    </QueryClientProvider>));
    const metricInput = container.querySelector<HTMLInputElement>(".chart-search-box input")!;
    expect(metricInput.getAttribute("aria-label")).toBe("Search metrics, segments, & KPIs");
    await act(async () => metricInput.focus());
    await act(async () => container.querySelector<HTMLLIElement>('[aria-label="Available series"] [role="option"]')!.click());
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 1 Series");
    const ticker = container.querySelector<HTMLInputElement>('input[aria-label="Add companies"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(ticker, "NVDA");
      ticker.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => container.querySelector("form.chart-company-form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(container.textContent).toContain("Fiscal years differ");
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 2 Series");
    const legend = container.querySelector(".chart-series-legend")!;
    expect(legend.textContent).toContain("NFLX · Total Revenues");
    expect(legend.textContent).toContain("NVDA · Total Revenues");
    for (const name of ["Own axis", "Mean", "Stacked Bar"]) {
      expect(legend.querySelector(`[aria-label="${name} · NFLX · Total Revenues"]`)).not.toBeNull();
    }
    expect([...container.querySelectorAll("button")].some(button => button.textContent === "Download")).toBe(true);
    await act(async () => legend.querySelector<HTMLButtonElement>('[aria-label="Remove NFLX · Total Revenues"]')!.click());
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 1 Series");
  } finally {
    await act(async () => root.unmount());
    container.remove();
    cache.clear();
    templates.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("loads a database template onto another company and displays the missing name", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient();
  const id = "financial:revenue:USD";
  const template = {
    name: "Total Revenues und Streaming",
    setup: {
      tickers: ["NFLX"], cadence: "quarter" as const, start: "", end: "", title: "",
      selections: [
        { id, label: "Total Revenues", style: "bar" as const, transform: "value" as const, stack: false },
        { id: "region", label: "Streaming · UCAN", style: "bar" as const, transform: "value" as const, stack: true },
      ],
    },
  };
  cache.setQueryData(["chart-templates"], [template]);
  const templates = vi.spyOn(api, "chartTemplates").mockResolvedValue([template]);
  cache.setQueryData<ChartCatalog>(["chart-series", "AAPL"], {
    ticker: "AAPL", fiscal_year_end: "0926", series: [{
      id, kind: "financial", name: "Total Revenues", unit: "USD",
      points: { annual: [], ltm: [], quarter: [{
        end: "2025-03-29", calendar_quarter: "2025-Q1", value: 10, source: "SEC",
        derived: false, confirmed: null, reason: null, accessions: [], conversions: {},
      }] },
    }],
  });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={cache}>
      <MemoryRouter><ChartsPage /></MemoryRouter>
    </QueryClientProvider>));
    const controls = container.querySelector('[aria-labelledby="builder-templates"]')!;
    const select = controls.querySelector("select")!;
    const target = controls.querySelectorAll("input")[1];
    await act(async () => {
      select.value = template.name;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(target, "AAPL");
      target.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const button = Array.from(controls.querySelectorAll("button")).find(item => item.textContent?.includes("Apply to company"))!;
    await act(async () => button.click());
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 1 Series");
    expect(container.textContent).toContain("AAPL · Streaming · UCAN");
  } finally {
    await act(async () => root.unmount());
    container.remove();
    cache.clear();
    templates.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("suggests matching companies by name or ticker and shows the first-load hint while pending", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient();
  cache.setQueryData(["chart-templates"], []);
  const templates = vi.spyOn(api, "chartTemplates").mockResolvedValue([]);
  const search = vi.spyOn(api, "search").mockResolvedValue([
    { ticker: "NVDA", name: "NVIDIA Corporation", cik: "0001045810", exchange: "NASDAQ" },
    { ticker: "NFLX", name: "Netflix, Inc.", cik: "0001065280", exchange: "NASDAQ" },
  ]);
  const series = vi.spyOn(api, "chartSeries").mockImplementation(() => new Promise(() => {}));
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={cache}>
      <MemoryRouter initialEntries={["/charts"]}><ChartsPage /></MemoryRouter>
    </QueryClientProvider>));
    const input = container.querySelector<HTMLInputElement>('input[aria-label="Add companies"]')!;
    await act(async () => {
      input.focus();
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "nvid");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await vi.waitFor(() => expect(container.querySelector('[role="listbox"]')).not.toBeNull());
    const options = container.querySelectorAll<HTMLLIElement>('[role="option"]');
    expect(options).toHaveLength(2);
    expect(options[0].textContent).toContain("NVDA");
    expect(options[0].textContent).toContain("NVIDIA Corporation");
    await act(async () => options[0].click());
    expect(container.querySelector('[aria-label="Companies"]')?.textContent).toContain("NVDA");
    expect(container.textContent).toContain("first time loading this company's data");
  } finally {
    await act(async () => root.unmount());
    container.remove();
    cache.clear();
    templates.mockRestore();
    search.mockRestore();
    series.mockRestore();
    vi.unstubAllGlobals();
  }
});
