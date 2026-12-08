import { useState } from "react";
import type { ChartSeries } from "../../api/client";
import { cadences, label, searchSeries } from "../../pages/charts/chartData";
import { currencyOf, scales, sections, sectionOf, type Filters, type TablePeriod } from "./workspaceData";

export function FinancialToolbar({ filters, update, periods, rows, selected, toggle, reset, download }: {
  filters: Filters; update: (patch: Partial<Filters>) => void; periods: TablePeriod[]; rows: ChartSeries[];
  selected: string[]; toggle: (id: string) => void; reset: () => void; download: () => void;
}) {
  const [search, setSearch] = useState("");
  const currencies = [...new Set(rows.flatMap(row => currencyOf(row.unit) ?? []))].sort();
  const dates = [...new Set(periods.map(period => period.end))].sort();
  const last = Math.max(0, dates.length - 1);
  const from = filters.start || dates[0] || "";
  const to = filters.end || dates[last] || "";
  const lower = dates.findIndex(day => day >= from);
  const upper = dates.filter(day => day <= to).length - 1;
  const fromIndex = lower === -1 ? last : lower;
  const toIndex = Math.max(fromIndex, upper);
  const matches = search.trim() ? searchSeries(rows, search).slice(0, 30) : [];

  return <div className="financial-controls">
    <div className="financial-range">
      <label>Von <input type="date" min={dates[0]} max={to || undefined} value={from}
        onChange={event => update({ start: event.target.value })} /></label>
      <div className="financial-range-track">
        <div className="financial-range-fill" style={{
          left: `${fromIndex / (last || 1) * 100}%`, right: `${100 - toIndex / (last || 1) * 100}%`,
        }} />
        <input type="range" min="0" max={last} value={fromIndex} disabled={!last}
          aria-label="Zeitraum Start" aria-valuetext={from}
          onChange={event => update({ start: dates[Math.min(Number(event.target.value), toIndex)] })} />
        <input type="range" min="0" max={last} value={toIndex} disabled={!last}
          aria-label="Zeitraum Ende" aria-valuetext={to}
          onChange={event => update({ end: dates[Math.max(Number(event.target.value), fromIndex)] })} />
      </div>
      <label>Bis <input type="date" min={from || undefined} max={dates[last]} value={to}
        onChange={event => update({ end: event.target.value })} /></label>
    </div>
    <div className="financial-control-row">
      <div className="financial-search">
        <input type="search" aria-label="Kennzahl suchen und hinzufügen" placeholder="Kennzahl suchen und hinzufügen"
          value={search} onChange={event => setSearch(event.target.value)}
          onKeyDown={event => { if (event.key === "Escape") setSearch(""); }} />
        {search.trim() && <ul aria-label="Suchergebnisse">
          {matches.map(row => <li key={row.id}><button type="button" className="control" disabled={selected.includes(row.id)}
            onClick={() => { toggle(row.id); setSearch(""); }}>
            {label(row)} <small>{row.unit} · {sections[sectionOf(row)]}</small>
          </button></li>)}
          {!matches.length && <li>Keine passenden Kennzahlen.</li>}
        </ul>}
      </div>
      <label>% Veränderung <select value={filters.growth}
        onChange={event => update({ growth: event.target.value as Filters["growth"] })}>
        <option value="">Aus</option><option value="growth">Zum Vorjahr</option><option value="quarter_growth">Zum Vorquartal</option>
      </select></label>
      <label><input type="checkbox" aria-label="Common Size" checked={filters.common}
        onChange={event => update({ common: event.target.checked })} /> Common Size</label>
      <div className="financial-control-group" role="group" aria-label="Nachkommastellen">
        <button type="button" className="control" aria-label="Weniger Nachkommastellen" disabled={filters.decimals === -1}
          onClick={() => update({ decimals: filters.decimals - 1 })}>−</button>
        <output aria-label="Nachkommastellen">{filters.decimals > 0 ? `+${filters.decimals}` : filters.decimals}</output>
        <button type="button" className="control" aria-label="Mehr Nachkommastellen" disabled={filters.decimals === 8}
          onClick={() => update({ decimals: filters.decimals + 1 })}>+</button>
      </div>
      <label>Skala <select value={filters.scale} onChange={event => update({ scale: event.target.value as Filters["scale"] })}>
        {Object.entries(scales).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></label>
      <label>Währung <select value={filters.currency} onChange={event => update({ currency: event.target.value })}>
        <option value="">Berichtswährung</option>{currencies.map(currency => <option key={currency}>{currency}</option>)}
      </select></label>
      <label>Periode <select value={filters.cadence}
        onChange={event => update({ cadence: event.target.value as Filters["cadence"], start: "", end: "" })}>
        {(["annual", "quarter", "ltm"] as const).map(cadence => <option key={cadence} value={cadence}>{cadences[cadence]}</option>)}
      </select></label>
      <div className="financial-control-group">
        <button type="button" className="control" title="Spaltenreihenfolge umkehren" aria-label="Spaltenreihenfolge umkehren" aria-pressed={filters.reverse}
          onClick={() => update({ reverse: !filters.reverse })}>⇄</button>
        <button type="button" className="control" onClick={download}>CSV</button>
        <button type="button" className="control" onClick={() => { setSearch(""); reset(); }}>Zurücksetzen</button>
      </div>
    </div>
  </div>;
}
