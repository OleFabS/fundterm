import { describe, expect, it } from "vitest";
import type { Financials } from "../../api/client";
import { fixtureApi } from "../../../fixtures/sec";
import { financialGrid, formatValue, periodLabel, provenance } from "./financialData";

function financials(ticker: string) {
  const [status, payload] = fixtureApi(true)(
    new URL(`http://localhost/api/company/${ticker}/financials`), "GET",
  );
  expect(status).toBe(200);
  return payload as Financials;
}

describe("financial periods and values", () => {
  it("keeps missing quarters, zero values and derived Q4 distinct", () => {
    const { values } = financials("NFLX");
    const income = financialGrid(values, "income", "quarter");
    const netIncome = income.rows.find(([key]) => key === "net_income:USD")![1];
    expect(income.columns.map(column => periodLabel(column, "quarter"))).toEqual(["Q4 2025", "Q3 2025"]);
    expect(netIncome.cells.get("2025-09-30")).toBeUndefined();
    const fourth = netIncome.cells.get("2025-12-31")!;
    expect(provenance(fourth)).toContain("abgeleitet: Geschäftsjahr minus 9 Monate");
    expect(provenance(fourth)).toContain("0000000000-25-000002");

    const cash = financialGrid(values, "cashflow", "annual");
    const financing = cash.rows.find(([key]) => key === "financing_cash_flow:USD")![1];
    expect(formatValue(financing.cells.get("2025-12-31")!.value)).toBe("0");
  });

  it("uses non-calendar fiscal year ends for the annual balance sheet", () => {
    const { values } = financials("AAPL");
    const annual = financialGrid(values, "balance", "annual");
    const quarter = financialGrid(values, "balance", "quarter");
    expect(annual.columns.map(column => column.end)).toEqual(["2025-09-27", "2024-09-28"]);
    expect(quarter.columns.map(column => column.end)).toContain("2025-06-28");
  });

  it("shows LTM with its derivation only in the annual view", () => {
    const { values } = financials("NFLX");
    const income = financialGrid(values, "income", "annual");
    const base = income.rows.find(([key]) => key === "net_income:USD")![1].cells.get("2025-12-31")!;
    const ltm = {
      end: "2026-03-31",
      values: [{
        ...base,
        period: "ltm" as const,
        end: "2026-03-31",
        derived: true,
        derivation: {
          operation: "ltm" as const,
          formula: "GJ 2025 + 3M 2026 − 3M 2025",
          periods: [],
          tags: [],
        },
      }],
    };

    const annual = financialGrid(values, "income", "annual", ltm);
    expect(annual.columns.map(column => periodLabel(column, "annual"))).toEqual(["LTM", "GJ 2025", "GJ 2024"]);
    expect(provenance(annual.rows.find(([key]) => key === "net_income:USD")![1].cells.get(ltm.end)!))
      .toContain("abgeleitet: GJ 2025 + 3M 2026 − 3M 2025");
    expect(financialGrid(values, "income", "quarter", ltm).columns.map(column => column.end))
      .not.toContain(ltm.end);
    expect(financialGrid(values, "cashflow", "annual", ltm).columns[0].end).toBe(ltm.end);
  });

  it("keeps values in their original SEC units", () => {
    const { values } = financials("ASML");
    const grid = financialGrid(values, "income", "annual");
    expect(grid.rows.map(([, row]) => row.unit)).toEqual(["EUR", "EUR"]);
  });
});
