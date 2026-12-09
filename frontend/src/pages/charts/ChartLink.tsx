import { copy } from "../../text";
import type { RatioCadence } from "../../api/client";

export function ChartLink({ ticker, id, cadence }: { ticker: string; id: string; cadence: RatioCadence }) {
  const params = new URLSearchParams({ ticker, series: id, cadence });
  return <a className="chart-link" href={`/charts?${params}`}>{copy.chart}</a>;
}
