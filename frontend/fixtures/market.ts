import type { Analysts, News, Prices } from "../src/api/client";

const freshness = { stale: false, fetched_at: 1767225600 };

export function marketFixture(ticker: string, panel: string): [number, unknown] | undefined {
  const nvda = ticker === "NVDA";
  if (panel === "prices") {
    const initial = nvda ? 130 : 75;
    return [200, {
      ...freshness,
      current_price: initial + 8,
      points: [0, 4, 1, 8].map((delta, index) => ({ time: `2026-01-0${index + 5}`, value: initial + delta })),
    } satisfies Prices];
  }
  if (panel === "analysts") {
    if (!nvda) return [503, { detail: "Yahoo-Analystendaten sind derzeit nicht verfügbar." }];
    return [200, {
      ...freshness,
      targets: { current: 138, low: 120, mean: 165, high: 210 },
      banks: [
        { firm: "Example Bank", date: "2026-01-02", rating: "Buy", action: "up", target: 170, previous_target: 150, change: 20 },
        { firm: "Example Research", date: "2026-01-01", rating: "Hold", action: "main", target: null, previous_target: null, change: null },
      ],
      rating_history: [
        { month: "2025-12", strongBuy: 5, buy: 15, hold: 4, sell: 2, strongSell: 1 },
        { month: "2026-01", strongBuy: 8, buy: 16, hold: 5, sell: 2, strongSell: 0 },
      ],
      consensus: {
        eps: { current_year: { average: 4, low: 3, high: 5, analysts: 25 } },
        revenue: { next_year: { average: 80e9, low: 70e9, high: 90e9, analysts: 20 } },
      },
      earnings_history: [{ date: "2025-12-31", epsActual: 1.3, epsEstimate: 1.1, surprisePercent: .18 }],
    } satisfies Analysts];
  }
  if (panel === "news") {
    const url = "https://news.google.com/rss/articles/example";
    return [200, {
      unavailable_sources: nvda ? [] : ["Yahoo"],
      stale_sources: [],
      articles: [{ title: `${ticker} expands its data center business`, url,
        published_at: "2026-01-13T12:00:00Z", sources: nvda ? ["Google News", "Yahoo"] : ["Google News"],
        source_urls: { "Google News": url, Yahoo: "https://finance.yahoo.com/" } }],
    } satisfies News];
  }
}
