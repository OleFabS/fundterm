// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { api, type OwnershipData } from "../../api/client";
import { OwnershipTab } from "./OwnershipTab";

const sampleOwnership: OwnershipData = {
  ticker: "NFLX",
  insiders: [
    {
      date: "2026-11-15",
      filing_date: "2026-11-16",
      insider: "Jane Example",
      role: "CFO",
      code: "S",
      action: "Sale",
      acquired_disposed: "D",
      shares: 1000,
      price: 125.5,
      value: 125500,
      shares_after: 24000,
      accession: "0001065280-26-000123",
      url: "https://www.sec.gov/Archives/edgar/data/1065280/000106528026000123/form4.xml",
    },
  ],
  institutions: [
    {
      holder: "Vanguard Group Inc",
      shares: 38_000_000,
      date_reported: "2026-09-30",
      pct_held: 8.8,
      value: 3_800_000_000,
      pct_change: 1.2,
    },
  ],
  major_holders: {
    insiders_pct: 1.5,
    institutions_pct: 82.0,
    institutions_float_pct: 83.0,
    institutions_count: 3100,
  },
  events: {
    earnings_dates: ["2027-01-20"],
    eps_estimate: 5.42,
    revenue_estimate: 10_500_000_000,
    ex_dividend_date: "2026-12-18",
    dividend_date: null,
  },
  stale: false,
  warnings: [],
};

it("renders upcoming events, institutional holders, and Form 4 insider trades", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const spy = vi.spyOn(api, "ownership").mockResolvedValue(sampleOwnership);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(
        <QueryClientProvider client={cache}>
          <OwnershipTab ticker="NFLX" />
        </QueryClientProvider>,
      );
    });
    await act(async () => {
      await vi.waitFor(() => expect(container.textContent).toContain("Vanguard Group Inc"));
    });
    expect(container.textContent).toContain("Jane Example");
    expect(container.textContent).toContain("Sale");
    expect(container.textContent).toContain("$10.5B");
    expect(container.textContent).toContain("82%");
    expect(container.textContent).toContain("Institutional holders");
    expect(container.querySelectorAll(".summary-card").length).toBeGreaterThanOrEqual(7);
    const rowHeaders = Array.from(container.querySelectorAll('tbody th[scope="row"]')).map(el => el.textContent);
    expect(rowHeaders).toContain("Vanguard Group Inc");
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    spy.mockRestore();
    vi.unstubAllGlobals();
  }
});
