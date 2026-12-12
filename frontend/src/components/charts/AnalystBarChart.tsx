import { BarChart } from "echarts/charts";
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

use([BarChart, AriaComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export type BarSeries = { name: string; values: (number | null)[]; color: string };
export default function AnalystBarChart({
  label,
  categories,
  series,
  stacked = false,
}: {
  label: string;
  categories: string[];
  series: BarSeries[];
  stacked?: boolean;
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart = init(element);
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(element);
    const syncTheme = () => {
      const css = getComputedStyle(element);
      const color = css.getPropertyValue("--muted").trim();
      const border = css.getPropertyValue("--border").trim();
      const surface = css.getPropertyValue("--surface").trim();
      const text = css.getPropertyValue("--text").trim();
      chart.setOption({
        textStyle: { color },
        legend: { textStyle: { color } },
        tooltip: {
          backgroundColor: surface,
          borderColor: border,
          textStyle: { color: text },
        },
        xAxis: { axisLine: { lineStyle: { color: border } }, axisTick: { show: false } },
        yAxis: {
          splitLine: { lineStyle: { color: border, type: "dashed", opacity: 0.6 } },
        },
      });
    };
    const theme = new MutationObserver(syncTheme);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    chart.setOption({
      aria: { enabled: true },
      legend: { type: "scroll" },
      grid: { left: 10, right: 18, top: 48, bottom: 28, outerBoundsMode: "same" },
      tooltip: { trigger: "axis", renderMode: "richText" },
      xAxis: { type: "category", data: categories },
      yAxis: { type: "value" },
      series: series.map((item) => ({
        name: item.name,
        type: "bar",
        stack: stacked ? "ratings" : undefined,
        data: item.values,
        itemStyle: {
          color: item.color,
          borderRadius: stacked ? 0 : [4, 4, 0, 0],
        },
      })),
    });
    syncTheme();
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [categories, series, stacked]);
  return <div className="metric-chart" ref={container} role="img" aria-label={label} />;
}
