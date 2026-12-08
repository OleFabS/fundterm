import { BarChart, LineChart } from "echarts/charts";
import { GraphicComponent, GridComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import { init, use, type EChartsCoreOption } from "echarts/core";
import { LabelLayout } from "echarts/features";
import { SVGRenderer } from "echarts/renderers";
import { guideNames, type ChartData, type PlottedPoint } from "./chartData";
import { guideValue, legendLabel, seriesColor } from "../../components/charts/seriesDisplay";
import type { ExportSettings } from "./chartExportSettings";

use([BarChart, LineChart, GraphicComponent, GridComponent, MarkLineComponent, TooltipComponent, LabelLayout, SVGRenderer]);
export { init };

const themes = {
  dark: { background: "#19221b", text: "#e6e8e1", muted: "#a7b2a8", grid: "#354438" },
  light: { background: "#ffffff", text: "#19241c", muted: "#46574b", grid: "#dce5d8" },
};
export type ChartTheme = keyof typeof themes;
export const provenanceLegend = "● Berichtet / bestätigt    ○ Abgeleitet    ◌ Unbestätigt";
export const sourceLine = "Quelle: SEC-Filings, Yahoo · fundterm";
const axisNumber = new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 });

function item(point: PlottedPoint | undefined, color: string, background: string, latestBar: boolean) {
  if (point?.value == null) return { value: null };
  const flagged = point.derived || point.confirmed === false;
  return {
    value: point.value,
    symbolSize: flagged ? 10 : 6,
    itemStyle: {
      color: flagged && !latestBar ? background : color,
      opacity: latestBar ? .8 : 1,
      borderColor: color,
      borderWidth: flagged && !latestBar ? 2 : 0,
      borderType: point.confirmed === false ? "dashed" : "solid",
    },
  };
}

function tooltip(text: string): string {
  return text.replace(/[<>&{}|]/g, character => ({
    "<": "‹", ">": "›", "&": "＆", "{": "(", "}": ")", "|": "¦",
  })[character] ?? character);
}

function exportGraphics(data: ChartData, title: string, settings: ExportSettings, theme: typeof themes.dark) {
  const active = data.lines.filter(line => !line.display?.hidden);
  const columns = settings.width >= 900 ? 2 : 1;
  const rowHeight = 28;
  const footer = 45;
  const maxRows = Math.max(1, Math.floor((settings.height - 155) / (rowHeight * 2)));
  const legendCount = settings.showLegend ? Math.min(active.length, maxRows * columns) : 0;
  const legendHeight = Math.ceil(legendCount / columns) * rowHeight;
  const cellWidth = Math.floor((settings.width - 36) / columns);
  const top = settings.showTitle ? 58 : 31;

  const graphic = [
    ...(settings.showTitle ? [{ type: "text", left: 18, top: 16,
      style: { text: title, font: "600 21px system-ui", fill: theme.text, width: settings.width - 36, overflow: "truncate" },
    }] : []),
    ...active.slice(0, legendCount).map((line, index) => {
      const col = index % columns;
      const row = Math.floor(index / columns);
      const full = data.display ? legendLabel(line, data.display.cadence) : line.name;
      const text = index === legendCount - 1 && legendCount < active.length
        ? `${full} · +${active.length - legendCount}` : full;
      const x = 18 + col * cellWidth;
      const y = footer + legendHeight - (row + 1) * rowHeight;
      return [
        { type: "circle", left: x, bottom: y + 12,
          shape: { r: 4 }, style: { fill: line.display?.color ?? seriesColor(index) } },
        { type: "text", left: x + 13, bottom: y + 4,
          style: { text, font: "11px system-ui", lineHeight: 12, fill: theme.text,
            height: 24, width: cellWidth - 20, overflow: "break", lineOverflow: "truncate" } },
      ];
    }).flat(),
    { type: "text", left: 18, bottom: 28,
      style: { text: provenanceLegend, font: "11px system-ui", fill: theme.muted, width: settings.width - 36, overflow: "truncate" } },
    { type: "text", left: 18, bottom: 10,
      style: { text: sourceLine, font: `${Math.min(11, (settings.width - 36) / 22)}px system-ui`, fill: theme.muted } },
  ];
  return { graphic, top, bottom: footer + legendHeight + 34 };
}

export function chartOptions(data: ChartData, title: string, {
  theme: themeName = "dark", width = 900, image,
}: { theme?: ChartTheme; width?: number; image?: ExportSettings } = {}): EChartsCoreOption {
  const theme = themes[themeName];
  const numberFormat = (decimals: number | undefined) => new Intl.NumberFormat("de-DE", {
    minimumFractionDigits: decimals ?? 0, maximumFractionDigits: decimals ?? 4,
  });
  const formats = new Map(data.lines.map(line => [line, numberFormat(line.decimals ?? data.display?.decimals)]));
  const active = data.lines.filter(line => !line.display?.hidden);
  const axes: { key: string; unit: string; inverse: boolean; color?: string; format: Intl.NumberFormat }[] = [];
  const bars = active.filter(line => line.style === "bar");
  const stacked = bars.some(line => line.stack);
  const groups = new Set(bars.map(line => line.stack && !line.display?.ownAxis
    ? JSON.stringify([line.stack, line.unit, line.scale, line.display?.inverse]) : line.id)).size;
  const categoryCount = Math.max(1, data.categories.length);
  const rightMargin = data.periodEnds ? 68 : 58;
  const axisGap = () => Math.min(60, Math.max(0, width * .4 - rightMargin) / Math.max(axes.length - 1, 1));
  const plotRight = () => rightMargin + axisGap() * Math.max(axes.length - 1, 0);
  const dense = data.periodEnds && (width - rightMargin) / categoryCount < 60;
  const fontSize = image?.labelSize ?? (dense ? 9 : 11);

  function barLabel(line: ChartData["lines"][number], index: number, label: string) {
    if (!data.periodEnds) return label;
    const categoryWidth = (width - 18 - plotRight()) / categoryCount;
    const barWidth = Math.min(42, categoryWidth * .78 / (1.3 * groups - .3));
    const digits = label.replace(/[.,]/g, "").length;
    const labelWidth = fontSize * (digits * .57 + (label.length - digits) * .32);
    if (labelWidth <= barWidth * 1.3) return label;
    if (labelWidth > categoryWidth || axes.length > 1 || line.display?.inverse || stacked) return "";
    // A wide label can sit above adjacent bars when its bar is the tallest in the group.
    const tallest = bars.reduce((best, bar) =>
      (bar.points[index]?.value ?? -Infinity) > (best.points[index]?.value ?? -Infinity) ? bar : best,
    );
    return line === tallest ? label : "";
  }

  const lines = active.map(line => {
    const color = line.display?.color ?? seriesColor(data.lines.indexOf(line));
    const formatted = formats.get(line)!;
    const inverse = line.display?.inverse ?? false;
    const axisKey = line.display?.ownAxis ? line.id : JSON.stringify([line.unit, line.scale, inverse]);
    let axis = axes.findIndex(item => item.key === axisKey);
    if (axis < 0) {
      axis = axes.length;
      axes.push({
        key: axisKey, unit: [line.scale, line.unit].filter(Boolean).join(" "), inverse,
        color: line.display?.ownAxis ? color : undefined,
        format: line.decimals == null ? axisNumber : new Intl.NumberFormat("de-DE", {
          maximumFractionDigits: Math.max(1, line.decimals),
        }),
      });
    }
    const guides = line.display?.guides.flatMap(guide => {
      const value = guideValue(guide, line);
      return value == null ? [] : [{ name: guideNames[guide], yAxis: value }];
    });
    const common = {
      name: line.name, id: line.id, type: line.style, yAxisIndex: axis,
      itemStyle: { color },
      data: line.points.map((point, index) =>
        item(point, color, theme.background, line.style === "bar" && index === data.latestPeriodIndex)),
      label: {
        show: line.display?.labels ?? false, position: inverse ? "bottom" : "top", distance: 4,
        color: image?.labelColor || theme.text, fontSize,
        formatter: ({ value, dataIndex }: { value?: number; dataIndex: number }) => {
          if (value == null) return "";
          const label = formatted.format(value);
          return line.style === "bar" ? barLabel(line, dataIndex, label) : label;
        },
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
      ...(data.periodEnds && { barGap: "30%", barCategoryGap: "22%" }),
    } : {
      ...common, symbol: "circle", showSymbol: true, showAllSymbol: true, connectNulls: false,
      lineStyle: { color, width: line.observation ? 0 : 2 },
    };
  });

  const decoration = image ? exportGraphics(data, title, image, theme) : { graphic: [], top: 29, bottom: 34 };
  return {
    animation: false,
    backgroundColor: theme.background,
    textStyle: { color: theme.text, fontFamily: "system-ui, sans-serif" },
    graphic: decoration.graphic,
    grid: { top: decoration.top, bottom: decoration.bottom, left: 18, right: plotRight() },
    xAxis: { type: "category", data: data.categories, axisLabel: {
      hideOverlap: true, color: theme.muted,
      showMaxLabel: data.latestPeriodIndex === data.categories.length - 1 ? true : undefined,
      formatter: (label: string, index: number) => index === data.latestPeriodIndex ? "{latest|LTM}" : label,
      rich: { latest: { color: theme.text, fontWeight: "bold" } },
    } },
    yAxis: axes.map((axis, index) => ({
      type: "value", name: axis.unit, inverse: axis.inverse, position: "right", offset: index * axisGap(),
      splitLine: { show: index === 0, lineStyle: { color: theme.grid } },
      nameTextStyle: { color: axis.color ?? theme.muted },
      axisLabel: { color: axis.color ?? theme.muted, formatter: (value: number) => axis.format.format(value) },
    })),
    tooltip: {
      trigger: "axis", renderMode: "richText", confine: true,
      formatter: (params: { dataIndex: number }[]) => {
        const index = params[0]?.dataIndex;
        if (index === undefined) return "";
        return [
          [data.categories[index], data.periodEnds?.[index]].filter(Boolean).join(" · "),
          ...active.map(line => {
            const point = line.points[index];
            const status = [
              point?.derived && "abgeleitet",
              point?.confirmed === false && "unbestätigt",
              point?.confirmed === true && "bestätigt",
            ].filter(Boolean).join(", ");
            const value = point?.value == null ? point?.reason ?? "kein Wert"
              : `${formats.get(line)!.format(point.value)} ${[line.scale, line.unit].filter(Boolean).join(" ")}`;
            return tooltip([
              `${line.name} · ${value}`, status, point?.end,
              point?.estimated_end && "Periodenende geschätzt", point?.source, point?.document,
            ].filter(Boolean).join(" · "));
          }),
        ].join("\n");
      },
    },
    series: lines,
  };
}
