import { copy } from "../../text";
import { useMemo } from "react";
import type { KpiEntry, KpiValue } from "../../api/client";

export const STATUS_LABEL: Record<string, string> = {
  bestaetigt: copy.confirmed,
  unbestaetigt: copy.unconfirmed,
  nicht_berichtet: copy.notReported,
  fehlgeschlagen: copy.failed,
};

export type Cell = KpiValue | undefined;

export type Grid = {
  periods: string[];
  rows: { entry: KpiEntry; cells: Map<string, Cell> }[];
};

/**
 * Pivot stored values into one row per KPI and one column per quarter.
 * A value that is missing entirely and a value the company did not report look
 * the same here, so the caller shows them differently: an absent cell means the
 * KPI has not been extracted for that quarter yet.
 */
export function kpiGrid(entries: KpiEntry[], values: KpiValue[]): Grid {
  const periods = [...new Set(values.map(value => value.period))].sort();
  const byKey = new Map(values.map(value => [`${value.name}\u0000${value.period}`, value]));
  const rows = entries.map(entry => ({
    entry,
    cells: new Map(periods.map(period => [period, byKey.get(`${entry.name}\u0000${period}`)])),
  }));
  return { periods, rows };
}

export function formatKpi(value: KpiValue): string {
  if (value.value === null) return "–";
  if (value.unit === "%") {
    // v3 stores an unconfirmed percentage exactly as the model reported it.
    const points = value.prompt_version === "kpi-extract-3" && value.status === "unbestaetigt"
      ? value.value
      : value.value * 100;
    return `${points.toLocaleString("de-DE", { maximumFractionDigits: 2 })} %`;
  }
  if (value.unit === "bps") return `${value.value.toLocaleString("de-DE")} bp`;
  return value.value.toLocaleString("de-DE", { maximumFractionDigits: 4 });
}

export function statusSymbol(value: KpiValue): string {
  if (value.status === "bestaetigt") return "✓";
  if (value.status === "nicht_berichtet") return "–";
  return "!";
}

export function useKpiGrid(entries: KpiEntry[], values: KpiValue[]): Grid {
  return useMemo(() => kpiGrid(entries, values), [entries, values]);
}

/** The stored quote with the surrounding sentence, for the source viewer. */
export function highlight(text: string, value: KpiValue | null): { before: string; quote: string; after: string } {
  if (!value || value.start_offset === null || value.end_offset === null) {
    return { before: text, quote: "", after: "" };
  }
  return {
    before: text.slice(0, value.start_offset),
    quote: text.slice(value.start_offset, value.end_offset),
    after: text.slice(value.end_offset),
  };
}
