import { copy } from "../../text";
import { formatDate, locale } from "../../format";
import { ColorType, LineSeries, createChart, type Time } from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { PricePoint } from "../../api/client";

export default function PriceChart({ points }: { points: PricePoint[] }) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart = createChart(element, {
      localization: { locale, timeFormatter: (time: Time) => typeof time === "number" ? formatDate(time * 1000) :
        formatDate(typeof time === "string" ? time : Date.UTC(time.year, time.month - 1, time.day)) },
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, attributionLogo: true },
    });
    const series = chart.addSeries(LineSeries, { lineWidth: 2 });
    series.setData(points);
    chart.timeScale().fitContent();
    function syncTheme() {
      const css = getComputedStyle(element!);
      const grid = css.getPropertyValue("--border").trim();
      chart.applyOptions({
        layout: { textColor: css.getPropertyValue("--muted").trim() },
        grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      });
      series.applyOptions({ color: css.getPropertyValue("--accent").trim() });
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
