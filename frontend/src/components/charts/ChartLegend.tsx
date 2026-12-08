import { guideNames, type ChartCadence, type ChartGuide, type ChartLine, type SeriesDisplay } from "../../pages/charts/chartData";
import { legendLabel } from "./seriesDisplay";

export type SeriesStyle = "line" | "bar" | "stack";
export type SeriesPatch = Partial<SeriesDisplay> & { style?: SeriesStyle };

export function ChartLegend({ lines, cadence, change, remove, clear }: {
  lines: ChartLine[]; cadence: ChartCadence; change: (line: ChartLine, patch: SeriesPatch) => void;
  remove: (line: ChartLine) => void; clear: () => void;
}) {
  return <div className="chart-legend">
    <ul className="chart-series-legend" aria-label="Chart-Legende">{lines.map(line => {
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
          <div className="segmented" role="group" aria-label={`Charttyp für ${line.name}`}>
            {([["line", "Linie", "∿"], ["bar", "Balken", "▥"], ["stack", "Gestapelte Balken", "▦"]] as const)
              .map(([value, name, icon]) => <button key={value} type="button" className="control" title={name}
                aria-label={`${name} für ${line.name}`} aria-pressed={style === value}
                onClick={() => change(line, { style: value })}>{icon}</button>)}
          </div>
          <details className="chart-menu"><summary className="control">Hilfslinien</summary>
            <div>{Object.entries(guideNames).map(([id, name]) =>
              <label key={id}><input type="checkbox" checked={display.guides.includes(id as ChartGuide)}
                aria-label={`${name} für ${line.name}`} onChange={() => toggleGuide(id as ChartGuide)} /> {name}</label>,
            )}</div>
          </details>
          <details className="chart-menu"><summary className="control">Achse</summary>
            <div>
              <label><input type="checkbox" aria-label={`Eigene Achse für ${line.name}`} checked={display.ownAxis}
                onChange={() => change(line, { ownAxis: !display.ownAxis })} /> Eigene Achse</label>
              <label><input type="checkbox" aria-label={`Werte umkehren für ${line.name}`} checked={display.inverse}
                onChange={() => change(line, { inverse: !display.inverse })} /> Werte umkehren</label>
            </div>
          </details>
          <button type="button" className="control" title="Wertbeschriftung" aria-pressed={display.labels}
            aria-label={`Wertbeschriftung für ${line.name}`} onClick={() => change(line, { labels: !display.labels })}>123</button>
          <button type="button" className="control" aria-pressed={!display.hidden}
            aria-label={`${line.name} ${display.hidden ? "einblenden" : "ausblenden"}`}
            onClick={() => change(line, { hidden: !display.hidden })}>{display.hidden ? "Einblenden" : "Ausblenden"}</button>
          <button type="button" className="control" aria-label={`${line.name} entfernen`} onClick={() => remove(line)}>×</button>
        </div>
      </li>;
    })}</ul>
    <button className="control chart-clear" type="button" onClick={clear}>Alle entfernen</button>
  </div>;
}
