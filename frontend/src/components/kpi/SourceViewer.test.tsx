// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { api, type KpiValue } from "../../api/client";
import { FilingEvidencePanel, SourceViewer } from "./SourceViewer";

const sampleKpi: KpiValue = {
  name: "Paid Memberships",
  period: "Q3 2026",
  value: 282.7,
  unit: "M",
  status: "bestaetigt",
  document: "0001065280-26-000010",
  quote: "282.7 million",
  start_offset: 20,
  end_offset: 33,
  model: "test",
  prompt_version: "kpi-extract-10",
};

it("renders sandboxed original filing iframe and toggles to verified text", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(
        <SourceViewer
          text="Memberships reached 282.7 million in Q3."
          value={sampleKpi}
          excerptHtml="<html><body><mark class='fundterm-highlight'>282.7 million</mark></body></html>"
          url="https://www.sec.gov/Archives/edgar/data/1065280/example.htm"
          matched={true}
          onClose={() => {}}
        />,
      );
    });
    const iframe = container.querySelector<HTMLIFrameElement>("iframe.source-frame");
    expect(iframe).not.toBeNull();
    expect(iframe?.getAttribute("sandbox")).toBe("");
    expect(iframe?.getAttribute("srcdoc")).toContain("fundterm-highlight");
    expect(container.querySelector("a")?.getAttribute("href")).toContain("sec.gov");

    await act(async () => {
      [...container.querySelectorAll("button")].find(b => b.textContent === "Verified text")!.click();
    });
    expect(container.querySelector("iframe.source-frame")).toBeNull();
    expect(container.querySelector("mark")?.textContent).toBe("282.7 million");
  } finally {
    await act(async () => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("loads filing evidence in FilingEvidencePanel inside a sandboxed iframe", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const spy = vi.spyOn(api, "evidence").mockResolvedValue({
    accession: "0001065280-26-000010",
    url: "https://www.sec.gov/Archives/edgar/data/1065280/example.htm",
    matched: true,
    match_kind: "ixbrl_tag",
    excerpt_html: "<html><body><table><tr><td class='fundterm-highlight'>45,183</td></tr></table></body></html>",
    text: null,
  });
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(
        <QueryClientProvider client={cache}>
          <FilingEvidencePanel
            ticker="NFLX"
            target={{
              accession: "0001065280-26-000010",
              label: "Revenue",
              period: "2025-12-31",
              tag: "us-gaap:Revenues",
              value: 45183000000,
            }}
            onClose={() => {}}
          />
        </QueryClientProvider>,
      );
    });
    await act(async () => {
      await vi.waitFor(() => expect(container.querySelector("iframe.source-frame")).not.toBeNull());
    });
    expect(spy).toHaveBeenCalled();
    expect(container.querySelector("iframe.source-frame")?.getAttribute("sandbox")).toBe("");
    expect(container.querySelector("iframe.source-frame")?.getAttribute("srcdoc")).toContain("45,183");
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    spy.mockRestore();
    vi.unstubAllGlobals();
  }
});
