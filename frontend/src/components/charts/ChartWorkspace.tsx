import { copy } from "../../text";
import { LoadingStatus } from "../ui/LoadingStatus";
import type { ChartData, ChartLine } from "../../pages/charts/chartData";
import { ChartActions } from "../../pages/charts/ChartActions";
import { ChartPreview } from "../../pages/charts/ChartPreview";
import { ChartLegend, type SeriesPatch } from "./ChartLegend";

export function ChartWorkspace({ data, title, tickers, change, remove, clear, loadingDaily = false, dailyError }: {
  data: ChartData; title: string; tickers: string[];
  loadingDaily?: boolean; dailyError?: string;
  change: (line: ChartLine, patch: SeriesPatch) => void; remove: (line: ChartLine) => void; clear: () => void;
}) {
  if (!data.display) return null;
  const visible = data.lines.filter(line => !line.display?.hidden);
  return <section className="chart-workspace" aria-label={copy.chartBuilder}>
    <div className="chart-workspace-header">
      <ChartActions data={data} title={title} tickers={tickers} />
    </div>
    {loadingDaily && <LoadingStatus label={copy.loadingDailyValues} />}
    {dailyError && <p role="alert">{dailyError}</p>}
    {visible.some(line => line.points.some(point => point?.value != null))
      ? <ChartPreview data={data} title={title} />
      : !loadingDaily && !dailyError && <p className="notice" role="status">{copy.noVisibleValuesInTheSelectedDateRange}</p>}
    <ChartLegend lines={data.lines} cadence={data.display.cadence} change={change} remove={remove} clear={clear} />
  </section>;
}
