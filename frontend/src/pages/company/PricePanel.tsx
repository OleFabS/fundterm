import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { api } from "../../api/client";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { formatNumber } from "../../format";
import { DailyRatioChart, useRatioOverview } from "./RatiosTab";

const PriceChart = lazy(() => import("../../components/charts/PriceChart"));

export function PricePanel({ ticker }: { ticker: string }) {
  const [series, setSeries] = useState("price");
  const valuation = useRatioOverview(ticker);
  const multiples = valuation.data?.rows.filter((row) => row.group === copy.valuation) ?? [];
  const active = multiples.find((row) => row.key === series);
  const result = useQuery({
    queryKey: ["prices", ticker],
    queryFn: ({ signal }) => api.prices(ticker, signal),
    refetchInterval: revalidateInterval,
    retry: false,
  });
  return (
    <section className="chart-panel mb-0" aria-labelledby="price-heading">
      <div className="chart-panel-header">
        <h2 id="price-heading">{active?.name ?? copy.price}</h2>
        {multiples.length > 0 && (
          <select
            className="control w-auto"
            aria-label={copy.priceChartSeries}
            value={series}
            onChange={(event) => setSeries(event.target.value)}
          >
            <option value="price">{copy.price}</option>
            {multiples.map((row) => (
              <option value={row.key} key={row.key}>
                {row.name}
              </option>
            ))}
          </select>
        )}
      </div>
      {active ? (
        <DailyRatioChart ticker={ticker} row={active} />
      ) : result.isPending ? (
        <p role="status">{copy.loadingPrices}</p>
      ) : result.isError ? (
        <p role="alert">{copy.priceDataIsCurrentlyUnavailable}</p>
      ) : result.data.points.length === 0 ? (
        <p className="description">{copy.noPriceDataAvailable}</p>
      ) : (
        <>
          <p className="price-readout">
            {result.data.current_price != null && (
              <span className="price-readout-value">
                {formatNumber(result.data.current_price, {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}
              </span>
            )}
            <span className="price-readout-meta">
              · Yahoo{result.data.stale && !result.data.refreshing ? ` · ${copy.cached}` : ""}
            </span>
          </p>
          <Suspense fallback={<p role="status">{copy.loadingPriceChart}</p>}>
            <PriceChart points={result.data.points} />
          </Suspense>
        </>
      )}
    </section>
  );
}
