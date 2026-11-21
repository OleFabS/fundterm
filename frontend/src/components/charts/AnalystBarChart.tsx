import { BarChart } from "echarts/charts";
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

use([BarChart, AriaComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export type BarSeries = { name: string; values: (number | null)[]; color: string };
export default function AnalystBarChart({ label, categories, series, stacked = false }: {
  label: string; categories: string[]; series: BarSeries[]; stacked?: boolean;
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart = init(element);
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(element);
    const syncTheme = () => {
      const color = getComputedStyle(element).getPropertyValue("--muted").trim();
      chart.setOption({ textStyle: { color }, legend: { textStyle: { color } } });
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
      series: series.map(item => ({
        name: item.name, type: "bar", stack: stacked ? "ratings" : undefined,
        data: item.values, itemStyle: { color: item.color },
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
