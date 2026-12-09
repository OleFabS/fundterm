import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { SegmentValue, Segments } from "../../api/client";
import { SegmentTables } from "./SegmentTable";

const value: SegmentValue = {
  metric: "operating_income", statement: "income", period: "annual", fiscal_year: 2026,
  fiscal_quarter: null, fiscal_year_end: "2026-01-25", start: "2025-01-27", end: "2026-01-25",
  filed: "2026-02-25", namespace: "us-gaap", tag: "us-gaap:OperatingIncomeLoss",
  unit: "USD", value: 10, source: "SEC", accessions: ["0001045810-26-000021"],
  derived: false, derivation: null, axis: "us-gaap:StatementBusinessSegmentsAxis",
  member: "nvda:HyperscaleMember", fixed_axis: null, fixed_member: null,
};

describe("SEC segment tables", () => {
  it("shows the SEC breakdown notice with its fiscal periods", () => {
    const cache = new QueryClient();
    const warning = "Die Firma berichtet für Q2 2026 und FY 2026 keine vollständige Aufteilung.";
    cache.setQueryData<Segments>(["segments", "EXAMPLE"], {
      stale: false, fetched_at: 0,
      blocks: [{
        tag: value.tag, axis: value.axis!, fixed_axis: null, fixed_member: null,
        title: "Total Revenues nach Produkt/Plattform", warning, mismatches: [],
        rows: [{ member: value.member, parent: null, label: "Example", values: [value] }],
        total: { member: null, label: "Konzern gesamt", values: [] },
      }],
    });
    const html = renderToStaticMarkup(
      <QueryClientProvider client={cache}><SegmentTables ticker="EXAMPLE" cik="0000000001" /></QueryClientProvider>,
    );
    expect(html).toContain(`<p class="notice">${warning}</p>`);
  });

  it("renders nested rows, source facts and the reconciliation formula", () => {
    const cache = new QueryClient();
    cache.setQueryData<Segments>(["segments", "NVDA"], {
      stale: false, fetched_at: 0,
      blocks: [{
        tag: "us-gaap:Revenues", axis: value.axis!, fixed_axis: null, fixed_member: null,
        title: "Operating Profit nach Segment", warning: null, mismatches: [],
        rows: [
          { member: "nvda:DataCenterMember", parent: null, label: "Data Center", values: [] },
          { member: "nvda:HyperscaleMember", parent: "nvda:DataCenterMember", label: "Hyperscale", values: [value] },
          {
            member: "reconciliation", parent: null, label: "Überleitung",
            values: [{
              ...value, value: -2, member: null, axis: null, derived: true,
              derivation: {
                operation: "subtract", formula: "Konzernwert − Segmentsumme", periods: [], tags: [],
              },
            }],
          },
        ],
        total: { member: null, label: "Konzern gesamt", values: [value] },
      }],
    });
    const html = renderToStaticMarkup(
      <QueryClientProvider client={cache}><SegmentTables ticker="NVDA" cik="0001045810" /></QueryClientProvider>,
    );
    expect(html).toContain('style="padding-inline-start:32px"');
    expect(html).toContain("us-gaap:OperatingIncomeLoss");
    expect(html).toContain("Member: nvda:HyperscaleMember");
    expect(html).toContain("0001045810-26-000021-index.html");
    expect(html).toContain("Konzernwert − Segmentsumme");
    expect(html).toContain("†");
  });

  it("does not display an annual column with only a consolidated value", () => {
    const cache = new QueryClient();
    cache.setQueryData<Segments>(["segments", "UBER"], {
      stale: false, fetched_at: 0,
      blocks: [{
        tag: value.tag, axis: value.axis!, fixed_axis: null, fixed_member: null,
        title: "Operating Profit nach Segment", warning: null, mismatches: [],
        rows: [{ member: "mobility", parent: null, label: "Mobility", values: [
          { ...value, period: "quarter", fiscal_quarter: 1 },
        ] }],
        total: { member: null, label: "Konzern gesamt", values: [value] },
      }],
    });
    const html = renderToStaticMarkup(
      <QueryClientProvider client={cache}><SegmentTables ticker="UBER" cik="0001543151" /></QueryClientProvider>,
    );
    expect(html).toContain("No values available for this period.");
    expect(html).not.toContain("<table>");
  });
});
