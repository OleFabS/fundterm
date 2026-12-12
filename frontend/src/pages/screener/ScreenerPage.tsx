import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type ScreenerMetricDef, type ScreenerScope } from "../../api/client";
import { numberFormatter } from "../../format";
import { copy } from "../../text";

type FilterDraft = { id: number; metric: string; op: "gte" | "lte"; value: string };

const COLUMNS_STORAGE_KEY = "fundterm-screener-columns";

function formatScreenerCell(value: number | null | undefined, unit: string, currency: string): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  if (unit === "%") return `${numberFormatter({ maximumFractionDigits: 1 }).format(value)}%`;
  if (unit === "x") return `${numberFormatter({ maximumFractionDigits: 1 }).format(value)}x`;
  if (unit === "currency") {
    const abs = Math.abs(value);
    const sign = value < 0 ? "-" : "";
    const prefix = currency === "USD" ? "$" : `${currency} `;
    if (abs >= 1e9) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 1 }).format(abs / 1e9)}B`;
    if (abs >= 1e6) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 1 }).format(abs / 1e6)}M`;
    if (abs >= 1e3) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 1 }).format(abs / 1e3)}K`;
    return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 0 }).format(abs)}`;
  }
  return numberFormatter({ maximumFractionDigits: 2 }).format(value);
}

export function ScreenerPage() {
  const [scope, setScope] = useState<ScreenerScope>("all");
  const [peerInput, setPeerInput] = useState("");
  const [queryText, setQueryText] = useState("");
  const [sortBy, setSortBy] = useState<string>("market_cap");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [filters, setFilters] = useState<FilterDraft[]>([]);
  const [nextId, setNextId] = useState(1);
  const [columns, setColumns] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem(COLUMNS_STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch {
      // Ignore storage errors.
    }
    return [];
  });

  const activeFilters = useMemo(
    () =>
      filters
        .filter(item => item.value.trim() !== "" && !Number.isNaN(Number(item.value)))
        .map(item => `${item.metric}:${item.op}:${item.value.trim()}`),
    [filters],
  );

  const result = useQuery({
    queryKey: ["screener", scope, peerInput, queryText, sortBy, sortDir, activeFilters],
    queryFn: ({ signal }) =>
      api.screener(
        {
          scope,
          tickers: scope === "peers" ? peerInput : undefined,
          q: queryText.trim() || undefined,
          sort: sortBy,
          dir: sortDir,
          filters: activeFilters,
        },
        signal,
      ),
  });

  const metricCatalog = result.data?.metrics ?? [];
  const visibleColumns = columns.length > 0 ? columns : (result.data?.default_columns ?? []);

  useEffect(() => {
    if (columns.length > 0) {
      try {
        localStorage.setItem(COLUMNS_STORAGE_KEY, JSON.stringify(columns));
      } catch {
        // Ignore storage errors.
      }
    }
  }, [columns]);

  const metricByKey = useMemo(
    () => new Map<string, ScreenerMetricDef>(metricCatalog.map(item => [item.key, item])),
    [metricCatalog],
  );

  function toggleSort(column: string) {
    if (sortBy === column) {
      setSortDir(current => (current === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(column);
      setSortDir(column === "ticker" || column === "name" ? "asc" : "desc");
    }
  }

  function toggleColumn(key: string) {
    const base = visibleColumns;
    if (base.includes(key)) {
      if (base.length <= 1) return;
      setColumns(base.filter(item => item !== key));
    } else {
      setColumns([...base, key]);
    }
  }

  function addFilter() {
    const defaultMetric = visibleColumns[0] ?? "pe";
    setFilters(current => [...current, { id: nextId, metric: defaultMetric, op: "lte", value: "" }]);
    setNextId(id => id + 1);
  }

  return (
    <section className="screener-page" aria-labelledby="screener-title">
      <div className="screener-header">
        <div>
          <p className="eyebrow">{copy.companies}</p>
          <h1 id="screener-title">{copy.screener}</h1>
        </div>
        <div className="segmented" role="group" aria-label={copy.screener}>
          <button type="button" className="control" aria-pressed={scope === "all"} onClick={() => setScope("all")}>
            {copy.allLoaded}
          </button>
          <button type="button" className="control" aria-pressed={scope === "watchlist"} onClick={() => setScope("watchlist")}>
            {copy.watchlist}
          </button>
          <button type="button" className="control" aria-pressed={scope === "peers"} onClick={() => setScope("peers")}>
            {copy.peerComparison}
          </button>
        </div>
      </div>

      <div className="screener-controls">
        {scope === "peers" && (
          <input
            type="text"
            aria-label={copy.peerComparison}
            placeholder={copy.peerTickersPlaceholder}
            value={peerInput}
            onChange={event => setPeerInput(event.target.value)}
          />
        )}
        <input
          type="search"
          aria-label={copy.filterByTickerNameOrIndustry}
          placeholder={copy.filterByTickerNameOrIndustry}
          value={queryText}
          onChange={event => setQueryText(event.target.value)}
        />
        <button type="button" className="control" onClick={addFilter}>{copy.addFilter}</button>
      </div>

      {filters.length > 0 && (
        <div className="screener-filters">
          {filters.map(item => (
            <div className="screener-filter-row" key={item.id}>
              <select
                aria-label={copy.metric}
                value={item.metric}
                onChange={event =>
                  setFilters(current =>
                    current.map(f => (f.id === item.id ? { ...f, metric: event.target.value } : f)),
                  )
                }
              >
                {metricCatalog.map(def => (
                  <option key={def.key} value={def.key}>{def.name}</option>
                ))}
              </select>
              <select
                aria-label="Operator"
                value={item.op}
                onChange={event =>
                  setFilters(current =>
                    current.map(f =>
                      f.id === item.id ? { ...f, op: event.target.value as "gte" | "lte" } : f,
                    ),
                  )
                }
              >
                <option value="gte">&gt;=</option>
                <option value="lte">&lt;=</option>
              </select>
              <input
                type="number"
                step="any"
                aria-label="Value"
                value={item.value}
                onChange={event =>
                  setFilters(current =>
                    current.map(f => (f.id === item.id ? { ...f, value: event.target.value } : f)),
                  )
                }
              />
              <button
                type="button"
                className="control"
                onClick={() => setFilters(current => current.filter(f => f.id !== item.id))}
              >
                {copy.remove}
              </button>
            </div>
          ))}
        </div>
      )}

      {metricCatalog.length > 0 && (
        <details className="screener-columns">
          <summary>{copy.columnsLabel} ({visibleColumns.length})</summary>
          <div className="screener-column-grid">
            {metricCatalog.map(def => (
              <label key={def.key} className="screener-column-option">
                <input
                  type="checkbox"
                  checked={visibleColumns.includes(def.key)}
                  onChange={() => toggleColumn(def.key)}
                />
                <span>{def.name}</span>
              </label>
            ))}
          </div>
        </details>
      )}

      {result.isPending && <p role="status">{copy.loadingScreener}</p>}
      {result.isError && <p role="alert">{result.error.message}</p>}
      {result.isSuccess && (
        <>
          <p className="description">
            {copy.loadedCompaniesCount(result.data.rows.length, result.data.total_loaded)}
          </p>
          {result.data.total_loaded === 0 ? (
            <p className="notice">{copy.noLoadedCompaniesYet}</p>
          ) : result.data.rows.length === 0 ? (
            <p className="notice">{copy.noMatchingCompanies}</p>
          ) : (
            <div className="table-scroll" tabIndex={0} aria-label={copy.screener}>
              <table>
                <thead>
                  <tr>
                    <th scope="col">
                      <button type="button" className="control" onClick={() => toggleSort("ticker")}>
                        {copy.ticker}{sortBy === "ticker" ? (sortDir === "asc" ? " ↑" : " ↓") : ""}
                      </button>
                    </th>
                    <th scope="col">
                      <button type="button" className="control" onClick={() => toggleSort("name")}>
                        {copy.company}{sortBy === "name" ? (sortDir === "asc" ? " ↑" : " ↓") : ""}
                      </button>
                    </th>
                    <th scope="col">{copy.industry}</th>
                    {visibleColumns.map(key => {
                      const def = metricByKey.get(key);
                      if (!def) return null;
                      return (
                        <th key={key} scope="col">
                          <button type="button" className="control" onClick={() => toggleSort(key)}>
                            {def.name}{sortBy === key ? (sortDir === "asc" ? " ↑" : " ↓") : ""}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                </thead>
                <tbody>
                  {result.data.rows.map(row => (
                    <tr key={row.ticker}>
                      <td>
                        <Link to={`/company/${encodeURIComponent(row.ticker)}`}>
                          {row.watched ? "★ " : ""}{row.ticker}
                        </Link>
                      </td>
                      <td>{row.name}</td>
                      <td>{row.sic_description || "–"}</td>
                      {visibleColumns.map(key => {
                        const def = metricByKey.get(key);
                        if (!def) return null;
                        return (
                          <td key={key}>
                            {formatScreenerCell(row.metrics[key], def.unit, row.currency)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
