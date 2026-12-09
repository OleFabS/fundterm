import { describe, expect, it } from "vitest";
import { formatCompact, formatDate, formatNumber, formatPercent } from "./format";

describe("US financial formats", () => {
  it("uses US separators and scale suffixes", () => {
    expect(formatNumber(1_234_567.8)).toBe("1,234,567.8");
    expect(formatCompact(1_234_567.8, 1)).toBe("1.2M");
    expect(formatPercent(-1.25)).toBe("-1.25%");
  });

  it("keeps a filing date on the same calendar day", () => {
    expect(formatDate("2026-12-31")).toBe("Dec 31, 2026");
  });
});
