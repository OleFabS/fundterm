import { formatDate, formatMonthYear, formatPeriod, numberFormatter } from "../../format";
import { copy } from "../../text";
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
  dark: { background: "#111114", text: "#fafafa", muted: "#a1a1aa", grid: "#27272a" },
  light: { background: "#ffffff", text: "#09090b", muted: "#64748b", grid: "#e2e8f0" },
};
export type ChartTheme = keyof typeof themes;
export const provenanceLegend = copy.provenanceLegend;
export const sourceLine = copy.sourceSecFilingsYahooFundterm;
export const watermarkLine = copy.exportWatermark;
const axisNumber = numberFormatter({ notation: "compact", maximumFractionDigits: 1 });

const barGap = .75;
const categoryGap = .16;
const maxBarWidth = 42;

function item(point: PlottedPoint | undefined, color: string, background: string, bar: boolean, latest: boolean) {
  if (point?.value == null) return { value: null };
  const unconfirmed = point.confirmed === false;
  const estimate = Boolean(point.estimate);
  const outlined = unconfirmed || (!bar && (point.derived || estimate));
  return {
    value: point.value,
    symbolSize: outlined || point.derived ? 10 : 6,
    itemStyle: {
      color: outlined ? background : color,
      opacity: estimate && bar ? .45 : bar && point.derived && !unconfirmed ? .82 : latest && bar ? .92 : 1,
      borderColor: color,
      borderWidth: outlined || (estimate && bar) ? 2 : 0,
      borderType: unconfirmed || estimate ? "dashed" : "solid",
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
    { type: "text", right: 18, bottom: 10,
      style: {
        text: settings.width >= 560 ? watermarkLine : copy.exportWatermarkShort,
        font: "500 11px ui-monospace, SFMono-Regular, Menlo, monospace",
        fill: theme.muted,
        opacity: 0.72,
      } },
  ];
  return { graphic, top, bottom: footer + legendHeight + 34 };
}

function dailyAxisTicks(categories: string[], width: number) {
  const monthStarts = new Map<number, number>();
  for (const [index, day] of categories.entries()) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) continue;
    const month = Number(day.slice(0, 4)) * 12 + Number(day.slice(5, 7)) - 1;
    if (!monthStarts.has(month)) monthStarts.set(month, index);
  }
  const months = [...monthStarts.keys()];
  const span = (months.at(-1) ?? 0) - (months[0] ?? 0) + 1;
  const target = Math.max(2, Math.floor((width - 86) / 72));
  const step = [1, 2, 3, 6, 12, 24, 36, 60].find(interval => span / interval <= target) ?? 120;
  const ticks = new Set([...monthStarts].filter(([month]) => month % step === 0).map(([, index]) => index));
  if (!ticks.size && monthStarts.size) ticks.add(monthStarts.values().next().value!);
  return (index: number) => ticks.has(index);
}

export function chartOptions(data: ChartData, title: string, {
  theme: themeName = "dark", width = 900, image,
}: { theme?: ChartTheme; width?: number; image?: ExportSettings } = {}) {
  const theme = themes[themeName];
  const numberFormat = (decimals: number | undefined) => numberFormatter({
    minimumFractionDigits: decimals ?? 0, maximumFractionDigits: decimals ?? 4,
  });
  const formats = new Map(data.lines.map(line => [line, numberFormat(line.decimals ?? data.display?.decimals)]));
  const active = data.lines.filter(line => !line.display?.hidden);
  const axes: { key: string; unit: string; inverse: boolean; color?: string; format: Intl.NumberFormat }[] = [];
  const bars = active.filter(line => line.style === "bar");
  const axisKey = (line: ChartData["lines"][number]) => line.display?.ownAxis
    ? line.id : JSON.stringify([line.unit, line.scale, line.display?.inverse ?? false]);
  const groupKey = (line: ChartData["lines"][number]) => line.stack
    ? JSON.stringify([line.stack, axisKey(line)]) : line.id;
  const groups = [...new Set(bars.map(groupKey))];
  const categoryCount = Math.max(1, data.categories.length);
  const rightMargin = data.periodEnds ? 68 : 58;
  const axisGap = () => Math.min(60, Math.max(0, width * .4 - rightMargin) / Math.max(axes.length - 1, 1));
  const plotRight = () => rightMargin + axisGap() * Math.max(axes.length - 1, 0);
  const fontSize = image?.labelSize ?? 11;
  const smallFont = Math.min(8, fontSize);
  const compactFont = Math.min(7, smallFont);

  function barLabel(line: ChartData["lines"][number], index: number, label: string) {
    if (!data.periodEnds) return label;
    const point = line.points[index];
    if (point?.value == null) return "";
    const value = point.value;
    const categoryWidth = (width - 18 - plotRight()) / categoryCount;
    const barWidth = Math.min(maxBarWidth,
      categoryWidth * (1 - categoryGap) / (groups.length + (groups.length - 1) * barGap));
    const stride = barWidth * (1 + barGap);
    const slot = groups.indexOf(groupKey(line));
    const digits = label.replace(/[.,]/g, "").length;
    const labelWidth = digits * .57 + (label.length - digits) * .32;
    const inverse = line.display?.inverse;
    function fits(size: number) {
      const reach = (labelWidth * size + barWidth) / 2 + 1;
      if (reach > categoryWidth) return false;
      return bars.every(other => {
        const otherSlot = groups.indexOf(groupKey(other));
        if (otherSlot === slot && other !== line && bars.indexOf(other) > bars.indexOf(line)) {
          const stackedValue = other.points[index]?.value;
          if (stackedValue && Math.sign(stackedValue) === Math.sign(value)) return false;
        }
        // Check the adjacent categories as well as neighboring bars in this category.
        return [-1, 0, 1].every(offset => {
          if (offset === 0 && otherSlot === slot) return true;
          const otherValue = other.points[index + offset]?.value;
          if (otherValue == null || Math.abs(offset * categoryWidth + (otherSlot - slot) * stride) >= reach) return true;
          return !line.stack && !other.stack && !inverse && axisKey(other) === axisKey(line)
            && Math.max(0, otherValue) < Math.max(0, value);
        });
      });
    }
    if (fits(fontSize)) return label;
    if (fits(smallFont)) return `{small|${label}}`;
    return fits(compactFont) ? `{compact|${label}}` : "";
  }

  const lines = active.map(line => {
    const color = line.display?.color ?? seriesColor(data.lines.indexOf(line));
    const formatted = formats.get(line)!;
    const inverse = line.display?.inverse ?? false;
    const key = axisKey(line);
    let axis = axes.findIndex(item => item.key === key);
    if (axis < 0) {
      axis = axes.length;
      axes.push({
        key, unit: [line.scale, line.unit].filter(Boolean).join(" "), inverse,
        color: line.display?.ownAxis ? color : undefined,
        format: line.decimals == null ? axisNumber : numberFormatter({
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
        item(point, color, theme.background, line.style === "bar", index === data.latestPeriodIndex)),
      label: {
        show: line.display?.labels ?? false, position: inverse ? "bottom" : "top", distance: 6,
        color: image?.labelColor || theme.text, fontSize, fontWeight: 500,
        rich: { small: { fontSize: smallFont }, compact: { fontSize: compactFont } },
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
      ...common,
      itemStyle: { color, borderRadius: line.stack ? 0 : [3, 3, 0, 0] },
      stack: line.stack ? JSON.stringify([line.stack, axis]) : undefined, stackStrategy: "samesign", barMaxWidth: maxBarWidth,
      ...(data.periodEnds && { barGap: `${barGap * 100}%`, barCategoryGap: `${categoryGap * 100}%` }),
    } : {
      ...common, symbol: "circle", showSymbol: line.cadence !== "daily", showAllSymbol: true,
      connectNulls: line.cadence === "daily" && active.some(other => other.cadence !== "daily"),
      lineStyle: { color, width: line.observation ? 0 : 2 },
    };
  });

  const daily = data.display?.cadence === "daily" || active.some(line => line.cadence === "daily");
  const dailyTicks = daily ? dailyAxisTicks(data.categories, width) : undefined;
  const decoration = image ? exportGraphics(data, title, image, theme) : { graphic: [], top: 29, bottom: 34 };
  return {
    animation: false,
    backgroundColor: theme.background,
    textStyle: { color: theme.text, fontFamily: "system-ui, sans-serif" },
    graphic: decoration.graphic,
    grid: { top: decoration.top, bottom: decoration.bottom, left: 18, right: plotRight() },
    xAxis: { type: "category", data: data.categories,
      axisTick: dailyTicks ? { interval: dailyTicks, alignWithLabel: true } : undefined,
      axisLabel: {
        hideOverlap: true, color: theme.muted, interval: dailyTicks,
        showMaxLabel: !daily && data.latestPeriodIndex === data.categories.length - 1 ? true : undefined,
        formatter: (label: string, index: number) => {
          if (daily && /^\d{4}-\d{2}-\d{2}$/.test(label)) return formatMonthYear(label);
          if (index === data.latestPeriodIndex) return "{latest|LTM}";
          const formatted = formatPeriod(label);
          return formatted.endsWith("(E)") ? `{estimate|${formatted}}` : formatted;
        },
        rich: {
          latest: { color: theme.text, fontWeight: "bold" },
          estimate: { color: theme.muted, fontStyle: "italic" },
        },
      },
    },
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
        const dateLabel = formatPeriod(data.categories[index]);
        const endLabel = formatDate(data.periodEnds?.[index]);
        return [
          [...new Set([dateLabel, endLabel].filter(Boolean))].join(" · "),
          ...active.map(line => {
            const point = line.points[index];
            const status = [
              point?.estimate && copy.analystEstimate,
              point?.estimate && point.analysts != null && copy.analystsCount(point.analysts),
              point?.derived && copy.derived,
              point?.confirmed === false && copy.unconfirmed,
              point?.confirmed === true && copy.confirmed,
            ].filter(Boolean).join(", ");
            const value = point?.value == null ? point?.reason ?? copy.noValue
              : `${formats.get(line)!.format(point.value)}${point.derived ? " †" : ""} ${[line.scale, line.unit].filter(Boolean).join(" ")}`;
            return tooltip([
              `${line.name} · ${value}`, status, formatDate(point?.end),
              point?.estimated_end && copy.periodEndEstimated, point?.source, point?.document,
              point?.convention, line.formula,
            ].filter(Boolean).join(" · "));
          }),
        ].join("\n");
      },
    },
    series: lines,
  } satisfies EChartsCoreOption;
}
