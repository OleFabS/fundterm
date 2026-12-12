import { formatDate, formatPeriod, numberFormatter } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { api, type Analysts, type RatingKey } from "../../api/client";

const AnalystBarChart = lazy(() => import("../../components/charts/AnalystBarChart"));
const number = numberFormatter({ maximumFractionDigits: 2 });
const compact = numberFormatter({ notation: "compact", maximumFractionDigits: 2 });
const signed = numberFormatter({ signDisplay: "exceptZero", maximumFractionDigits: 2 });
const show = (value: number | null | undefined, format = number) => value == null ? "–" : format.format(value);

const ratings: [RatingKey, string, string][] = [
  ["strongBuy", copy.strongBuy, "#27836d"], ["buy", copy.buy, "#50b49a"],
  ["hold", copy.hold, "#a99b62"], ["sell", copy.sell, "#da855c"],
  ["strongSell", copy.strongSell, "#bc514e"],
];

export function TargetRange({ targets }: { targets: Analysts["targets"] }) {
  const markers = [
    [copy.low, targets.low], [copy.consensus, targets.mean], [copy.high, targets.high], [copy.currentPrice, targets.current],
  ] as const;
  const available = markers.filter((marker): marker is [typeof marker[0], number] => marker[1] !== null);
  if (!available.length) return <p>{copy.noPriceTargetsAvailable}</p>;
  const min = Math.min(...available.map(([, value]) => value));
  const max = Math.max(...available.map(([, value]) => value));
  return <div className="target-range" aria-label={copy.priceTargetsAndCurrentPrice}>
    {markers.map(([label, value]) => <div className="target-row" key={label}>
      <span>{label}</span>
      <div className="target-track" aria-hidden="true">
        {value != null && <span className={label === copy.currentPrice ? "target-current" : ""}
          style={{ left: `${max > min ? 100 * (value - min) / (max - min) : 50}%` }} />}
      </div>
      <strong>{show(value)}</strong>
    </div>)}
  </div>;
}

function ConsensusTable({ consensus }: { consensus: Analysts["consensus"] }) {
  const metrics = [["eps", copy.earningsPerShare], ["revenue", copy.totalRevenues]] as const;
  const periods = [["current_year", copy.currentFy], ["next_year", copy.nextFy]] as const;
  return <div className="table-scroll" tabIndex={0} aria-label={copy.consensusEstimates}>
    <table className="financial-table">
      <thead><tr>{[copy.metric, copy.dateRange, copy.mean, copy.low, copy.high, copy.analysts].map(label =>
        <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{metrics.flatMap(([metric, label]) => periods.map(([period, periodLabel]) => {
        const estimate = consensus[metric][period];
        const format = metric === "revenue" ? compact : number;
        return <tr key={`${metric}-${period}`}><th scope="row">{label}</th><td>{periodLabel}</td>
          <td>{show(estimate?.average, format)}</td><td>{show(estimate?.low, format)}</td>
          <td>{show(estimate?.high, format)}</td><td>{show(estimate?.analysts)}</td>
        </tr>;
      }))}</tbody>
    </table>
  </div>;
}

export function AnalystsTab({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["analysts", ticker], queryFn: ({ signal }) => api.analysts(ticker, signal),
    refetchInterval: revalidateInterval,
    retry: false,
  });
  if (result.isPending) return <LoadingStatus label={copy.loadingAnalystData} />;
  if (result.isError) return <p role="alert">{copy.analystDataIsCurrentlyUnavailable}</p>;
  const { targets, banks, rating_history, consensus, earnings_history, stale, refreshing } = result.data;
  return <div className="analyst-panels">
    {stale && !refreshing && <p role="status">{copy.usingCachedAnalystDataFromYahoo}</p>}
    <section className="chart-panel" aria-labelledby="targets-heading">
      <h2 id="targets-heading">{copy.priceTargetRange}</h2>
      <TargetRange targets={targets} />
    </section>
    <section aria-labelledby="banks-heading">
      <h2 id="banks-heading">{copy.bankRatings}</h2>
      {banks.length === 0 ? <p>{copy.noBankRatingsAvailable}</p> :
        <div className="table-scroll" tabIndex={0} aria-label={copy.bankRatings}>
          <table className="financial-table">
            <thead><tr>{[copy.bank, copy.date, copy.rating, copy.priceTarget, copy.previousPriceTarget, copy.change].map(label =>
              <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{banks.map(bank => <tr key={bank.firm}>
              <th scope="row">{bank.firm}</th><td>{formatDate(bank.date)}</td><td>{bank.rating ?? "–"}</td>
              <td>{show(bank.target)}</td><td>{show(bank.previous_target)}</td><td>{show(bank.change, signed)}</td>
            </tr>)}</tbody>
          </table>
        </div>}
    </section>
    <section className="chart-panel" aria-labelledby="ratings-heading">
      <h2 id="ratings-heading">{copy.ratingHistory}</h2>
      {rating_history.length === 0 ? <p>{copy.noRatingHistoryAvailable}</p> :
        <Suspense fallback={<p role="status">{copy.loadingChart}</p>}>
          <AnalystBarChart label={copy.stackedRatingDistribution} stacked
            categories={rating_history.map(row => formatPeriod(row.month))}
            series={ratings.map(([key, name, color]) => ({ name, color, values: rating_history.map(row => row[key]) }))} />
        </Suspense>}
    </section>
    <section aria-labelledby="consensus-heading">
      <h2 id="consensus-heading">{copy.revenueAndEpsConsensus}</h2>
      <ConsensusTable consensus={consensus} />
    </section>
    <section className="chart-panel" aria-labelledby="earnings-heading">
      <h2 id="earnings-heading">{copy.epsBeatMiss}</h2>
      {earnings_history.length === 0 ? <p>{copy.noEpsHistoryAvailable}</p> :
        <Suspense fallback={<p role="status">{copy.loadingChart}</p>}>
          <AnalystBarChart label={copy.actualAndEstimatedEarningsPerShareByQuarter}
            categories={earnings_history.map(row => formatDate(row.date))} series={[
              { name: copy.estimate, color: "#8b94a9", values: earnings_history.map(row => row.epsEstimate) },
              { name: copy.actual, color: "#27836d", values: earnings_history.map(row => row.epsActual) },
            ]} />
        </Suspense>}
    </section>
  </div>;
}
