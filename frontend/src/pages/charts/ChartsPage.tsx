import { DateField } from "../../components/ui/DateField";
import { copy } from "../../text";
import { useMemo, useState, type FormEvent } from "react";
import { useQueries, type UseQueryResult } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, type ChartCatalog, type ChartSeries, type ChartTransform } from "../../api/client";
import {
  addSelection, cadences, chartData, dailyKey, kinds, label, MAX_COMPANIES, MAX_LINES,
  matchingSeries, searchSeries, selectionName, tickerInput, transforms, validTicker, type ChartCadence, type ChartSetup, type Selection, type CompanySeriesOptions, type ChartLine,
} from "./chartData";
import { ChartWorkspace } from "../../components/charts/ChartWorkspace";
import { defaultDisplay, seriesColor } from "../../components/charts/seriesDisplay";
import { TemplateControls } from "./TemplateControls";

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
      if (selection.companies?.[catalog.ticker]?.removed) return [];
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
  const comparison = setup.cadence === "daily" ? chartData(setup, catalogs, Object.fromEntries(
    dailyRows.map(({ ticker, row }, index) => [dailyKey(ticker, row), dailyQueries[index].data?.points ?? []]),
  )) : plotted;
  const chart = {
    ...comparison,
    display: { cadence: setup.cadence, decimals: 2 },
    lines: comparison.lines.map(line => {
      const slot = setup.selections.findIndex(item => item.id === line.selectionId);
      const company = setup.tickers.indexOf(line.ticker ?? "");
      const options = setup.selections[slot]?.companies?.[line.ticker ?? ""];
      return { ...line, display: { ...defaultDisplay(seriesColor(slot * MAX_COMPANIES + company)), ...options } };
    }),
  };
  const chartTitle = setup.title.trim() || setup.tickers.map(symbol => {
    const name = catalogs.find(catalog => catalog.ticker === symbol)?.name;
    return name ? `${name} (${symbol})` : symbol;
  }).join(" · ");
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
    setSetup(previous => {
      const existing = previous.selections.find(item => item.id === row.id);
      if (existing) return {
        ...previous,
        selections: previous.selections.map(item => item !== existing ? item : {
          ...item,
          companies: Object.fromEntries(Object.entries(item.companies ?? {}).map(([symbol, options]) =>
            [symbol, { ...options, removed: false }],
          )),
        }),
      };
      return {
        ...previous,
        selections: addSelection(previous.selections, row.id).map(item =>
          item.id === row.id ? { ...item, style: "bar" } : item,
        ),
      };
    });
  }

  function addStack(group: string, unit: string) {
    if (!selectedCatalog || setup.cadence === "daily") return;
    const cadence = setup.cadence;
    const rows = selectedCatalog.series.filter(row => (row.group_key ?? row.group) === group && row.unit === unit &&
      row.points[cadence].some(point => point.stack_component && point.value != null));
    const additions = rows.filter(row => !setup.selections.some(selection => selection.id === row.id));
    const remaining = MAX_LINES - setup.selections.length;
    setStackNotice(additions.length > remaining
      ? copy.incompleteStack(additions.slice(remaining).map(row => row.name).join(", "))
      : "");
    setSetup(previous => {
      const selections = rows.reduce((items, row) => addSelection(items, row.id), previous.selections);
      const ids = new Set(rows.map(row => row.id));
      return {
        ...previous,
        selections: selections.map(item => ids.has(item.id)
          ? {
            ...item, style: "bar", stack: true, transform: "value",
            companies: item.companies && Object.fromEntries(Object.entries(item.companies).map(([ticker, options]) =>
              [ticker, { ...options, style: undefined, removed: false }],
            )),
          } : item),
      };
    });
  }

  function update(id: string, patch: Partial<Selection>) {
    setSetup(previous => ({
      ...previous,
      selections: previous.selections.map(item => item.id === id ? { ...item, ...patch } : item),
    }));
  }

  function removeCompany(symbol: string) {
    setSetup(previous => ({
      ...previous,
      tickers: previous.tickers.filter(item => item !== symbol),
      selections: previous.selections.map(item => ({
        ...item,
        companies: item.companies && Object.fromEntries(Object.entries(item.companies).filter(([ticker]) => ticker !== symbol)),
      })),
    }));
  }

  function updateLine(line: ChartLine, patch: CompanySeriesOptions) {
    const symbol = line.ticker;
    if (!symbol) return;
    setSetup(previous => ({
      ...previous,
      selections: previous.selections.flatMap(item => {
        if (item.id !== line.selectionId) return [item];
        const companies = { ...item.companies, [symbol]: { ...item.companies?.[symbol], ...patch } };
        return previous.tickers.every(ticker => companies[ticker]?.removed) ? [] : [{ ...item, companies }];
      }),
    }));
  }

  const stacks = [...new Map(matches.filter(row => setup.cadence !== "daily" && row.group && !row.total)
    .map(row => [JSON.stringify([row.group_key ?? row.group, row.unit]), row])).values()];

  return <section className="chart-builder" aria-label={copy.chartBuilder}>
    <h1>{copy.companyComparison}</h1>
    {setup.tickers.length > 1 && chart.lines.length > 0 && <ChartWorkspace data={chart} title={chartTitle}
      tickers={setup.tickers} change={updateLine} remove={line => updateLine(line, { removed: true })}
      clear={() => setSetup(previous => ({ ...previous, selections: [] }))} />}
    <div className="builder-controls">
      <form className="builder-fields" onSubmit={addCompany}>
        <label>{copy.ticker} <input value={ticker} onChange={event => setTicker(event.target.value)} placeholder={copy.eGNflx} maxLength={16} /></label>
        <button className="control" disabled={!validTicker(tickerInput(ticker)) || setup.tickers.length >= MAX_COMPANIES}>{copy.addCompany}</button>
      </form>
      {setup.tickers.length > 0 && <ul className="builder-companies" aria-label={copy.companies}>
        {setup.tickers.map((symbol, index) => <li key={symbol}>
          {symbol} <button type="button" className="control" aria-label={`${copy.remove} ${symbol}`} onClick={() => removeCompany(symbol)}>×</button>
          {queries[index].isPending && <small role="status">{copy.loadingSeries}</small>}
          {queries[index].isError && <small role="alert">{queries[index].error?.message}{" "}
            <button type="button" className="control" onClick={() => void queries[index].refetch()}>{copy.tryAgain}</button>
          </small>}
        </li>)}
      </ul>}
      {setup.tickers.length < 2 && <p className="notice">{copy.addAtLeastTwoCompaniesToCompare}</p>}
      <div className="builder-fields">
        <label>{copy.title} <input value={setup.title} onChange={event => setSetup({ ...setup, title: event.target.value })} maxLength={100} /></label>
        <label>{copy.dateRange} <select value={setup.cadence} onChange={event => setSetup({ ...setup, cadence: event.target.value as ChartCadence })}>
          {Object.entries(cadences).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
        <label>{copy.from} <DateField value={setup.start} max={setup.end || undefined} onChange={event => setSetup({ ...setup, start: event.target.value })} /></label>
        <label>{copy.to} <DateField value={setup.end} min={setup.start || undefined} onChange={event => setSetup({ ...setup, end: event.target.value })} /></label>
      </div>
    </div>
    {selectedCatalog && <div className="builder-controls">
      <div className="builder-fields">
        <label>{copy.seriesCatalog} <select value={selectedCatalog.ticker} onChange={event => setPicker(event.target.value)}>
          {catalogs.map(catalog => <option key={catalog.ticker}>{catalog.ticker}</option>)}
        </select></label>
        <label>{copy.searchSeries} <input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
      </div>
      <p className="notice">{setup.selections.length} / {MAX_LINES} {copy.series}</p>
      {stacks.length > 0 && <div className="builder-fields">
        {stacks.map(row => <button key={row.id} type="button" className="control" disabled={setup.selections.length >= MAX_LINES}
          onClick={() => addStack(row.group_key ?? row.group!, row.unit)}>{row.group} ({row.unit}) {copy.stack}</button>)}
      </div>}
      <ul className="builder-results" aria-label={copy.availableSeries}>
        {matches.map(row => {
          const selected = setup.selections.find(item => item.id === row.id);
          const canRestore = selected && Object.values(selected.companies ?? {}).some(options => options.removed);
          return <li key={row.id}><button className="control" type="button"
            disabled={selected ? !canRestore : setup.selections.length >= MAX_LINES}
            onClick={() => addSeries(row)}>{label(row)} <small>{row.unit} · {kinds[row.kind]}</small></button></li>;
        })}
      </ul>
      {stackNotice && <p role="status" className="notice">{stackNotice}</p>}
      {matches.length === 0 && <p className="notice">{copy.noMatchingSeries}</p>}
    </div>}
    {setup.selections.length > 0 && <ul className="builder-selected" aria-label={copy.selectedSeries}>
      {setup.selections.map(item => {
        const row = catalogs.map(catalog => matchingSeries(catalog, item.id)).find(Boolean);
        const name = row ? label(row) : item.label ?? selectionName(item.id);
        return <li key={item.id} className="builder-fields">
          <span>{name}</span>
          <label>{copy.transform} <select aria-label={`${copy.transform} · ${name}`} value={item.transform} onChange={event => update(item.id, { transform: event.target.value as ChartTransform })}>
            {Object.entries(transforms).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select></label>
          <button type="button" className="control" aria-label={`${copy.remove} ${name}`} onClick={() =>
            setSetup(previous => ({ ...previous, selections: previous.selections.filter(option => option.id !== item.id) }))
          }>×</button>
        </li>;
      })}
    </ul>}
    {chart.fiscalMismatch && setup.cadence !== "daily" && <p role="status" className="notice">{copy.fiscalYearsDifferValuesAreAlignedByCalendarQuarter}</p>}
    {catalogs.flatMap(catalog => (catalog.warnings ?? []).map(warning =>
      <p role="status" className="notice" key={`${catalog.ticker}:${warning}`}>{catalog.ticker} · {warning}</p>,
    ))}
    {dailyQueries.some(query => query.isPending) && <p role="status">{copy.loadingDailyValues}</p>}
    {dailyQueries.map((query, index) => query.isError && <p role="alert" key={dailyKey(dailyRows[index].ticker, dailyRows[index].row)}>{query.error.message}</p>)}
    {[...chart.missing, ...chart.skipped, ...chart.unavailable].map((message, index) => <p role="status" className="notice" key={index}>{message}</p>)}
    <TemplateControls setup={namedSetup} apply={template => { setSetup(template); setStackNotice(""); }} />
  </section>;
}
