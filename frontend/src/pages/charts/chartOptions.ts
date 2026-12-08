import { BarChart, LineChart } from "echarts/charts";
import { GraphicComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import { init, use, type EChartsCoreOption } from "echarts/core";
import { LabelLayout } from "echarts/features";
import { SVGRenderer } from "echarts/renderers";
import { guideNames, type ChartData, type PlottedPoint } from "./chartData";
import { guideValue } from "../../components/charts/seriesDisplay";

use([BarChart, LineChart, GraphicComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, LabelLayout, SVGRenderer]);
export { init };

const colors = ["#205bc3", "#9d3e2d", "#007565", "#7640a8", "#9a6500", "#aa3568", "#326278", "#515966"];
const fmt = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 4 });
export const provenanceLegend = "● Berichtet / bestätigt    ○ Abgeleitet    ◌ Unbestätigt";
const dateFormat = new Intl.DateTimeFormat("de-DE");

export function sourceLine(date: Date): string {
  return `Quelle: SEC-Filings, Yahoo; erstellt mit fundterm, ${dateFormat.format(date)}`;
}

function item(point: PlottedPoint | undefined, color: string, background: string) {
  if (point?.value == null) return { value: null };
  return {
    value: point.value,
    symbolSize: point.confirmed === false || point.derived ? 10 : 6,
    itemStyle: {
      color: point.derived || point.confirmed === false ? background : color,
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

export function chartOptions(data: ChartData, title: string, tickers: string[], created: Date, exporting = false): EChartsCoreOption {
  const range = data.categories.length ? `${data.categories[0]} bis ${data.categories.at(-1)}` : "Kein Zeitraum";
  const subtitle = [tickers.join(" · "), data.units.join(" / "), range].filter(Boolean).join("   |   ");
  const palette = data.lines.length <= colors.length ? colors : data.lines.map((_, index) =>
    `hsl(${Math.round(index * 137.508) % 360}, 64%, ${34 + Math.floor(index / 8) * 4}%)`,
  );
  const dashboard = Boolean(data.display) && !exporting;
  const theme = dashboard ? { background: "#19221b", text: "#e6e8e1", muted: "#a7b2a8" }
    : { background: "#ffffff", text: "#182238", muted: "#38465d" };
  const formatted = new Intl.NumberFormat("de-DE", { maximumFractionDigits: data.display?.decimals ?? 4 });
  const active = data.lines.filter(line => !line.display?.hidden);
  const axes: { key: string; unit: string; inverse: boolean; color?: string }[] = [];
  if (!data.display) data.units.forEach(unit => axes.push({ key: unit, unit, inverse: false }));
  const lines = active.map(line => {
    const color = line.display?.color ?? palette[data.lines.indexOf(line)];
    const inverse = line.display?.inverse ?? false;
    const axisKey = line.display?.ownAxis ? line.id : JSON.stringify([line.unit, inverse]);
    let axis = data.display ? axes.findIndex(item => item.key === axisKey) : data.units.indexOf(line.unit);
    if (axis < 0) {
      axis = axes.length;
      axes.push({ key: axisKey, unit: [line.scale, line.unit].filter(Boolean).join(" "), inverse,
        color: line.display?.ownAxis ? color : undefined });
    }
    const guides = line.display?.guides.flatMap(guide => {
      const value = guideValue(guide, line);
      return value == null ? [] : [{ name: guideNames[guide], yAxis: value }];
    });
    const common = {
      name: line.name, id: line.id, type: line.style, yAxisIndex: axis,
      itemStyle: { color },
      data: line.points.map(point => item(point, color, theme.background)),
      label: {
        show: line.display?.labels ?? false, position: inverse ? "bottom" : "top", color: theme.text,
        formatter: ({ value }: { value?: number }) => value == null ? "" : formatted.format(value),
      },
      labelLayout: { hideOverlap: true },
      markLine: {
        symbol: "none", silent: true, lineStyle: { color }, data: guides ?? [],
        label: { color: theme.text, position: "insideEndTop",
          formatter: ({ name, value }: { name: string; value: number }) => `${name} · ${formatted.format(value)}` },
      },
    };
    return line.style === "bar" ? {
      ...common, stack: line.stack ? JSON.stringify([line.stack, axis]) : undefined, stackStrategy: "samesign", barMaxWidth: 42,
    } : {
      ...common, symbol: "circle", showSymbol: true, showAllSymbol: true, connectNulls: false,
      lineStyle: { color, width: line.observation ? 0 : 2 },
    };
  });

  return {
    animation: false,
    backgroundColor: theme.background,
    textStyle: { color: theme.text, fontFamily: "system-ui, sans-serif" },
    graphic: dashboard ? [] : [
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
    legend: { type: "scroll", top: 70, left: 18, right: 18, show: !exporting && !data.display },
    grid: dashboard ? { top: 42, bottom: 42, left: 18, right: Math.min(290, 65 * Math.max(axes.length, 1)) } : { top: exporting ? Math.max(100, 91 + Math.ceil(lines.length / 4) * 16) : 132, bottom: 91, left: 98, right: 98 },
    xAxis: { type: "category", data: data.categories, axisLabel: { hideOverlap: true, color: theme.muted } },
    yAxis: axes.map((axis, index) => ({
      type: "value", name: axis.unit, inverse: axis.inverse, position: dashboard || data.display || index ? "right" : "left",
      offset: data.display ? index * Math.min(60, 210 / Math.max(axes.length - 1, 1)) : 0,
      alignTicks: !data.display, splitLine: { show: index === 0, lineStyle: { color: dashboard ? "#354438" : "#e4e9ef" } },
      nameTextStyle: { color: axis.color ?? theme.muted },
      axisLabel: { color: axis.color ?? theme.muted, formatter: (value: number) =>
      new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 }).format(value),
    } })),
    tooltip: {
      trigger: "axis", renderMode: "richText", confine: true,
      formatter: (params: { dataIndex: number }[]) => {
        const index = params[0]?.dataIndex;
        if (index === undefined) return "";
        return [data.categories[index], ...active.map(line => {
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
