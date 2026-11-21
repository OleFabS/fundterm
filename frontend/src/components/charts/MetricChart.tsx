import { LineChart } from "echarts/charts";
import { AriaComponent, GridComponent, TooltipComponent } from "echarts/components";
import { init, use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

use([LineChart, AriaComponent, GridComponent, TooltipComponent, CanvasRenderer]);

type Point = { date: string; value: number | null };
export default function MetricChart({ label, unit, points }: {
  label: string;
  unit: string;
  points: Point[];
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current!;
    const chart = init(element);
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(element);
    const colors = getComputedStyle(element);
    const syncTheme = () => {
      chart.setOption({
        textStyle: { color: colors.getPropertyValue("--muted").trim() },
        color: [colors.getPropertyValue("--accent").trim()],
      });
    };
    const theme = new MutationObserver(syncTheme);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    chart.setOption({
      aria: { enabled: true },
      grid: { left: 8, right: 24, top: 30, bottom: 12, containLabel: true },
      tooltip: { trigger: "axis", renderMode: "richText" },
      xAxis: { type: "category", data: points.map(point => point.date) },
      yAxis: { type: "value", name: unit, scale: true },
      series: [{ name: label, type: "line", data: points.map(point => point.value), connectNulls: false }],
    });
    syncTheme();
    return () => {
      theme.disconnect();
      resize.disconnect();
      chart.dispose();
    };
  }, [label, unit, points]);

  return <div className="metric-chart" ref={container} role="img" aria-label={`Zeitreihe: ${label} (${unit})`} />;
}
