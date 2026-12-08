import { useEffect, useRef } from "react";
import type { chartData } from "./chartData";
import { chartOptions, init } from "./chartOptions";

export function ChartPreview({ data, title, tickers }: {
  data: ReturnType<typeof chartData>; title: string; tickers: string[];
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current!;
    const chart = init(element, undefined, { renderer: "svg" });
    chart.setOption(chartOptions(data, title, tickers, new Date()));
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(element);
    return () => { resize.disconnect(); chart.dispose(); };
  }, [data, title, tickers]);
  return <div className="builder-chart" ref={container} role="img" aria-label={title} />;
}
