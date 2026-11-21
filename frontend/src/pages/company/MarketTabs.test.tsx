import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { fixtureApi } from "../../../fixtures/sec";
import { AnalystsTab, TargetRange } from "./AnalystsTab";
import { CompanyPage } from "./CompanyPage";
import { FilingsTab } from "./FilingsTab";

const fixture = fixtureApi(true);
const responses = (ticker: string, panel = "") =>
  fixture(new URL(`http://localhost/api/company/${ticker}${panel ? `/${panel}` : ""}`), "GET")[1];

function render(node: ReactNode, cache = new QueryClient()) {
  return renderToStaticMarkup(<QueryClientProvider client={cache}>{node}</QueryClientProvider>);
}

describe("Company market tabs", () => {
  it("positions the price on the same scale as the target range", () => {
    const html = render(<TargetRange targets={{ low: 100, mean: 140, high: 200, current: 150 }} />);
    expect(html).toContain('class="target-current" style="left:50%"');
    expect(html).toContain("Aktueller Kurs");
  });

  it("shows a dash for a bank without a price target", () => {
    const cache = new QueryClient();
    cache.setQueryData(["analysts", "NVDA"], responses("NVDA", "analysts"));
    const html = render(<AnalystsTab ticker="NVDA" />, cache);
    expect(html).toContain("Example Research");
    expect(html).toMatch(/Example Research<\/th><td>[^<]+<\/td><td>Hold<\/td><td>–<\/td>/);
  });

  it("links SEC filing originals", () => {
    const cache = new QueryClient();
    cache.setQueryData(["filings", "NBIS"], responses("NBIS", "filings"));
    const html = render(<FilingsTab ticker="NBIS" />, cache);
    expect(html).toContain('href="https://www.sec.gov/Archives/');
    expect(html).toContain("20-F");
  });

  it("keeps company navigation available when the analyst request fails", async () => {
    const cache = new QueryClient({ defaultOptions: { queries: { retry: false, retryOnMount: false } } });
    cache.setQueryData(["company", "NBIS"], responses("NBIS"));
    await cache.prefetchQuery({
      queryKey: ["analysts", "NBIS"], queryFn: async () => { throw new Error("Yahoo unavailable"); },
    });
    const html = render(<MemoryRouter initialEntries={["/company/NBIS/analysts"]}>
      <Routes><Route path="/company/:ticker/:tab" element={<CompanyPage />} /></Routes>
    </MemoryRouter>, cache);
    expect(html).toContain("Analystendaten sind derzeit nicht verfügbar");
    expect(html).toContain('href="/company/NBIS/news"');
    expect(html).toContain('href="/company/NBIS/filings"');
  });
});
