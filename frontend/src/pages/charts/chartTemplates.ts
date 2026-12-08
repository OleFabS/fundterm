import type { ChartSetup } from "./chartData";

export type ChartTemplate = { name: string; setup: ChartSetup };

export function applyTemplate(template: ChartTemplate, ticker?: string): ChartSetup {
  return {
    ...template.setup,
    tickers: ticker ? [ticker] : [...template.setup.tickers],
    selections: template.setup.selections.map(selection => ({
      ...selection,
      companies: ticker && selection.companies
        ? Object.fromEntries(Object.entries(selection.companies).filter(([symbol]) => symbol === ticker))
        : selection.companies,
    })),
  };
}
