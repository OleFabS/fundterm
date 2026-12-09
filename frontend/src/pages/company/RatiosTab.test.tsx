import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { RatioCellData, RatioDefinition } from "../../api/client";
import { RatioOverview, RatiosTab } from "./RatiosTab";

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

const ratios = {
  columns: ["2025-12-31"],
  rows: [
    { ...pe, cells: [{ ...point, value: null, reason: "negativer Gewinn" }] },
    { ...forward, cells: [] },
  ],
  current: { pe: point, forward_pe: point },
  forward: { forward_pe: [point] },
};

it("renders period controls, group labels and estimates with their provenance", () => {
  const cache = new QueryClient();
  cache.setQueryData(["ratios", "EXAMPLE", "annual"], ratios);
  const html = renderToStaticMarkup(<QueryClientProvider client={cache}>
    <RatiosTab ticker="EXAMPLE" />
  </QueryClientProvider>);
  for (const text of [
    "Annual", "Quarterly", "LTM", "Bewertung", "negativer Gewinn",
    "Price geteilt durch EPS", "Dec 31, 2025", "25", "12 analysts", "Yahoo",
  ]) {
    expect(html).toContain(text);
  }
});

it("shows the requested four overview values together", () => {
  const cache = new QueryClient();
  const ev = { ...pe, key: "ev_ebitda", name: "EV/EBITDA" };
  const fcf = { ...pe, key: "fcf_yield", name: "FCF-Rendite" };
  cache.setQueryData(["ratio-overview", "EXAMPLE"], {
    rows: [pe, forward, ev, fcf],
    current: { pe: point, forward_pe: point, ev_ebitda: point, fcf_yield: point },
  });
  const html = renderToStaticMarkup(<QueryClientProvider client={cache}>
    <RatioOverview ticker="EXAMPLE" />
  </QueryClientProvider>);
  expect(html).toContain(">LTM through Dec 31, 2025</small>");
  for (const name of ["KGV", "Forward-KGV", "EV/EBITDA", "FCF-Rendite"]) {
    expect(html).toContain(name);
  }
});
