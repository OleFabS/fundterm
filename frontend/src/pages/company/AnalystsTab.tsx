import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { api, type Analysts, type RatingKey } from "../../api/client";

const AnalystBarChart = lazy(() => import("../../components/charts/AnalystBarChart"));
const number = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 2 });
const signed = new Intl.NumberFormat("de-DE", { signDisplay: "exceptZero", maximumFractionDigits: 2 });
const show = (value: number | null | undefined, format = number) => value == null ? "–" : format.format(value);

const ratings: [RatingKey, string, string][] = [
  ["strongBuy", "Starker Kauf", "#27836d"], ["buy", "Kauf", "#50b49a"],
  ["hold", "Halten", "#a99b62"], ["sell", "Verkauf", "#da855c"],
  ["strongSell", "Starker Verkauf", "#bc514e"],
];

export function TargetRange({ targets }: { targets: Analysts["targets"] }) {
  const markers = [
    ["Tief", targets.low], ["Konsens", targets.mean], ["Hoch", targets.high], ["Aktueller Kurs", targets.current],
  ] as const;
  const available = markers.filter((marker): marker is [typeof marker[0], number] => marker[1] !== null);
  if (!available.length) return <p>Keine Kursziele verfügbar.</p>;
  const min = Math.min(...available.map(([, value]) => value));
  const max = Math.max(...available.map(([, value]) => value));
  return <div className="target-range" aria-label="Kursziele und aktueller Kurs">
    {markers.map(([label, value]) => <div className="target-row" key={label}>
      <span>{label}</span>
      <div className="target-track" aria-hidden="true">
        {value != null && <span className={label === "Aktueller Kurs" ? "target-current" : ""}
          style={{ left: `${max > min ? 100 * (value - min) / (max - min) : 50}%` }} />}
      </div>
      <strong>{show(value)}</strong>
    </div>)}
  </div>;
}

function ConsensusTable({ consensus }: { consensus: Analysts["consensus"] }) {
  const metrics = [["eps", "Gewinn je Aktie"], ["revenue", "Umsatz"]] as const;
  const periods = [["current_year", "Laufendes GJ"], ["next_year", "Nächstes GJ"]] as const;
  return <div className="table-scroll" tabIndex={0} aria-label="Konsensschätzungen">
    <table className="financial-table">
      <thead><tr>{["Kennzahl", "Zeitraum", "Durchschnitt", "Tief", "Hoch", "Analysten"].map(label =>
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
    queryKey: ["analysts", ticker], queryFn: ({ signal }) => api.analysts(ticker, signal), retry: false,
  });
  if (result.isPending) return <p role="status">Analystendaten werden geladen …</p>;
  if (result.isError) return <p role="alert">Analystendaten sind derzeit nicht verfügbar.</p>;
  const { targets, banks, rating_history, consensus, earnings_history, stale } = result.data;
  return <div className="analyst-panels">
    {stale && <p role="status">Yahoo-Analystendaten aus dem Cache.</p>}
    <section className="chart-panel" aria-labelledby="targets-heading">
      <h2 id="targets-heading">Kursziel-Spanne</h2>
      <TargetRange targets={targets} />
    </section>
    <section aria-labelledby="banks-heading">
      <h2 id="banks-heading">Ratings pro Bank</h2>
      {banks.length === 0 ? <p>Keine Bank-Ratings verfügbar.</p> :
        <div className="table-scroll" tabIndex={0} aria-label="Ratings pro Bank">
          <table className="financial-table">
            <thead><tr>{["Bank", "Datum", "Rating", "Kursziel", "Vorheriges Kursziel", "Änderung"].map(label =>
              <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{banks.map(bank => <tr key={bank.firm}>
              <th scope="row">{bank.firm}</th><td>{bank.date}</td><td>{bank.rating ?? "–"}</td>
              <td>{show(bank.target)}</td><td>{show(bank.previous_target)}</td><td>{show(bank.change, signed)}</td>
            </tr>)}</tbody>
          </table>
        </div>}
    </section>
    <section className="chart-panel" aria-labelledby="ratings-heading">
      <h2 id="ratings-heading">Rating-Verlauf</h2>
      {rating_history.length === 0 ? <p>Keine Rating-Historie verfügbar.</p> :
        <Suspense fallback={<p role="status">Graph wird geladen …</p>}>
          <AnalystBarChart label="Gestapelte Rating-Verteilung" stacked
            categories={rating_history.map(row => row.month)}
            series={ratings.map(([key, name, color]) => ({ name, color, values: rating_history.map(row => row[key]) }))} />
        </Suspense>}
    </section>
    <section aria-labelledby="consensus-heading">
      <h2 id="consensus-heading">Umsatz- und EPS-Konsens</h2>
      <ConsensusTable consensus={consensus} />
    </section>
    <section className="chart-panel" aria-labelledby="earnings-heading">
      <h2 id="earnings-heading">EPS Beat/Miss</h2>
      {earnings_history.length === 0 ? <p>Keine EPS-Historie verfügbar.</p> :
        <Suspense fallback={<p role="status">Graph wird geladen …</p>}>
          <AnalystBarChart label="Tatsächlicher Gewinn je Aktie und Schätzung je Quartal"
            categories={earnings_history.map(row => row.date)} series={[
              { name: "Schätzung", color: "#8b94a9", values: earnings_history.map(row => row.epsEstimate) },
              { name: "Tatsächlich", color: "#27836d", values: earnings_history.map(row => row.epsActual) },
            ]} />
        </Suspense>}
    </section>
  </div>;
}
