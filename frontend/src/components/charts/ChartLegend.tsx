import { copy } from "../../text";
import { guideNames, type ChartCadence, type ChartGuide, type ChartLine, type SeriesDisplay, type SeriesStyle } from "../../pages/charts/chartData";
import { legendLabel } from "./seriesDisplay";

const iconPaths = {
  line: "M3 16l5-6 4 3 6-7",
  bar: "M4 17v-6h3v6z M9 17V7h3v10z M14 17V3h3v14z",
  stack: "M4 17v-6h4v6z M4 11V7h4v4 M12 17v-8h4v8z M12 9V3h4v6",
  guides: "M3 5h14 M3 10h14 M3 15h14 M6 3v4 M13 8v4 M8 13v4",
  axis: "M4 3v14h13 M4 6h3 M4 10h3 M4 14h3 M10 17v-3 M15 17v-3",
  labels: "M2 5h9l7 7-6 6-10-10z M6 8h.01",
  visible: "M2 10s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5z M12 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0z",
  hidden: "M2 2l16 16 M7 5.5a8 8 0 0 1 3-.5c5 0 8 5 8 5a14 14 0 0 1-2 2.4 M12 14.7a9 9 0 0 1-2 .3c-5 0-8-5-8-5a14 14 0 0 1 2.7-3",
  remove: "M5 5l10 10 M15 5L5 15",
};
const chartStyles = [["line", copy.line], ["bar", copy.bar], ["stack", copy.stackedBar]] as const;

function LegendIcon({ name }: { name: keyof typeof iconPaths }) {
  return <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={iconPaths[name]} />
  </svg>;
}

export type SeriesPatch = Partial<SeriesDisplay> & { style?: SeriesStyle; frequency?: "daily" | "period" };

export function ChartLegend({ lines, cadence, change, remove, clear }: {
  lines: ChartLine[]; cadence: ChartCadence; change: (line: ChartLine, patch: SeriesPatch) => void;
  remove: (line: ChartLine) => void; clear: () => void;
}) {
  return <div className="chart-legend">
    <ul className="chart-series-legend" aria-label={copy.chartLegend}>{lines.map(line => {
      const display = line.display;
      if (!display) return null;
      const style = line.stack ? "stack" : line.style;
      const label = legendLabel(line, cadence);
      const toggleGuide = (guide: ChartGuide) => change(line, {
        guides: display.guides.includes(guide) ? display.guides.filter(item => item !== guide) : [...display.guides, guide],
      });
      return <li key={line.id} data-hidden={display.hidden}>
        <div className="chart-series-description">
          <span className="chart-color" aria-hidden="true" style={{ background: display.color }} />
          <span><span className="chart-series-name">{line.name}</span>{label.slice(line.name.length)}</span>
        </div>
        <div className="chart-series-controls">
          {line.frequency && <div className="segmented chart-frequency" role="group" aria-label={`${copy.chartFrequency} · ${line.name}`}>
            {([["daily", copy.daily], ["period", copy.periodValues]] as const).map(([frequency, label]) =>
              <button type="button" className="control" key={frequency}
                aria-label={`${label} · ${line.name}`} aria-pressed={line.frequency === frequency}
                onClick={() => change(line, { frequency, labels: frequency === "period" })}>{label}</button>,
            )}
          </div>}
          <div className="segmented" role="group" aria-label={`${copy.chartType} · ${line.name}`}>
            {chartStyles.map(([value, name]) => <button key={value} type="button" className="control" title={name}
                aria-label={`${name} · ${line.name}`} aria-pressed={style === value}
                disabled={value !== "line" && (line.frequency === "daily" || line.observation)}
                onClick={() => change(line, { style: value })}><LegendIcon name={value} /></button>)}
          </div>
          <details className="chart-menu"><summary className="control" title={copy.graphingLines} aria-label={`${copy.graphingLines} · ${line.name}`}>
            <LegendIcon name="guides" />
          </summary>
            <div>{Object.entries(guideNames).map(([id, name]) =>
              <label key={id}><input type="checkbox" checked={display.guides.includes(id as ChartGuide)}
                aria-label={`${name} · ${line.name}`} onChange={() => toggleGuide(id as ChartGuide)} /> {name}</label>,
            )}</div>
          </details>
          <details className="chart-menu"><summary className="control" title={copy.axisLabel} aria-label={`${copy.axisLabel} · ${line.name}`}>
            <LegendIcon name="axis" />
          </summary>
            <div>
              <label><input type="checkbox" aria-label={`${copy.ownAxis} · ${line.name}`} checked={display.ownAxis}
                onChange={() => change(line, { ownAxis: !display.ownAxis })} /> {copy.ownAxis}</label>
              <label><input type="checkbox" aria-label={`${copy.invertValues} · ${line.name}`} checked={display.inverse}
                onChange={() => change(line, { inverse: !display.inverse })} /> {copy.invertValues}</label>
            </div>
          </details>
          <button type="button" className="control" title={copy.valueLabels} aria-pressed={display.labels}
            aria-label={`${copy.valueLabels} · ${line.name}`} onClick={() => change(line, { labels: !display.labels })}><LegendIcon name="labels" /></button>
          <button type="button" className="control" title={display.hidden ? copy.show : copy.hide} aria-pressed={!display.hidden}
            aria-label={`${display.hidden ? copy.show : copy.hide} ${line.name}`}
            onClick={() => change(line, { hidden: !display.hidden })}><LegendIcon name={display.hidden ? "hidden" : "visible"} /></button>
          <button type="button" className="control" title={copy.remove} aria-label={`${copy.remove} ${line.name}`}
            onClick={() => remove(line)}><LegendIcon name="remove" /></button>
        </div>
      </li>;
    })}</ul>
    <button className="control chart-clear" type="button" onClick={clear}>{copy.removeAllMetrics}</button>
  </div>;
}
