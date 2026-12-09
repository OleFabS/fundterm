import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { ChartPoint, ChartSeries, RatioCellData, RatioDefinition } from "../../api/client";
import { RatioGroups, RatioOverview, consensusPeriods } from "./RatiosTab";
import { defaultFilters } from "../../components/financials/workspaceData";

const pe: RatioDefinition = {
  key: "pe", name: "KGV", group: "Bewertung", unit: "×", formula: "Price geteilt durch EPS",
};
const forward: RatioDefinition = {
  ...pe, key: "forward_pe", name: "Forward-KGV", group: "Forward",
};
const point: RatioCellData = {
  end: "2026-02-03", basis_end: "2025-12-31", value: 30, reason: null, derived: true,
  inputs: [{
    name: "EPS-Consensus", value: 4, unit: "USD", source: "Yahoo",
    components: [{ value: 4, unit: "USD", source: "Yahoo", end: "2025-12-31", weight: .25, analysts: 12 }],
  }],
};

it("renders separate consensus columns with their estimate provenance", () => {
  const observation: ChartPoint = {
    ...point, calendar_quarter: "2026-Q1", accessions: [], conversions: {},
    confirmed: null, source: "Yahoo",
  };
  const series: ChartSeries = {
    id: "ratio:forward_pe", name: "Forward P/E", kind: "ratio", unit: "×",
    section: "Forward Valuation", observation: true,
    points: { annual: [], quarter: [], ltm: [] },
    consensus: {
      current_fy: { ...observation, fiscal_end: "2025-12-31" },
      next_fy: { ...observation, fiscal_end: "2026-12-31" },
      ntm: { ...observation, fiscal_end: null },
    },
  };
  const html = renderToStaticMarkup(<RatioGroups rows={[series]}
    forwardColumns={consensusPeriods([series], "annual")}
    tableProps={{ columns: [], filters: defaultFilters, selected: [], colors: new Map(),
      toggle: () => undefined, cik: "" }}
  />);
  for (const text of [
    "Forward Valuation", "Current FY · 2025", "Next FY · 2026", "NTM",
    "Dec 31, 2025", "25%", "12 analysts", "Yahoo",
  ]) {
    expect(html).toContain(text);
  }
});

it("shows the overview valuation values and current consensus PEG", () => {
  const cache = new QueryClient();
  const ev = { ...pe, key: "ev_ebitda", name: "EV/EBITDA" };
  const fcf = { ...pe, key: "fcf_yield", name: "FCF-Rendite" };
  const peg = { ...forward, key: "peg", name: "PEG" };
  cache.setQueryData(["ratio-overview", "EXAMPLE"], {
    rows: [pe, forward, ev, fcf, peg],
    current: { pe: point, forward_pe: point, ev_ebitda: point, fcf_yield: point, peg: point },
  });
  const html = renderToStaticMarkup(<QueryClientProvider client={cache}>
    <RatioOverview ticker="EXAMPLE" />
  </QueryClientProvider>);
  expect(html).toContain(">LTM through Dec 31, 2025</small>");
  for (const name of ["KGV", "Forward-KGV", "EV/EBITDA", "FCF-Rendite", "PEG"]) {
    expect(html).toContain(name);
  }
});
