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

it("saves all 57 proposed KPIs before starting the first extraction", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const entries = Array.from({ length: 57 }, (_, index) => ({
    name: "Betriebskennzahl " + index, unit: "Anzahl",
  }));
  let view: KpiView = {
    ticker: "MELI", cik: "1099590", entries: [], values: [], job: null,
    llm_configured: true, llm_unavailable_reason: null,
  };
  vi.spyOn(api, "kpis").mockImplementation(async () => view);
  vi.spyOn(api, "proposeKpis").mockResolvedValue({
    entries, source: "model", reason: "Aus dem Ergebnisbericht.",
  });
  const save = vi.spyOn(api, "saveKpiList").mockImplementation(async () => {
    view = { ...view, entries };
    return { entries };
  });
  const start = vi.spyOn(api, "extractKpis").mockImplementation(async () => {
    expect(view.entries).toEqual(entries);
    return { ticker: "MELI", state: "fertig", done: 0, total: 0, errors: [], filing: null, period: null };
  });
  const cache = new QueryClient();
  const container = document.createElement("div");
  const root = createRoot(container);
  const button = (label: string) => Array.from(container.querySelectorAll("button"))
    .find(item => item.textContent?.trim() === label);

  try {
    await act(async () => {
      root.render(<QueryClientProvider client={cache}>
        <MemoryRouter><KpiTab ticker="MELI" /></MemoryRouter>
      </QueryClientProvider>);
    });
    await act(async () => { await vi.waitFor(() => expect(button("Liste vorschlagen")).toBeDefined()); });
    await act(async () => button("Liste vorschlagen")!.click());
    await act(async () => { await vi.waitFor(() => expect(container.querySelectorAll("input")).toHaveLength(114)); });
    await act(async () => button("Liste bestätigen")!.click());
    await vi.waitFor(() => {
      expect(save).toHaveBeenCalledWith("MELI", entries);
      expect(start).toHaveBeenCalledWith("MELI", { quarters: 8 });
    });
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});
