import {
  ArrowUpDown,
  ChartColumn,
  ChartColumnStacked,
  ChartLine,
  Eye,
  EyeOff,
  SlidersHorizontal,
  Tag,
  Trash2,
  X,
} from "lucide-react";
import { copy } from "../../text";
import {
  guideNames,
  type ChartCadence,
  type ChartGuide,
  type ChartLine as ChartSeriesLine,
  type SeriesDisplay,
  type SeriesStyle,
} from "../../pages/charts/chartData";
import { legendLabel } from "./seriesDisplay";

const chartStyles = [
  ["line", copy.line, ChartLine],
  ["bar", copy.bar, ChartColumn],
  ["stack", copy.stackedBar, ChartColumnStacked],
] as const;

export type SeriesPatch = Partial<SeriesDisplay> & {
  style?: SeriesStyle;
  frequency?: "daily" | "period";
};

export function ChartLegend({
  lines,
  cadence,
  change,
  remove,
  clear,
}: {
  lines: ChartSeriesLine[];
  cadence: ChartCadence;
  change: (line: ChartSeriesLine, patch: SeriesPatch) => void;
  remove: (line: ChartSeriesLine) => void;
  clear: () => void;
}) {
  return (
    <div className="chart-legend">
      <ul className="chart-series-legend" aria-label={copy.chartLegend}>
        {lines.map((line) => {
          const display = line.display;
          if (!display) return null;
          const style = line.stack ? "stack" : line.style;
          const label = legendLabel(line, cadence);
          const toggleGuide = (guide: ChartGuide) =>
            change(line, {
              guides: display.guides.includes(guide)
                ? display.guides.filter((item) => item !== guide)
                : [...display.guides, guide],
            });
          return (
            <li key={line.id} data-hidden={display.hidden}>
              <div className="chart-series-description">
                <span
                  className="chart-color"
                  aria-hidden="true"
                  style={{ background: display.color }}
                />
                <span>
                  <span className="chart-series-name">{line.name}</span>
                  {label.slice(line.name.length)}
                </span>
              </div>
              <div className="chart-series-controls">
                {line.frequency && (
                  <div
                    className="segmented chart-frequency"
                    role="group"
                    aria-label={`${copy.chartFrequency} · ${line.name}`}
                  >
                    {(
                      [
                        ["daily", copy.daily],
                        ["period", copy.periodValues],
                      ] as const
                    ).map(([frequency, freqLabel]) => (
                      <button
                        type="button"
                        className="control"
                        key={frequency}
                        aria-label={`${freqLabel} · ${line.name}`}
                        aria-pressed={line.frequency === frequency}
                        onClick={() =>
                          change(line, { frequency, labels: frequency === "period" })
                        }
                      >
                        {freqLabel}
                      </button>
                    ))}
                  </div>
                )}
                <div
                  className="segmented"
                  role="group"
                  aria-label={`${copy.chartType} · ${line.name}`}
                >
                  {chartStyles.map(([value, name, Icon]) => (
                    <button
                      key={value}
                      type="button"
                      className="control"
                      title={name}
                      aria-label={`${name} · ${line.name}`}
                      aria-pressed={style === value}
                      disabled={value !== "line" && (line.frequency === "daily" || line.observation)}
                      onClick={() => change(line, { style: value })}
                    >
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  ))}
                </div>
                <details className="chart-menu">
                  <summary
                    className="control"
                    title={copy.graphingLines}
                    aria-label={`${copy.graphingLines} · ${line.name}`}
                  >
                    <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                  </summary>
                  <div>
                    {Object.entries(guideNames).map(([id, name]) => (
                      <label key={id}>
                        <input
                          type="checkbox"
                          checked={display.guides.includes(id as ChartGuide)}
                          aria-label={`${name} · ${line.name}`}
                          onChange={() => toggleGuide(id as ChartGuide)}
                        />{" "}
                        {name}
                      </label>
                    ))}
                  </div>
                </details>
                <details className="chart-menu">
                  <summary
                    className="control"
                    title={copy.axisLabel}
                    aria-label={`${copy.axisLabel} · ${line.name}`}
                  >
                    <ArrowUpDown className="h-3.5 w-3.5" aria-hidden="true" />
                  </summary>
                  <div>
                    <label>
                      <input
                        type="checkbox"
                        aria-label={`${copy.ownAxis} · ${line.name}`}
                        checked={display.ownAxis}
                        onChange={() => change(line, { ownAxis: !display.ownAxis })}
                      />{" "}
                      {copy.ownAxis}
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        aria-label={`${copy.invertValues} · ${line.name}`}
                        checked={display.inverse}
                        onChange={() => change(line, { inverse: !display.inverse })}
                      />{" "}
                      {copy.invertValues}
                    </label>
                  </div>
                </details>
                <button
                  type="button"
                  className="control"
                  title={copy.valueLabels}
                  aria-pressed={display.labels}
                  aria-label={`${copy.valueLabels} · ${line.name}`}
                  onClick={() => change(line, { labels: !display.labels })}
                >
                  <Tag className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="control"
                  title={display.hidden ? copy.show : copy.hide}
                  aria-pressed={!display.hidden}
                  aria-label={`${display.hidden ? copy.show : copy.hide} ${line.name}`}
                  onClick={() => change(line, { hidden: !display.hidden })}
                >
                  {display.hidden ? (
                    <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
                  ) : (
                    <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                </button>
                <button
                  type="button"
                  className="control"
                  title={copy.remove}
                  aria-label={`${copy.remove} ${line.name}`}
                  onClick={() => remove(line)}
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      <button className="control chart-clear" type="button" onClick={clear}>
        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        {copy.removeAllMetrics}
      </button>
    </div>
  );
}
