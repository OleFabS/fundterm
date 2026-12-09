// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { FinancialsTab } from "./FinancialsTab";

vi.mock("./RatiosTab", () => ({ RatioGroups: () => <p>Ratios table</p>, consensusPeriods: () => [] }));
vi.mock("./SegmentTable", () => ({ SegmentTables: () => <p>Segmenttabelle</p> }));
vi.mock("./KpiTab", () => ({ KpiTab: () => <button>Edit list</button> }));

it("opens all five sections inside Financials and keeps segment and KPI tools together", async () => {
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    const client = new QueryClient();
    client.setQueryData(["chart-series", "META"], { ticker: "META", series: [] });
    await act(async () => root.render(<QueryClientProvider client={client}>
      <FinancialsTab ticker="META" />
    </QueryClientProvider>));
    const tabs = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    expect(tabs.map(tab => tab.textContent)).toEqual(["Income Statement", "Balance Sheet", "Cash Flow", "Ratios", "Segments & KPIs"]);
    await act(async () => tabs[3].click());
    expect(container.textContent).toContain("Ratios table");
    await act(async () => tabs[4].click());
    expect(container.textContent).toContain("Segmenttabelle");
    expect(container.textContent).toContain("Edit list");
  } finally {
    await act(async () => root.unmount());
  }
});
