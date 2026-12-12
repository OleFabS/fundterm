import { copy } from "../../text";
import { formatDate, locale } from "../../format";
import { AreaSeries, ColorType, createChart, type Time } from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { PricePoint } from "../../api/client";

export default function PriceChart({ points }: { points: PricePoint[] }) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart = createChart(element, {
      localization: {
        locale,
        timeFormatter: (time: Time) =>
          typeof time === "number"
            ? formatDate(time * 1000)
            : formatDate(
                typeof time === "string" ? time : Date.UTC(time.year, time.month - 1, time.day),
              ),
      },
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        attributionLogo: true,
      },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
    });
    const series = chart.addSeries(AreaSeries, { lineWidth: 2 });
    series.setData(points);
    chart.timeScale().fitContent();
    function syncTheme() {
      const css = getComputedStyle(element!);
      const isLight = document.documentElement.dataset.theme === "light";
      const grid = css.getPropertyValue("--border-subtle").trim() || css.getPropertyValue("--border").trim();
      const accent = css.getPropertyValue("--accent").trim();
      chart.applyOptions({
        layout: { textColor: css.getPropertyValue("--muted").trim() },
        grid: {
          vertLines: { color: grid },
          horzLines: { color: grid },
        },
        crosshair: {
          vertLine: { color: css.getPropertyValue("--border").trim() },
          horzLine: { color: css.getPropertyValue("--border").trim() },
        },
      });
      series.applyOptions({
        lineColor: accent,
        topColor: isLight ? "rgba(5, 150, 105, 0.2)" : "rgba(16, 185, 129, 0.24)",
        bottomColor: isLight ? "rgba(5, 150, 105, 0.0)" : "rgba(16, 185, 129, 0.0)",
      });
    }
    syncTheme();
    const observer = new MutationObserver(syncTheme);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [points]);
  return <div className="metric-chart" ref={container} role="img" aria-label={copy.closingPricesOverThePastYear} />;
}
