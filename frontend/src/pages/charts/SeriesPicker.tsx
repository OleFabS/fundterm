import { Layers, Search } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { ChartCatalog, ChartSeries } from "../../api/client";
import { copy } from "../../text";
import { kinds, label, MAX_LINES, searchSeries, type ChartCadence, type Selection } from "./chartData";

type Option =
  | { type: "stack"; key: string; catalog: ChartCatalog; group: string; groupLabel: string; unit: string }
  | { type: "series"; key: string; row: ChartSeries; tickers: string[] };

export function SeriesPicker({
  catalogs,
  selections,
  cadence,
  onAddSeries,
  onAddStack,
  onReset,
}: {
  catalogs: ChartCatalog[];
  selections: Selection[];
  cadence: ChartCadence;
  onAddSeries: (row: ChartSeries) => void;
  onAddStack: (catalog: ChartCatalog, group: string, unit: string) => void;
  onReset: () => void;
}) {
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [selected, setSelected] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const disabled = catalogs.length === 0;

  const options = useMemo<Option[]>(() => {
    const byId = new Map<string, { row: ChartSeries; tickers: string[] }>();
    for (const catalog of catalogs) {
      for (const row of catalog.series) {
        const existing = byId.get(row.id);
        if (existing) {
          existing.tickers.push(catalog.ticker);
        } else {
          byId.set(row.id, { row, tickers: [catalog.ticker] });
        }
      }
    }
    const allRows = [...byId.values()].map(item => item.row);
    const matchedRows = searchSeries(allRows, query);
    const stackOptions: Option[] = [];
    if (cadence !== "daily") {
      const seenStacks = new Set<string>();
      for (const catalog of catalogs) {
        const catalogMatches = searchSeries(catalog.series, query);
        for (const row of catalogMatches) {
          if (!row.group || row.total) continue;
          const groupKey = row.group_key ?? row.group;
          const dedupeKey = `${catalog.ticker}:${groupKey}:${row.unit}`;
          if (seenStacks.has(dedupeKey)) continue;
          seenStacks.add(dedupeKey);
          stackOptions.push({
            type: "stack",
            key: `stack:${dedupeKey}`,
            catalog,
            group: groupKey,
            groupLabel: catalogs.length > 1 ? `${catalog.ticker} · ${row.group}` : row.group,
            unit: row.unit,
          });
        }
      }
    }
    const seriesOptions: Option[] = matchedRows.map(row => ({
      type: "series",
      key: `series:${row.id}`,
      row,
      tickers: byId.get(row.id)?.tickers ?? [],
    }));
    return [...stackOptions, ...seriesOptions];
  }, [catalogs, query, cadence]);

  const active = Math.min(selected, Math.max(options.length - 1, 0));
  const open = !disabled && focused && options.length > 0;

  useEffect(() => {
    if (open) {
      document.getElementById(`${listId}-option-${active}`)?.scrollIntoView?.({ block: "nearest" });
    }
  }, [open, active, listId]);

  function isDisabledOption(option: Option) {
    if (option.type === "stack") return selections.length >= MAX_LINES;
    const existing = selections.find(item => item.id === option.row.id);
    const canRestore = existing && Object.values(existing.companies ?? {}).some(opts => opts.removed);
    return existing ? !canRestore : selections.length >= MAX_LINES;
  }

  function choose(option: Option) {
    if (isDisabledOption(option)) return;
    if (option.type === "stack") {
      onAddStack(option.catalog, option.group, option.unit);
    } else {
      onAddSeries(option.row);
    }
    setQuery("");
    setSelected(0);
    setFocused(false);
  }

  return (
    <div className="search chart-search-box">
      <div className="search-input-wrap">
        <Search className="search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          aria-label={copy.searchMetricsSegmentsKpis}
          placeholder={disabled ? copy.addACompanyToSearchMetrics : copy.searchMetricsSegmentsKpis}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          aria-activedescendant={open ? `${listId}-option-${active}` : undefined}
          autoComplete="off"
          disabled={disabled}
          value={query}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onChange={event => {
            setQuery(event.target.value);
            setSelected(0);
            setFocused(true);
          }}
          onKeyDown={event => {
            if (event.key === "Escape") {
              setFocused(false);
              inputRef.current?.blur();
              return;
            }
            if (!open) return;
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              const step = event.key === "ArrowDown" ? 1 : -1;
              setSelected((active + step + options.length) % options.length);
            }
            if (event.key === "Enter") {
              const candidate = options[active];
              if (candidate && !isDisabledOption(candidate)) {
                event.preventDefault();
                choose(candidate);
              }
            }
          }}
        />
        {selections.length > 0 && (
          <button
            type="button"
            className="search-inline-reset"
            onMouseDown={event => event.preventDefault()}
            onClick={() => {
              onReset();
              setQuery("");
            }}
          >
            {copy.reset}
          </button>
        )}
      </div>
      {open && (
        <ul id={listId} role="listbox" aria-label={copy.availableSeries}>
          {options.map((option, index) => {
            const optionDisabled = isDisabledOption(option);
            if (option.type === "stack") {
              return (
                <li
                  id={`${listId}-option-${index}`}
                  key={option.key}
                  role="option"
                  aria-selected={index === active}
                  aria-disabled={optionDisabled || undefined}
                  onMouseDown={event => event.preventDefault()}
                  onClick={() => choose(option)}
                >
                  <Layers className="series-option-icon" aria-hidden="true" />
                  <span className="truncate">{option.groupLabel}</span>
                  <small className="picker-meta">{option.unit} · {copy.stack}</small>
                </li>
              );
            }
            const alreadySelected = selections.some(item => item.id === option.row.id);
            const scopeNote = catalogs.length > 1 && option.tickers.length < catalogs.length
              ? ` · ${option.tickers.join(", ")}`
              : "";
            return (
              <li
                id={`${listId}-option-${index}`}
                key={option.key}
                role="option"
                aria-selected={index === active}
                aria-disabled={optionDisabled || undefined}
                onMouseDown={event => event.preventDefault()}
                onClick={() => choose(option)}
              >
                <span className="truncate">{label(option.row)}</span>
                <small className="picker-meta">
                  {option.row.unit} · {kinds[option.row.kind]}{scopeNote}
                  {alreadySelected ? ` · ${copy.added}` : ""}
                </small>
              </li>
            );
          })}
        </ul>
      )}
      {!disabled && focused && !open && (
        <div className="search-status" role="status">
          {copy.noMatchingSeries}
        </div>
      )}
    </div>
  );
}
