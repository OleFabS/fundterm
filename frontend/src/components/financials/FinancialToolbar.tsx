import { DateField } from "../ui/DateField";
import { formatDate } from "../../format";
import { copy } from "../../text";
import { useState } from "react";
import type { ChartSeries } from "../../api/client";
import { cadences, label, searchSeries } from "../../pages/charts/chartData";
import { currencyOf, periodRange, scales, sections, sectionOf, type Filters, type TablePeriod } from "./workspaceData";

export function FinancialToolbar({ filters, update, periods, rows, selected, toggle, reset, download }: {
  filters: Filters; update: (patch: Partial<Filters>) => void; periods: TablePeriod[]; rows: ChartSeries[];
  selected: string[]; toggle: (id: string) => void; reset: () => void; download: () => void;
}) {
  const [search, setSearch] = useState("");
  const currencies = [...new Set(rows.flatMap(row => currencyOf(row.unit) ?? []))].sort();
  const dates = [...new Set(periods.map(period => period.end))].sort();
  const last = Math.max(0, dates.length - 1);
  const { from, to } = periodRange(periods, filters);
  const lower = dates.findIndex(day => day >= from);
  const upper = dates.filter(day => day <= to).length - 1;
  const fromIndex = lower === -1 ? last : lower;
  const toIndex = Math.max(fromIndex, upper);
  const matches = search.trim() ? searchSeries(rows, search).slice(0, 30) : [];

  return <div className="financial-controls">
    <div className="financial-range">
      <label>{copy.from} <DateField min={dates[0]} max={to || undefined} value={from}
        onChange={event => update({ start: event.target.value })} /></label>
      <div className="financial-range-track">
        <div className="financial-range-fill" style={{
          left: `${fromIndex / (last || 1) * 100}%`, right: `${100 - toIndex / (last || 1) * 100}%`,
        }} />
        <input type="range" min="0" max={last} value={fromIndex} disabled={!last}
          aria-label={copy.startOfDateRange} aria-valuetext={formatDate(from)}
          onChange={event => update({ start: dates[Math.min(Number(event.target.value), toIndex)] })} />
        <input type="range" min="0" max={last} value={toIndex} disabled={!last}
          aria-label={copy.endOfDateRange} aria-valuetext={formatDate(to)}
          onChange={event => update({ end: dates[Math.max(Number(event.target.value), fromIndex)] })} />
      </div>
      <label>{copy.to} <DateField min={from || undefined} max={dates[last]} value={to}
        onChange={event => update({ end: event.target.value })} /></label>
    </div>
    <div className="financial-control-row">
      <div className="financial-search">
        <input type="search" aria-label={copy.searchAndAddAMetric} placeholder={copy.searchAndAddAMetric}
          value={search} onChange={event => setSearch(event.target.value)}
          onKeyDown={event => { if (event.key === "Escape") setSearch(""); }} />
        {search.trim() && <ul aria-label={copy.searchResults}>
          {matches.map(row => <li key={row.id}><button type="button" className="control" disabled={selected.includes(row.id)}
            onClick={() => { toggle(row.id); setSearch(""); }}>
            {label(row)} <small>{row.unit} · {sections[sectionOf(row)]}</small>
          </button></li>)}
          {!matches.length && <li>{copy.noMatchingMetrics}</li>}
        </ul>}
      </div>
      <label>{copy.percentChange} <select value={filters.growth}
        onChange={event => update({ growth: event.target.value as Filters["growth"] })}>
        <option value="">{copy.off}</option><option value="growth">{copy.yearOverYear}</option><option value="quarter_growth">{copy.quarterOverQuarter}</option>
      </select></label>
      <label><input type="checkbox" aria-label={copy.commonSize} checked={filters.common}
        onChange={event => update({ common: event.target.checked })} /> {copy.commonSize}</label>
      <label><input type="checkbox" aria-label={copy.estimates} checked={filters.estimates}
        onChange={event => update({ estimates: event.target.checked })} /> {copy.estimates}</label>
      <div className="financial-control-group" role="group" aria-label={copy.decimalPlaces}>
        <button type="button" className="control" aria-label={copy.fewerDecimalPlaces} disabled={filters.decimals === -1}
          onClick={() => update({ decimals: filters.decimals - 1 })}>−</button>
        <output aria-label={copy.decimalPlaces}>{filters.decimals > 0 ? `+${filters.decimals}` : filters.decimals}</output>
        <button type="button" className="control" aria-label={copy.moreDecimalPlaces} disabled={filters.decimals === 8}
          onClick={() => update({ decimals: filters.decimals + 1 })}>+</button>
      </div>
      <label>{copy.scale} <select value={filters.scale} onChange={event => update({ scale: event.target.value as Filters["scale"] })}>
        {Object.entries(scales).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></label>
      <label>{copy.currency} <select value={filters.currency} onChange={event => update({ currency: event.target.value })}>
        <option value="">{copy.reportingCurrency}</option>{currencies.map(currency => <option key={currency}>{currency}</option>)}
      </select></label>
      <label>{copy.period} <select value={filters.cadence}
        onChange={event => update({ cadence: event.target.value as Filters["cadence"], start: "", end: "" })}>
        {(["annual", "quarter", "ltm"] as const).map(cadence => <option key={cadence} value={cadence}>{cadences[cadence]}</option>)}
      </select></label>
      <div className="financial-control-group">
        <button type="button" className="control" title={copy.reverseColumnOrder} aria-label={copy.reverseColumnOrder} aria-pressed={filters.reverse}
          onClick={() => update({ reverse: !filters.reverse })}>⇄</button>
        <button type="button" className="control" onClick={download}>CSV</button>
        <button type="button" className="control" onClick={() => { setSearch(""); reset(); }}>{copy.reset}</button>
      </div>
    </div>
  </div>;
}
