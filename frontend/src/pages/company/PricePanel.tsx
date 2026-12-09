import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { api } from "../../api/client";
import { formatNumber } from "../../format";
import { DailyRatioChart, useRatioOverview } from "./RatiosTab";

const PriceChart = lazy(() => import("../../components/charts/PriceChart"));

export function PricePanel({ ticker }: { ticker: string }) {
  const [series, setSeries] = useState("price");
  const valuation = useRatioOverview(ticker);
  const multiples = valuation.data?.rows.filter(row => row.group === copy.valuation) ?? [];
  const active = multiples.find(row => row.key === series);
  const result = useQuery({
    queryKey: ["prices", ticker], queryFn: ({ signal }) => api.prices(ticker, signal), retry: false,
  });
  return <section className="chart-panel" aria-labelledby="price-heading">
    <h2 id="price-heading">{active?.name ?? copy.price}</h2>
    {multiples.length > 0 && <select className="control" aria-label={copy.priceChartSeries}
      value={series} onChange={event => setSeries(event.target.value)}>
      <option value="price">{copy.price}</option>
      {multiples.map(row => <option value={row.key} key={row.key}>{row.name}</option>)}
    </select>}
    {active ? <DailyRatioChart ticker={ticker} row={active} /> : result.isPending ? <p role="status">{copy.loadingPrices}</p> :
      result.isError ? <p role="alert">{copy.priceDataIsCurrentlyUnavailable}</p> :
      result.data.points.length === 0 ? <p>{copy.noPriceDataAvailable}</p> :
      <>
        <p>{result.data.current_price != null && formatNumber(result.data.current_price, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} · Yahoo
          {result.data.stale && ` · ${copy.cached}`}</p>
        <Suspense fallback={<p role="status">{copy.loadingPriceChart}</p>}>
          <PriceChart points={result.data.points} />
        </Suspense>
      </>}
  </section>;
}
