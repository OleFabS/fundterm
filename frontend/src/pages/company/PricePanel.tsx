import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { api } from "../../api/client";
import { formatValue } from "./financialData";
import { DailyRatioChart, useRatioOverview } from "./RatiosTab";

const PriceChart = lazy(() => import("../../components/charts/PriceChart"));

export function PricePanel({ ticker }: { ticker: string }) {
  const [series, setSeries] = useState("price");
  const valuation = useRatioOverview(ticker);
  const multiples = valuation.data?.rows.filter(row => row.group === "Bewertung") ?? [];
  const active = multiples.find(row => row.key === series);
  const result = useQuery({
    queryKey: ["prices", ticker], queryFn: ({ signal }) => api.prices(ticker, signal), retry: false,
  });
  return <section className="chart-panel" aria-labelledby="price-heading">
    <h2 id="price-heading">{active?.name ?? "Kurs"}</h2>
    {multiples.length > 0 && <select className="control" aria-label="Reihe im Kursgraph"
      value={series} onChange={event => setSeries(event.target.value)}>
      <option value="price">Kurs</option>
      {multiples.map(row => <option value={row.key} key={row.key}>{row.name}</option>)}
    </select>}
    {active ? <DailyRatioChart ticker={ticker} row={active} /> : result.isPending ? <p role="status">Kursdaten werden geladen …</p> :
      result.isError ? <p role="alert">Kursdaten sind derzeit nicht verfügbar.</p> :
      result.data.points.length === 0 ? <p>Keine Kursdaten verfügbar.</p> :
      <>
        <p>{result.data.current_price != null && formatValue(result.data.current_price)} · Yahoo
          {result.data.stale && " · Aus dem Cache"}</p>
        <Suspense fallback={<p role="status">Kursgraph wird geladen …</p>}>
          <PriceChart points={result.data.points} />
        </Suspense>
      </>}
  </section>;
}
