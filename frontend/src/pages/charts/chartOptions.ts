import { BarChart, LineChart } from "echarts/charts";
import { GraphicComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use, type EChartsCoreOption } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import type { chartData, PlottedPoint } from "./chartData";

use([BarChart, LineChart, GraphicComponent, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);
export { init };

const colors = ["#205bc3", "#9d3e2d", "#007565", "#7640a8", "#9a6500", "#aa3568", "#326278", "#515966"];
const fmt = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 4 });
export const provenanceLegend = "● Berichtet / bestätigt    ○ Abgeleitet    ◌ Unbestätigt";
const dateFormat = new Intl.DateTimeFormat("de-DE");

export function sourceLine(date: Date): string {
  return `Quelle: SEC-Filings, Yahoo; erstellt mit fundterm, ${dateFormat.format(date)}`;
}

function item(point: PlottedPoint | undefined, color: string) {
  if (point?.value == null) return { value: null };
  return {
    value: point.value,
    symbolSize: point.confirmed === false || point.derived ? 10 : 6,
    itemStyle: {
      color: point.derived || point.confirmed === false ? "#ffffff" : color,
      borderColor: color,
      borderWidth: point.confirmed === false || point.derived ? 2 : 0,
      borderType: point.confirmed === false ? "dashed" : "solid",
    },
  };
}

function tooltip(text: string): string {
  return text.replace(/[<>&{}|]/g, character => ({
    "<": "‹", ">": "›", "&": "＆", "{": "(", "}": ")", "|": "¦",
  })[character] ?? character);
}

export function chartOptions(data: ReturnType<typeof chartData>, title: string, tickers: string[], created: Date, exporting = false): EChartsCoreOption {
  const range = data.categories.length ? `${data.categories[0]} bis ${data.categories.at(-1)}` : "Kein Zeitraum";
  const subtitle = [tickers.join(" · "), data.units.join(" / "), range].filter(Boolean).join("   |   ");
  const palette = data.lines.length <= colors.length ? colors : data.lines.map((_, index) =>
    `hsl(${Math.round(index * 137.508) % 360}, 64%, ${34 + Math.floor(index / 8) * 4}%)`,
  );
  const lines = data.lines.map((line, index) => {
    const color = palette[index];
    const common = {
      name: line.name, id: line.id, type: line.style, yAxisIndex: data.units.indexOf(line.unit),
      itemStyle: { color },
      data: line.points.map(point => item(point, color)),
    };
    return line.style === "bar" ? {
      ...common, stack: line.stack, stackStrategy: "all", barMaxWidth: 42,
    } : {
      ...common, symbol: "circle", showSymbol: true, showAllSymbol: true, connectNulls: false,
      lineStyle: { color, width: line.observation ? 0 : 2 },
    };
  });

  return {
    animation: false,
    backgroundColor: "#ffffff",
    textStyle: { color: "#182238", fontFamily: "system-ui, sans-serif" },
    graphic: [
      ...(exporting ? data.lines.map((line, index) => {
        const col = index % 4;
        const row = Math.floor(index / 4);
        return {
          type: "text", left: 18 + col * 295, top: 72 + row * 16,
          style: {
            text: `● ${line.name}`, font: "11px system-ui", fill: palette[index],
            width: 281, overflow: "truncate",
          },
        };
      }) : []),
      { type: "text", left: 18, top: 14, style: { text: title, font: "600 21px system-ui", fill: "#182238" } },
      { type: "text", left: 18, top: 47, style: { text: subtitle, font: "13px system-ui", fill: "#38465d" } },
      { type: "text", left: 18, bottom: 38, style: { text: provenanceLegend, font: "13px system-ui", fill: "#38465d" } },
      { type: "text", left: 18, bottom: 16, style: { text: sourceLine(created), font: "12px system-ui", fill: "#38465d" } },
    ],
    legend: { type: "scroll", top: 70, left: 18, right: 18, show: !exporting },
    grid: { top: exporting ? Math.max(100, 91 + Math.ceil(lines.length / 4) * 16) : 132, bottom: 91, left: 98, right: 98 },
    xAxis: { type: "category", data: data.categories, axisLabel: { hideOverlap: true } },
    yAxis: data.units.map((unit, index) => ({ type: "value", name: unit, position: index ? "right" : "left", alignTicks: true, axisLabel: { formatter: (value: number) =>
      new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 }).format(value),
    } })),
    tooltip: {
      trigger: "axis", renderMode: "richText", confine: true,
      formatter: (params: { dataIndex: number }[]) => {
        const index = params[0]?.dataIndex;
        if (index === undefined) return "";
        return [data.categories[index], ...data.lines.map(line => {
          const point = line.points[index];
          const status = [
            point?.derived && "abgeleitet",
            point?.confirmed === false && "unbestätigt",
            point?.confirmed === true && "bestätigt",
          ].filter(Boolean).join(", ");
          const value = point?.value == null ? point?.reason ?? "kein Wert" : `${fmt.format(point.value)} ${line.unit}`;
          return tooltip([
            `${line.name} · ${value}`, status, point?.end,
            point?.estimated_end && "Periodenende geschätzt", point?.source, point?.document,
          ].filter(Boolean).join(" · "));
        })].join("\n");
      },
    },
    series: lines,
  };
}
