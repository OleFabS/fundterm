import { DateField } from "../../components/ui/DateField";
import { copy } from "../../text";
import { useMemo, useState, type FormEvent } from "react";
import { useQueries, type UseQueryResult } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, type ChartCatalog, type ChartSeries, type ChartTransform } from "../../api/client";
import {
  addSelection, cadences, chartData, dailyKey, label, MAX_COMPANIES, MAX_LINES,
  matchingSeries, selectionName, tickerInput, transforms, validTicker, type ChartCadence, type ChartSetup, type Selection, type CompanySeriesOptions, type ChartLine,
} from "./chartData";
import { ChartWorkspace } from "../../components/charts/ChartWorkspace";
import { CompanyPicker } from "../../components/search/CompanyPicker";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval, RevalidationBar } from "../../components/ui/RevalidationBar";
import { defaultDisplay, seriesColor } from "../../components/charts/seriesDisplay";
import { SeriesPicker } from "./SeriesPicker";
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
  const [stackNotice, setStackNotice] = useState("");
  const { results: queries, catalogs } = useQueries({
    combine: catalogResults,
    queries: setup.tickers.map(symbol => ({
      queryKey: ["chart-series", symbol],
      queryFn: ({ signal }: { signal: AbortSignal }) => api.chartSeries(symbol, signal),
      staleTime: 300_000,
      refetchInterval: revalidateInterval,
    })),
  });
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

  function addTicker(raw: string) {
    const symbol = tickerInput(raw);
    if (!validTicker(symbol) || setup.tickers.length >= MAX_COMPANIES || setup.tickers.includes(symbol)) return;
    setSetup(previous => ({ ...previous, tickers: [...previous.tickers, symbol] }));
    setTicker("");
  }

  function addCompany(event: FormEvent) {
    event.preventDefault();
    addTicker(ticker);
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

  function addStack(catalog: ChartCatalog, group: string, unit: string) {
    if (setup.cadence === "daily") return;
    const cadence = setup.cadence;
    const rows = catalog.series.filter(row => (row.group_key ?? row.group) === group && row.unit === unit &&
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

  const pendingTickers = setup.tickers.filter((_, index) => queries[index].isPending);
  const revalidatingTickers = catalogs.filter(catalog => catalog.refreshing).map(catalog => catalog.ticker);
  const failedQueries = setup.tickers
    .map((symbol, index) => ({ symbol, query: queries[index] }))
    .filter(({ query }) => query.isError);

  return <section className="chart-builder" aria-label={copy.chartBuilder}>
    <div className="chart-top-bars">
      <SeriesPicker
        catalogs={catalogs}
        selections={setup.selections}
        cadence={setup.cadence}
        onAddSeries={addSeries}
        onAddStack={addStack}
        onReset={() => { setSetup(previous => ({ ...previous, selections: [] })); setStackNotice(""); }}
      />
      <form className="chart-company-form" onSubmit={addCompany}>
        <CompanyPicker
          value={ticker}
          onChange={setTicker}
          onSelect={result => addTicker(result.ticker)}
          onReset={() => setSetup(previous => ({ ...previous, tickers: [] }))}
          showReset={setup.tickers.length > 0}
          disabled={setup.tickers.length >= MAX_COMPANIES}
          placeholder={copy.addCompanies}
          ariaLabel={copy.addCompanies}
          excludeTickers={setup.tickers}
        />
      </form>
    </div>

    {setup.tickers.length > 0 && <ul className="chart-company-pills" aria-label={copy.companies}>
      {setup.tickers.map(symbol => {
        const name = catalogs.find(catalog => catalog.ticker === symbol)?.name;
        return <li key={symbol} className="company-pill">
          <span>{name ? `${name} (${symbol})` : symbol}</span>
          <button type="button" className="pill-remove" aria-label={`${copy.remove} ${symbol}`} onClick={() => removeCompany(symbol)}>×</button>
        </li>;
      })}
    </ul>}

    {pendingTickers.length > 0 && (
      <LoadingStatus label={`${copy.loadingSeries} (${pendingTickers.join(", ")})`} compact />
    )}
    <RevalidationBar
      active={revalidatingTickers.length > 0}
      label={revalidatingTickers.length > 1
        ? `${copy.checkingForNewData} (${revalidatingTickers.join(", ")})`
        : copy.checkingForNewData}
    />
    {failedQueries.map(({ symbol, query }) => (
      <p key={symbol} role="alert" className="chart-error-line">
        {symbol}: {query.error?.message}{" "}
        <button type="button" className="control" onClick={() => void query.refetch()}>{copy.tryAgain}</button>
      </p>
    ))}

    {setup.selections.length > 0 && <ul className="chart-selected-bar" aria-label={copy.selectedSeries}>
      {setup.selections.map(item => {
        const row = catalogs.map(catalog => matchingSeries(catalog, item.id)).find(Boolean);
        const name = row ? label(row) : item.label ?? selectionName(item.id);
        return <li key={item.id} className="selected-series-pill">
          <span className="selected-series-name">{name}</span>
          <select
            aria-label={`${copy.transform} · ${name}`}
            value={item.transform}
            onChange={event => update(item.id, { transform: event.target.value as ChartTransform })}
          >
            {Object.entries(transforms).map(([id, labelText]) => <option key={id} value={id}>{labelText}</option>)}
          </select>
          <button
            type="button"
            className="pill-remove"
            aria-label={`${copy.remove} ${name}`}
            onClick={() => setSetup(previous => ({ ...previous, selections: previous.selections.filter(option => option.id !== item.id) }))}
          >×</button>
        </li>;
      })}
    </ul>}

    <div className="chart-controls-strip">
      <div className="segmented" role="group" aria-label={copy.dateRange}>
        {(Object.entries(cadences) as [ChartCadence, string][]).map(([id, name]) => (
          <button
            key={id}
            type="button"
            className="control"
            aria-pressed={setup.cadence === id}
            onClick={() => setSetup({ ...setup, cadence: id })}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="chart-date-fields">
        <label><span>{copy.from}</span><DateField value={setup.start} max={setup.end || undefined} onChange={event => setSetup({ ...setup, start: event.target.value })} /></label>
        <label><span>{copy.to}</span><DateField value={setup.end} min={setup.start || undefined} onChange={event => setSetup({ ...setup, end: event.target.value })} /></label>
        <label className="chart-title-field"><span>{copy.title}</span><input value={setup.title} placeholder={copy.imageTitle} onChange={event => setSetup({ ...setup, title: event.target.value })} maxLength={100} /></label>
      </div>
    </div>

    {stackNotice && <p role="status" className="notice">{stackNotice}</p>}

    {setup.tickers.length > 0 && chart.lines.length > 0 ? (
      <ChartWorkspace
        data={chart}
        title={chartTitle}
        tickers={setup.tickers}
        change={updateLine}
        remove={line => updateLine(line, { removed: true })}
        clear={() => setSetup(previous => ({ ...previous, selections: [] }))}
      />
    ) : (
      <p className="notice">{setup.tickers.length < 2 ? copy.addAtLeastTwoCompaniesToCompare : copy.searchMetricsSegmentsKpis}</p>
    )}

    {chart.fiscalMismatch && setup.cadence !== "daily" && <p role="status" className="notice">{copy.fiscalYearsDifferValuesAreAlignedByCalendarQuarter}</p>}
    {catalogs.flatMap(catalog => (catalog.warnings ?? []).map(warning =>
      <p role="status" className="notice" key={`${catalog.ticker}:${warning}`}>{catalog.ticker} · {warning}</p>,
    ))}
    {dailyQueries.some(query => query.isPending) && <LoadingStatus label={copy.loadingDailyValues} />}
    {dailyQueries.map((query, index) => query.isError && <p role="alert" key={dailyKey(dailyRows[index].ticker, dailyRows[index].row)}>{query.error.message}</p>)}
    {[...chart.missing, ...chart.skipped, ...chart.unavailable].map((message, index) => <p role="status" className="notice" key={index}>{message}</p>)}
    <TemplateControls setup={namedSetup} apply={template => { setSetup(template); setStackNotice(""); }} />
  </section>;
}
