import { describe, expect, it } from "vitest";
import { filterPricePoints } from "./PricePanel";

describe("filterPricePoints", () => {
  const points = [
    { time: "2010-01-04", value: 10 },
    { time: "2016-06-01", value: 25 },
    { time: "2021-01-04", value: 80 },
    { time: "2023-06-01", value: 110 },
    { time: "2025-06-01", value: 150 },
    { time: "2025-11-15", value: 170 },
    { time: "2025-12-10", value: 180 },
  ];

  it("returns all points for Max", () => {
    expect(filterPricePoints(points, "Max")).toHaveLength(points.length);
  });

  it("slices by trailing horizon relative to the latest date", () => {
    expect(filterPricePoints(points, "1M").map((point) => point.time)).toEqual([
      "2025-11-15",
      "2025-12-10",
    ]);
    expect(filterPricePoints(points, "1Y").map((point) => point.time)).toEqual([
      "2025-06-01",
      "2025-11-15",
      "2025-12-10",
    ]);
    expect(filterPricePoints(points, "5Y").map((point) => point.time)).toEqual([
      "2021-01-04",
      "2023-06-01",
      "2025-06-01",
      "2025-11-15",
      "2025-12-10",
    ]);
    expect(filterPricePoints(points, "10Y").map((point) => point.time)).toEqual([
      "2016-06-01",
      "2021-01-04",
      "2023-06-01",
      "2025-06-01",
      "2025-11-15",
      "2025-12-10",
    ]);
  });
});
