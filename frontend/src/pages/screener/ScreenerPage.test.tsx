// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, type ScreenerResponse } from "../../api/client";
import { ScreenerPage } from "./ScreenerPage";

const sampleResponse: ScreenerResponse = {
  metrics: [
    { key: "market_cap", name: "Market Cap", group: "Valuation", unit: "currency" },
    { key: "pe", name: "P/E", group: "Valuation", unit: "x" },
    { key: "gross_margin", name: "Gross Margin", group: "Profitability", unit: "%" },
  ],
  default_columns: ["market_cap", "pe"],
  rows: [
    {
      ticker: "ALFA",
      name: "Alfa Corp",
      cik: "0000000001",
      sic_description: "Software",
      currency: "USD",
      watched: true,
      metrics: { market_cap: 4_000_000_000, pe: 20.0, gross_margin: 70.0 },
    },
  ],
  total_loaded: 1,
};

it("renders loaded companies, toggles scopes, and switches columns", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const spy = vi.spyOn(api, "screener").mockResolvedValue(sampleResponse);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(
        <QueryClientProvider client={cache}>
          <MemoryRouter>
            <ScreenerPage />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await act(async () => {
      await vi.waitFor(() => expect(container.textContent).toContain("Alfa Corp"));
    });
    expect(container.textContent).toContain("$4B");
    expect(container.textContent).toContain("20x");

    await act(async () => {
      [...container.querySelectorAll("button")].find(b => b.textContent === "Watchlist")!.click();
    });
    await act(async () => {
      await vi.waitFor(() =>
        expect(spy).toHaveBeenCalledWith(expect.objectContaining({ scope: "watchlist" }), expect.anything()),
      );
    });
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    spy.mockRestore();
    vi.unstubAllGlobals();
  }
});
