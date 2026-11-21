import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { api } from "../../api/client";
import { formatValue } from "./financialData";

const PriceChart = lazy(() => import("../../components/charts/PriceChart"));

export function PricePanel({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["prices", ticker], queryFn: ({ signal }) => api.prices(ticker, signal), retry: false,
  });
  return <section className="chart-panel" aria-labelledby="price-heading">
    <h2 id="price-heading">Kurs</h2>
    {result.isPending ? <p role="status">Kursdaten werden geladen …</p> :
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
