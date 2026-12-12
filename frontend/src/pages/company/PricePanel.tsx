import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useMemo, useState } from "react";
import { api, type PricePoint } from "../../api/client";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { formatNumber } from "../../format";
import { DailyRatioChart, useRatioOverview } from "./RatiosTab";

const PriceChart = lazy(() => import("../../components/charts/PriceChart"));

export type PriceRange = "1M" | "6M" | "1Y" | "3Y" | "5Y" | "10Y" | "Max";
const priceRanges: PriceRange[] = ["1M", "6M", "1Y", "3Y", "5Y", "10Y", "Max"];

export function filterPricePoints(points: PricePoint[], range: PriceRange): PricePoint[] {
  if (range === "Max" || points.length <= 2) return points;
  const latest = points[points.length - 1]?.time;
  if (!latest) return points;
  const cutoff = new Date(`${latest}T00:00:00Z`);
  if (Number.isNaN(cutoff.getTime())) return points;
  switch (range) {
    case "1M":
      cutoff.setUTCMonth(cutoff.getUTCMonth() - 1);
      break;
    case "6M":
      cutoff.setUTCMonth(cutoff.getUTCMonth() - 6);
      break;
    case "1Y":
      cutoff.setUTCFullYear(cutoff.getUTCFullYear() - 1);
      break;
    case "3Y":
      cutoff.setUTCFullYear(cutoff.getUTCFullYear() - 3);
      break;
    case "5Y":
      cutoff.setUTCFullYear(cutoff.getUTCFullYear() - 5);
      break;
    case "10Y":
      cutoff.setUTCFullYear(cutoff.getUTCFullYear() - 10);
      break;
  }
  const iso = cutoff.toISOString().slice(0, 10);
  const sliced = points.filter((point) => point.time >= iso);
  return sliced.length >= 2 ? sliced : points;
}

export function PricePanel({ ticker }: { ticker: string }) {
  const [series, setSeries] = useState("price");
  const [range, setRange] = useState<PriceRange>("5Y");
  const valuation = useRatioOverview(ticker);
  const multiples = valuation.data?.rows.filter((row) => row.group === copy.valuation) ?? [];
  const active = multiples.find((row) => row.key === series);
  const result = useQuery({
    queryKey: ["prices", ticker],
    queryFn: ({ signal }) => api.prices(ticker, signal),
    refetchInterval: revalidateInterval,
    retry: false,
  });
  const visiblePoints = useMemo(
    () => filterPricePoints(result.data?.points ?? [], range),
    [result.data?.points, range],
  );
  return (
    <section className="chart-panel mb-0" aria-labelledby="price-heading">
      <div className="chart-panel-header">
        <h2 id="price-heading">{active?.name ?? copy.price}</h2>
        <div className="flex flex-wrap items-center gap-2">
          {!active && (
            <div className="segmented" role="group" aria-label={copy.priceRange}>
              {priceRanges.map((item) => (
                <button
                  key={item}
                  type="button"
                  className="control"
                  aria-pressed={range === item}
                  onClick={() => setRange(item)}
                >
                  {item}
                </button>
              ))}
            </div>
          )}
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
            <PriceChart points={visiblePoints} />
          </Suspense>
        </>
      )}
    </section>
  );
}
