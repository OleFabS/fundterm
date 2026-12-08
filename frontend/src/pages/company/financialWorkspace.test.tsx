// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { api, type ChartCatalog, type ChartPoint, type ChartSeries, type Financials } from "../../api/client";
import { FinancialsTab } from "./FinancialsTab";

function row(id: string, name: string, values: number[], unit = "USD", kind: ChartSeries["kind"] = "financial"): ChartSeries {
  const annual = values.map((value, index): ChartPoint => ({
    end: `${2021 + index}-12-31`, calendar_quarter: `${2021 + index}-Q4`, value,
    source: "SEC", derived: false, confirmed: null, reason: null, accessions: [],
    conversions: { margin: { value: value / (index + 1) / 10, unit: "%", source: "SEC",
      derived: false, confirmed: null, reason: null, accessions: [] } },
  }));
  return { id, kind, name, unit, points: { annual, quarter: [], ltm: [] } };
}

const catalog: ChartCatalog = {
  ticker: "META", fiscal_year_end: "1231",
  series: [
    row("financial:revenue:USD", "Umsatz", [1000, 2000, 4000]),
    row("financial:gross_profit:USD", "Bruttoergebnis", [600, 1400, 2400]),
    row("financial:operating_income:USD", "Operatives Ergebnis", [300, 800, 1400]),
    row("ratio:pe", "KGV", [12, 14, 16], "×", "ratio"),
  ],
};
catalog.series[0].points.annual[2].conversions.margin!.value = 100;
catalog.series[1].points.annual[2].conversions.margin!.value = 60;

afterEach(() => vi.restoreAllMocks());

async function withFinancials(run: (container: HTMLDivElement) => Promise<void>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["chart-series", "META"], catalog);
  vi.spyOn(api, "chartSeries").mockResolvedValue(catalog);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <FinancialsTab data={{ values: [] } as unknown as Financials} ticker="META" />
    </QueryClientProvider>));
    await run(container);
  } finally {
    await act(async () => root.unmount());
    client.clear();
  }
}

it("shows same-period common size values and lets the user reverse the table columns", async () => {
  await withFinancials(async container => {
    const value = () => container.querySelectorAll("tbody tr")[1]?.querySelector("td summary")?.textContent;
    expect(value()).toBe("2.400");
    const common = container.querySelector<HTMLInputElement>('input[aria-label="Common Size"]');
    expect(common).not.toBeNull();
    await act(async () => common!.click());
    expect(value()).toBe("60 %");
    const reverse = container.querySelector<HTMLButtonElement>('button[aria-label="Spaltenreihenfolge umkehren"]')!;
    await act(async () => reverse.click());
    expect(value()).toBe("60 %");
    expect(container.querySelector("thead th:nth-child(2)")?.textContent).toContain("2021");
  });
});
