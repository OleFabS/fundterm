// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { api, type KpiView } from "../../api/client";
import { KpiTab } from "./KpiTab";

it("renders the KPI tab when a pending query resolves", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let resolveResponse!: (data: KpiView) => void;
  const response = new Promise<KpiView>(resolve => { resolveResponse = resolve; });
  const kpis = vi.spyOn(api, "kpis").mockReturnValue(response);
  const cache = new QueryClient();
  const container = document.createElement("div");
  const root = createRoot(container);

  try {
    await act(async () => {
      root.render(<QueryClientProvider client={cache}>
        <MemoryRouter><KpiTab ticker="NFLX" /></MemoryRouter>
      </QueryClientProvider>);
    });
    expect(container.querySelector('[role="status"]')?.textContent).toContain("KPIs werden geladen");
    expect(kpis).toHaveBeenCalledOnce();

    await act(async () => {
      resolveResponse({
        ticker: "NFLX", cik: "1065280", entries: [{ name: "Revenue", unit: "USD" }],
        values: [], job: null, llm_configured: true, llm_unavailable_reason: null,
      });
      await response;
    });

    await act(async () => {
      await vi.waitFor(() => expect(cache.getQueryData(["kpis", "NFLX"])).toBeDefined());
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    expect(container.querySelector('[aria-label="KPIs"] table')?.textContent).toContain("Revenue");
    expect(container.querySelector('[role="status"]')).toBeNull();
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    kpis.mockRestore();
    vi.unstubAllGlobals();
  }
});
