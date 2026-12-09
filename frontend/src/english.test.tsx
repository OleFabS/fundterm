// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { fixtureApi } from "../fixtures/sec";
import { App } from "./App";
import ChartsPage from "./pages/charts/ChartsPage";

const fixture = fixtureApi(true);
const response = (path: string) => fixture(new URL(`http://localhost/api/${path}`), "GET")[1];
const company = (panel = "") =>
  fixture(new URL(`http://localhost/api/company/NVDA${panel ? `/${panel}` : ""}`), "GET")[1];

describe("English interface", () => {
  it.each([
    "/", "/company/NVDA/overview", "/company/NVDA/financials",
    "/company/NVDA/analysts", "/company/NVDA/news", "/company/NVDA/filings",
    "/charts", "/settings", "/setup",
  ])("renders %s with English interface text", route => {
    vi.stubGlobal("localStorage", { getItem: () => "dark" });
    try {
      const client = new QueryClient();
      client.setQueryData(["settings"], { configured: route !== "/setup" });
      client.setQueryData(["company", "NVDA"], company());
      client.setQueryData(["watchlist"], []);
      client.setQueryData(["llm"], response("llm"));
      client.setQueryData(["chart-series", "NVDA"], { ticker: "NVDA", series: [] });
      client.setQueryData(["financials", "NVDA"], company("financials"));
      for (const panel of ["analysts", "news", "filings", "prices"]) {
        client.setQueryData([panel, "NVDA"], company(panel));
      }
      const container = document.createElement("div");
      container.innerHTML = renderToStaticMarkup(<QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[route]}>{route === "/charts" ? <ChartsPage /> : <App />}</MemoryRouter>
      </QueryClientProvider>);
      expect(container.querySelector("main, .builder-fields") ?? container.querySelector("section")).not.toBeNull();
      if (route === "/settings") expect(container.querySelector("form")).not.toBeNull();
      if (route.endsWith("/financials")) expect(container.querySelectorAll('[role="tab"]')).toHaveLength(5);
      const labels = Array.from(container.querySelectorAll("[aria-label], [title], [placeholder]"))
        .flatMap(element => ["aria-label", "title", "placeholder"].map(name => element.getAttribute(name) ?? ""));
      const text = [container.textContent, ...labels].join(" ");
      expect(text).not.toMatch(/[äöüß]|\b(?:und|der|umsatz|kennzahl(?:en)?|geladen|speichern|unternehmen|jahr|zeitraum|reihen|verfügbar)\b/iu);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
