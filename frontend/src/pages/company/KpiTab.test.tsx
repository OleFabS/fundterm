import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { KpiValue } from "../../api/client";
import { fixtureApi } from "../../../fixtures/sec";
import { formatKpi, highlight, kpiGrid, statusSymbol } from "./kpiData";
import { KpiTab } from "./KpiTab";

const fixture = fixtureApi(true);
const responses = (ticker: string, panel = "") =>
  fixture(new URL(`http://localhost/api/company/${ticker}${panel ? `/${panel}` : ""}`), "GET")[1];

function render(node: ReactNode, cache = new QueryClient()) {
  return renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const value = (overrides: Partial<KpiValue>): KpiValue => ({
  name: "Revenue", period: "2026-Q3", value: 1, unit: "USD", status: "bestaetigt",
  document: "d", quote: "q", start_offset: 0, end_offset: 1, model: "m", prompt_version: "p",
  ...overrides,
});

describe("KPI grid", () => {
  it("pivots values into one column per quarter, oldest first", () => {
    const grid = kpiGrid(
      [{ name: "Revenue", unit: "USD" }],
      [value({ period: "2026-Q3" }), value({ period: "2026-Q2" })],
    );
    expect(grid.periods).toEqual(["2026-Q2", "2026-Q3"]);
  });

  it("keeps a KPI without values as an empty row, not as zero", () => {
    const grid = kpiGrid([{ name: "Trips", unit: "Anzahl" }], []);
    expect(grid.rows[0].cells.size).toBe(0);
  });

  it("formats percentages and basis points with their unit", () => {
    expect(formatKpi(value({ value: 0.575, unit: "%" }))).toBe("57,5 %");
    expect(formatKpi(value({
      value: 57.5, unit: "%", status: "unbestaetigt", prompt_version: "kpi-extract-3",
    }))).toBe("57,5 %");
    expect(formatKpi(value({
      value: 0.575, unit: "%", status: "unbestaetigt", prompt_version: "kpi-extract-4",
    }))).toBe("57,5 %");
    expect(formatKpi(value({ value: 250, unit: "bps" }))).toBe("250 bp");
    expect(formatKpi(value({ value: null, status: "nicht_berichtet" }))).toBe("–");
  });

  it("marks confirmed, unconfirmed and unreported differently", () => {
    expect(statusSymbol(value({}))).toBe("✓");
    expect(statusSymbol(value({ status: "unbestaetigt" }))).toBe("!");
    expect(statusSymbol(value({ status: "nicht_berichtet" }))).toBe("–");
  });

  it("cuts the source text at the stored offsets", () => {
    const parts = highlight("abc quote def", value({ start_offset: 4, end_offset: 9 }));
    expect(parts).toEqual({ before: "abc ", quote: "quote", after: " def" });
  });
});

describe("KPI tab", () => {
  it("shows model calls and the active filing and quarter", () => {
    const cache = new QueryClient();
    const view = responses("UBER", "kpis") as object;
    cache.setQueryData(["kpis", "UBER"], {
      ...view,
      job: {
        ticker: "UBER", state: "laeuft", done: 4, total: 10, errors: [],
        filing: { form: "8-K", accession: "0001543151-26-000001" }, period: "2026-Q3",
      },
    });
    const html = render(<KpiTab ticker="UBER" />, cache);
    expect(html).toContain("4 von 10 Modellaufrufen");
    expect(html).toContain("8-K 0001543151-26-000001");
    expect(html).toContain("2026-Q3");
  });

  it("explains setup when no model is configured", () => {
    const cache = new QueryClient();
    cache.setQueryData(["kpis", "NVDA"], responses("NVDA", "kpis"));
    const html = render(<KpiTab ticker="NVDA" />, cache);
    expect(html).toContain("Kein Sprachmodell eingerichtet");
    expect(html).toContain('href="/settings"');
  });

  it("shows confirmed and unconfirmed cells with their status", () => {
    const cache = new QueryClient();
    cache.setQueryData(["kpis", "UBER"], responses("UBER", "kpis"));
    const html = render(<KpiTab ticker="UBER" />, cache);
    expect(html).toContain("Gross Bookings");
    expect(html).toContain("kpi-value bestaetigt");
    expect(html).toContain("kpi-value unbestaetigt");
    expect(html).toContain("2026-Q3");
    expect(html).toContain("8 Quartale extrahieren");
  });

  it("offers the list proposal before anything is extracted", () => {
    const cache = new QueryClient();
    const view = responses("UBER", "kpis") as { entries: unknown[] };
    cache.setQueryData(["kpis", "UBER"], { ...(view as object), entries: [], values: [] });
    const html = render(<KpiTab ticker="UBER" />, cache);
    expect(html).toContain("Kennzahlen für UBER festlegen");
    expect(html).toContain("Liste vorschlagen");
    expect(html).not.toContain("8 Quartale extrahieren");
  });
});
