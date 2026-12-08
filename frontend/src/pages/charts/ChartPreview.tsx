import { useEffect, useRef } from "react";
import type { ChartData } from "./chartData";
import { chartOptions, init } from "./chartOptions";

export function ChartPreview({ data, title }: { data: ChartData; title: string }) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current!;
    const chart = init(element, undefined, { renderer: "svg" });
    const refresh = () => chart.setOption(chartOptions(data, title, {
      theme: document.documentElement.dataset.theme === "light" ? "light" : "dark",
      width: element.clientWidth || 900,
    }));
    refresh();
    const resize = new ResizeObserver(() => { chart.resize(); refresh(); });
    const theme = new MutationObserver(refresh);
    resize.observe(element);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => { resize.disconnect(); theme.disconnect(); chart.dispose(); };
  }, [data, title]);
  return <div className="builder-chart" ref={container} role="img" aria-label={title} />;
}
