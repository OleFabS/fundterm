import { formatDate, formatNumber, formatPeriod } from "../../format";
import { copy } from "../../text";
import { LineChart, ScatterChart } from "echarts/charts";
import { AriaComponent, GridComponent, TooltipComponent } from "echarts/components";
import { init, use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

use([LineChart, ScatterChart, AriaComponent, GridComponent, TooltipComponent, CanvasRenderer]);

type Point = { date: string; value: number | null };
export default function MetricChart({
  label,
  unit,
  points,
  discrete = false,
}: {
  label: string;
  unit: string;
  points: Point[];
  discrete?: boolean;
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current!;
    const chart = init(element);
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(element);
    const syncTheme = () => {
      const colors = getComputedStyle(element);
      const muted = colors.getPropertyValue("--muted").trim();
      const border = colors.getPropertyValue("--border").trim();
      const surface = colors.getPropertyValue("--surface").trim();
      const text = colors.getPropertyValue("--text").trim();
      const accent = colors.getPropertyValue("--accent").trim();
      chart.setOption({
        textStyle: { color: muted },
        color: [accent],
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
      grid: { left: 8, right: 24, top: 30, bottom: 12, containLabel: true },
      tooltip: {
        trigger: discrete ? "item" : "axis",
        renderMode: "richText",
        valueFormatter: (value: unknown) =>
          typeof value === "number" ? formatNumber(value) : String(value ?? ""),
      },
      xAxis: discrete
        ? { type: "time", axisLabel: { formatter: (value: number) => formatDate(value) } }
        : { type: "category", data: points.map((point) => formatPeriod(point.date)) },
      yAxis: { type: "value", name: unit, scale: true },
      series: discrete
        ? [
            {
              name: label,
              type: "scatter",
              symbolSize: 8,
              data: points
                .filter((point) => point.value != null)
                .map((point) => [point.date, point.value]),
            },
          ]
        : [
            {
              name: label,
              type: "line",
              smooth: 0.15,
              symbolSize: 6,
              lineStyle: { width: 2.25 },
              data: points.map((point) => point.value),
              connectNulls: false,
            },
          ],
    });
    syncTheme();
    return () => {
      theme.disconnect();
      resize.disconnect();
      chart.dispose();
    };
  }, [label, unit, points, discrete]);

  return (
    <div
      className="metric-chart"
      ref={container}
      role="img"
      aria-label={`${copy.timeSeries}: ${label} (${unit})`}
    />
  );
}
