// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import type { Financials } from "../../api/client";
import { FinancialsTab } from "./FinancialsTab";

vi.mock("./RatiosTab", () => ({ RatiosTab: () => <p>Kennzahlentabelle</p> }));
vi.mock("./SegmentTable", () => ({ SegmentTables: () => <p>Segmenttabelle</p> }));
vi.mock("./KpiTab", () => ({ KpiTab: () => <button>Liste bearbeiten</button> }));

const data = { values: [] } as unknown as Financials;

it("opens all five sections inside Financials and keeps segment and KPI tools together", async () => {
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(<FinancialsTab data={data} ticker="META" />));
    const tabs = [...container.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
    expect(tabs.map(tab => tab.textContent)).toEqual(["GuV", "Bilanz", "Cashflow", "Kennzahlen", "Segmente & KPIs"]);
    await act(async () => tabs[3].click());
    expect(container.textContent).toContain("Kennzahlentabelle");
    await act(async () => tabs[4].click());
    expect(container.textContent).toContain("Segmenttabelle");
    expect(container.textContent).toContain("Liste bearbeiten");
  } finally {
    await act(async () => root.unmount());
  }
});
