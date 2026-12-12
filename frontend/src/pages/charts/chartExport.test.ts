import { expect, it, vi } from "vitest";
import type { ChartPoint } from "../../api/client";
import { chartData, type ChartSetup } from "./chartData";
import { exportPng, exportSvg } from "./chartExport";

const setup: ChartSetup = {
  tickers: ["UBER"], cadence: "quarter", start: "", end: "", title: "UBER Trips",
  selections: [{ id: "trips", style: "bar", stack: false, transform: "value" }],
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
const square = { width: 1080, height: 1080, resolution: 2 as const };
const title = "Uber Technologies (UBER)";

it("renders an actual dashed SVG symbol for an unconfirmed KPI", () => {
  const svg = exportSvg(data, title, setup.tickers, square);
  expect(svg).toMatch(/stroke-dasharray="[0-9.,]+"/);
  expect(svg).toContain("Unconfirmed");
  expect(svg).toContain(title);
  expect(svg).toContain('width="1080"');
  expect(svg).toContain('height="1080"');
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
      expect(svg).toContain(title);
      expect(svg).toContain("Source: SEC filings, Yahoo · fundterm");
      return svg;
    },
    revokeObjectURL: vi.fn(),
  });
  vi.stubGlobal("Image", class {
    src = "";
    async decode() { await this.src; }
  });
  try {
    expect(await exportPng(data, title, setup.tickers, square)).toBe(checkBlob);
    expect(canvas.width).toBe(2160);
    expect(canvas.height).toBe(2160);
  } finally {
    vi.unstubAllGlobals();
  }
});

it("can omit the title and legend while retaining the source and watermark", () => {
  const svg = exportSvg(data, title, setup.tickers, { ...square, showTitle: false, showLegend: false });
  expect(svg).not.toContain(title);
  expect(svg).not.toContain("UBER · Trips");
  expect(svg).toContain("Source: SEC filings, Yahoo · fundterm");
  expect(svg).toContain("fundterm_ · github.com/OleFabS/fundterm");
});

it("exports using the active light or dark theme", () => {
  expect(exportSvg(data, title, setup.tickers, square, "light")).toContain("#ffffff");
  expect(exportSvg(data, title, setup.tickers, square, "dark")).toContain("#111114");
});
