import { useMemo, useState, type FormEvent } from "react";
import { useQueries, type UseQueryResult } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, type ChartCatalog, type ChartSeries, type ChartTransform } from "../../api/client";
import {
  addSelection, cadences, chartData, dailyKey, kinds, label, MAX_COMPANIES, MAX_LINES,
  matchingSeries, searchSeries, selectionName, tickerInput, transforms, validTicker, type ChartCadence, type ChartSetup, type Selection,
} from "./chartData";
import { ChartActions } from "./ChartActions";
import { TemplateControls } from "./TemplateControls";
import { ChartPreview } from "./ChartPreview";

function initial(params: URLSearchParams): ChartSetup {
  const ticker = tickerInput(params.get("ticker") ?? "");
  const cadence = params.get("cadence");
  const id = params.get("series");
  return {
    tickers: validTicker(ticker) ? [ticker] : [],
    selections: id ? addSelection([], id) : [],
    cadence: cadence === "annual" || cadence === "ltm" ? cadence : "quarter",
    start: "", end: "", title: "",
  };
}

function catalogResults(results: UseQueryResult<ChartCatalog>[]) {
  return { results, catalogs: results.flatMap(result => result.data ? [result.data] : []) };
}

export default function ChartsPage() {
  const [params] = useSearchParams();
  return <ChartBuilder key={params.toString()} initialSetup={initial(params)} />;
}

function ChartBuilder({ initialSetup }: { initialSetup: ChartSetup }) {
  const [setup, setSetup] = useState(initialSetup);
  const [ticker, setTicker] = useState("");
  const [search, setSearch] = useState("");
  const [picker, setPicker] = useState("");
  const [stackNotice, setStackNotice] = useState("");
  const { results: queries, catalogs } = useQueries({
    combine: catalogResults,
    queries: setup.tickers.map(symbol => ({
      queryKey: ["chart-series", symbol],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.chartSeries(symbol, signal),
      staleTime: 300_000,
    })),
  });
  const selectedCatalog = catalogs.find(catalog => catalog.ticker === picker) ?? catalogs[0];
  const matches = searchSeries(selectedCatalog?.series ?? [], search);
  const dailyRows = setup.cadence === "daily" ? catalogs.flatMap(catalog =>
    setup.selections.flatMap(selection => {
      const row = matchingSeries(catalog, selection.id);
      return row?.daily ? [{ ticker: catalog.ticker, row }] : [];
    }),
  ) : [];
  const dailyQueries = useQueries({
    queries: dailyRows.map(({ ticker, row }) => ({
      queryKey: ["chart-daily", ticker, row.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.chartDaily(ticker, row.id.slice("ratio:".length), signal),
      staleTime: 300_000,
    })),
  });
  const plotted = useMemo(() => chartData(setup, catalogs), [setup, catalogs]);
  const chart = setup.cadence === "daily" ? chartData(setup, catalogs, Object.fromEntries(
    dailyRows.map(({ ticker, row }, index) => [dailyKey(ticker, row), dailyQueries[index].data?.points ?? []]),
  )) : plotted;
  const singleLine = setup.selections.length === 1 ? chart.lines[0] : undefined;
  const chartTitle = setup.title.trim() || singleLine?.name.split(" · ").slice(1).join(" · ") || "Chart";
  const namedSetup = {
    ...setup,
    selections: setup.selections.map(item => {
      const row = catalogs.map(catalog => matchingSeries(catalog, item.id)).find(Boolean);
      return { ...item, label: row ? label(row) : item.label ?? selectionName(item.id) };
    }),
  };

  function addCompany(event: FormEvent) {
    event.preventDefault();
    const symbol = tickerInput(ticker);
    if (!validTicker(symbol) || setup.tickers.length >= MAX_COMPANIES || setup.tickers.includes(symbol)) return;
    setSetup(previous => ({ ...previous, tickers: [...previous.tickers, symbol] }));
    setTicker("");
  }

  function addSeries(row: ChartSeries) {
    setSetup(previous => ({ ...previous, selections: addSelection(previous.selections, row.id) }));
  }

  function addStack(group: string, unit: string) {
    if (!selectedCatalog || setup.cadence === "daily") return;
    const cadence = setup.cadence;
    const rows = selectedCatalog.series.filter(row => row.group === group && row.unit === unit &&
      row.points[cadence].some(point => point.stack_component && point.value != null));
    const additions = rows.filter(row => !setup.selections.some(selection => selection.id === row.id));
    const remaining = MAX_LINES - setup.selections.length;
    setStackNotice(additions.length > remaining
      ? `Reihenlimit erreicht. Im Stapel fehlen ${additions.slice(remaining).map(row => row.name).join(", ")}.`
      : "");
    setSetup(previous => {
      const selections = rows.reduce((items, row) => addSelection(items, row.id), previous.selections);
      const ids = new Set(rows.map(row => row.id));
      return {
        ...previous,
        selections: selections.map(item => ids.has(item.id)
          ? { ...item, style: "bar", stack: true, transform: "value" } : item),
      };
    });
  }

  function update(id: string, patch: Partial<Selection>) {
    setSetup(previous => ({
      ...previous,
      selections: previous.selections.map(item => item.id === id ? { ...item, ...patch } : item),
    }));
  }

  const stacks = [...new Map(matches.filter(row => setup.cadence !== "daily" && row.group && !row.total)
    .map(row => [JSON.stringify([row.group, row.unit]), row])).values()];

  return <section className="chart-builder" aria-label="Chart-Builder">
    <h1>Charts</h1>
    <div className="builder-controls">
      <form className="builder-fields" onSubmit={addCompany}>
        <label>Ticker <input value={ticker} onChange={event => setTicker(event.target.value)} placeholder="z. B. NFLX" maxLength={16} /></label>
        <button className="control" disabled={!validTicker(tickerInput(ticker)) || setup.tickers.length >= MAX_COMPANIES}>Firma hinzufügen</button>
      </form>
      {setup.tickers.length > 0 && <ul className="builder-companies" aria-label="Firmen">
        {setup.tickers.map((symbol, index) => <li key={symbol}>
          {symbol} <button type="button" className="control" aria-label={`${symbol} entfernen`} onClick={() =>
            setSetup(previous => ({ ...previous, tickers: previous.tickers.filter(item => item !== symbol) }))
          }>×</button>
          {queries[index].isPending && <small role="status">Reihen werden geladen …</small>}
          {queries[index].isError && <small role="alert">{queries[index].error?.message}{" "}
            <button type="button" className="control" onClick={() => void queries[index].refetch()}>Erneut versuchen</button>
          </small>}
        </li>)}
      </ul>}
      <div className="builder-fields">
        <label>Titel <input value={setup.title} onChange={event => setSetup({ ...setup, title: event.target.value })} maxLength={100} /></label>
        <label>Zeitraum <select value={setup.cadence} onChange={event => setSetup({ ...setup, cadence: event.target.value as ChartCadence })}>
          {Object.entries(cadences).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
        <label>Von <input type="date" value={setup.start} max={setup.end || undefined} onChange={event => setSetup({ ...setup, start: event.target.value })} /></label>
        <label>Bis <input type="date" value={setup.end} min={setup.start || undefined} onChange={event => setSetup({ ...setup, end: event.target.value })} /></label>
      </div>
    </div>
    {selectedCatalog && <div className="builder-controls">
      <div className="builder-fields">
        <label>Reihenkatalog <select value={selectedCatalog.ticker} onChange={event => setPicker(event.target.value)}>
          {catalogs.map(catalog => <option key={catalog.ticker}>{catalog.ticker}</option>)}
        </select></label>
        <label>Reihen suchen <input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
      </div>
      <p className="notice">{setup.selections.length} / {MAX_LINES} Reihen</p>
      {stacks.length > 0 && <div className="builder-fields">
        {stacks.map(row => <button key={row.id} type="button" className="control" disabled={setup.selections.length >= MAX_LINES}
          onClick={() => addStack(row.group!, row.unit)}>{row.group} ({row.unit}) stapeln</button>)}
      </div>}
      <ul className="builder-results" aria-label="Verfügbare Reihen">
        {matches.map(row => <li key={row.id}><button className="control" type="button"
          disabled={setup.selections.length >= MAX_LINES || setup.selections.some(item => item.id === row.id)}
          onClick={() => addSeries(row)}>{label(row)} <small>{row.unit} · {kinds[row.kind]}</small></button></li>)}
      </ul>
      {stackNotice && <p role="status" className="notice">{stackNotice}</p>}
      {matches.length === 0 && <p className="notice">Keine passenden Reihen.</p>}
    </div>}
    {setup.selections.length > 0 && <ul className="builder-selected" aria-label="Ausgewählte Reihen">
      {setup.selections.map(item => {
        const row = catalogs.map(catalog => matchingSeries(catalog, item.id)).find(Boolean);
        const name = row ? label(row) : item.label ?? selectionName(item.id);
        return <li key={item.id} className="builder-fields">
          <span>{name}</span>
          <label>Darstellung <select aria-label={`Darstellung für ${name}`} value={item.style} onChange={event => update(item.id, { style: event.target.value as Selection["style"] })}>
            <option value="line">Linie</option><option value="bar">Balken</option>
          </select></label>
          <label>Umrechnung <select aria-label={`Umrechnung für ${name}`} value={item.transform} onChange={event => update(item.id, { transform: event.target.value as ChartTransform })}>
            {Object.entries(transforms).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select></label>
          {row?.kind === "segment" && !row.total && item.style === "bar" && <label>
            <input type="checkbox" checked={item.stack} onChange={event => update(item.id, { stack: event.target.checked })} /> Stapeln
          </label>}
          <button type="button" className="control" aria-label={`${name} entfernen`} onClick={() =>
            setSetup(previous => ({ ...previous, selections: previous.selections.filter(option => option.id !== item.id) }))
          }>×</button>
        </li>;
      })}
    </ul>}
    {chart.fiscalMismatch && setup.cadence !== "daily" && <p role="status" className="notice">Abweichende Geschäftsjahre. Der Vergleich richtet die Werte nach Kalenderquartal aus.</p>}
    {catalogs.flatMap(catalog => (catalog.warnings ?? []).map(warning =>
      <p role="status" className="notice" key={`${catalog.ticker}:${warning}`}>{catalog.ticker} · {warning}</p>,
    ))}
    {dailyQueries.some(query => query.isPending) && <p role="status">Tageswerte werden geladen …</p>}
    {dailyQueries.map((query, index) => query.isError && <p role="alert" key={dailyKey(dailyRows[index].ticker, dailyRows[index].row)}>{query.error.message}</p>)}
    {[...chart.missing, ...chart.skipped, ...chart.unavailable].map((message, index) => <p role="status" className="notice" key={index}>{message}</p>)}
    {chart.lines.length > 0 && <>
      <ChartActions data={chart} title={chartTitle} tickers={setup.tickers} />
      <ChartPreview data={chart} title={chartTitle} tickers={setup.tickers} />
    </>}
    <TemplateControls setup={namedSetup} apply={template => { setSetup(template); setStackNotice(""); }} />
  </section>;
}
