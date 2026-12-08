import { expect, it, vi } from "vitest";
import type { ChartPoint } from "../../api/client";
import { chartData, type ChartSetup } from "./chartData";
import { exportPng, exportSvg } from "./chartExport";

const setup: ChartSetup = {
  tickers: ["UBER"], cadence: "quarter", start: "", end: "", title: "UBER Trips",
  selections: [{ id: "trips", style: "line", stack: false, transform: "value" }],
};
const value: ChartPoint = {
  end: "2025-03-31", calendar_quarter: "2025-Q1", value: 100, source: "SEC",
  confirmed: false, derived: false, reason: null, accessions: [], conversions: {},
};
const data = chartData(setup, [{
  ticker: "UBER", fiscal_year_end: "1231",
  series: [{ id: "trips", kind: "kpi", name: "Trips", unit: "Fahrten",
    points: { quarter: [value], annual: [], ltm: [] } }],
}]);
const created = new Date(2026, 11, 8, 12);

it("renders an actual dashed SVG symbol for an unconfirmed KPI", () => {
  const svg = exportSvg(data, setup.title, setup.tickers, created);
  expect(svg).toMatch(/stroke-dasharray="[0-9.,]+"/);
  expect(svg).toContain("Unbestätigt");
  expect(svg).toContain("UBER Trips");
  expect(svg).toContain("Fahrten");
  expect(svg).toContain("2025-Q1");
});

it("rasterizes the SVG with its title and source into a double-resolution PNG", async () => {
  const checkBlob = new Blob(["png"], { type: "image/png" });
  const canvas = {
    width: 0, height: 0,
    getContext: () => ({ drawImage: vi.fn() }),
    toBlob: (callback: BlobCallback, type: string) => {
      expect(type).toBe("image/png");
      callback(checkBlob);
    },
  };
  vi.stubGlobal("document", { createElement: () => canvas });
  vi.stubGlobal("URL", {
    createObjectURL: async (blob: Blob) => {
      const svg = await blob.text();
      expect(svg).toContain("UBER Trips");
      expect(svg).toContain("Quelle: SEC-Filings, Yahoo; erstellt mit fundterm, 8.12.2026");
      return svg;
    },
    revokeObjectURL: vi.fn(),
  });
  vi.stubGlobal("Image", class {
    src = "";
    async decode() { await this.src; }
  });
  try {
    expect(await exportPng(data, setup.title, setup.tickers, created)).toBe(checkBlob);
    expect(canvas.width).toBe(2400);
    expect(canvas.height).toBe(1200);
  } finally {
    vi.unstubAllGlobals();
  }
});
