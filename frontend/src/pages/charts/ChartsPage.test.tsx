// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import type { ChartCatalog } from "../../api/client";
import ChartsPage from "./ChartsPage";

vi.mock("./ChartPreview", () => ({
  ChartPreview: ({ data }: { data: { categories: string[]; lines: unknown[] } }) =>
    <div role="img">{data.categories.join(", ")} · {data.lines.length} Reihen</div>,
}));

it("selects a series from the catalog and compares a second fiscal calendar", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient();
  for (const [ticker, end, fiscal_year_end] of [
    ["NFLX", "2025-03-31", "1231"], ["NVDA", "2025-01-26", "0126"],
  ]) {
    cache.setQueryData<ChartCatalog>(["chart-series", ticker], {
      ticker, fiscal_year_end, series: [{
        id: "financial:revenue:USD", kind: "financial", name: "Umsatz", unit: "USD",
        points: { annual: [], ltm: [], quarter: [{
          end, calendar_quarter: "2025-Q1", value: 10, source: "SEC",
          derived: false, confirmed: null, reason: null, accessions: [], conversions: {},
        }] },
      }],
    });
  }
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={cache}>
      <MemoryRouter initialEntries={["/charts?ticker=NFLX"]}><ChartsPage /></MemoryRouter>
    </QueryClientProvider>));
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Verfügbare Reihen"] button')!.click());
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 1 Reihen");
    const ticker = container.querySelector<HTMLInputElement>('input[placeholder="z. B. NFLX"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(ticker, "NVDA");
      ticker.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })));
    expect(container.textContent).toContain("Abweichende Geschäftsjahre");
    expect(container.querySelector('[role="img"]')?.textContent).toContain("2025-Q1 · 2 Reihen");
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    vi.unstubAllGlobals();
  }
});
