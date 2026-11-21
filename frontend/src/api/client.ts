export type Settings = { configured: boolean; name?: string };
export type SearchResult = { ticker: string; name: string; cik: string; exchange: string | null };
type Freshness = { stale: boolean; fetched_at: number };
export type Company = SearchResult & Freshness & {
  sic_description?: string | null;
  fiscal_year_end?: string | null;
  foreign_issuer: boolean;
  source: string;
};
export type Statement = "income" | "balance" | "cashflow";
export type FinancialValue = {
  metric: string;
  statement: Statement;
  period: "annual" | "quarter" | "instant";
  fiscal_year: number | null;
  fiscal_quarter: number | null;
  fiscal_year_end: string | null;
  start: string | null;
  end: string;
  filed: string | null;
  namespace: string;
  tag: string;
  unit: string;
  value: number;
  source: string;
  accessions: string[];
  derived: boolean;
  derivation: { operation: "subtract"; periods: [string, string][]; tags: string[] } | null;
};
export type Financials = Freshness & {
  values: FinancialValue[];
  source: string;
  foreign_issuer: boolean;
  quarterly_note: string | null;
  quarterly_stale?: boolean;
  hint: string | null;
};

export type PricePoint = { time: string; value: number };
export type Prices = Freshness & { points: PricePoint[]; current_price: number | null };
export type RatingKey = "strongBuy" | "buy" | "hold" | "sell" | "strongSell";
type Estimate = { average: number | null; low: number | null; high: number | null; analysts: number | null };
export type Analysts = Freshness & {
  targets: Record<"current" | "low" | "mean" | "high", number | null>;
  banks: {
    firm: string; date: string; rating: string | null; action: string | null;
    target: number | null; previous_target: number | null; change: number | null;
  }[];
  rating_history: ({ month: string } & Record<RatingKey, number | null>)[];
  consensus: Record<"eps" | "revenue", Partial<Record<"current_year" | "next_year", Estimate>>>;
  earnings_history: {
    date: string; epsEstimate: number | null; epsActual: number | null; surprisePercent: number | null;
  }[];
};
export type News = {
  articles: { title: string; url: string; published_at: string; sources: string[];
    source_urls: Record<string, string> }[];
  unavailable_sources: string[];
  stale_sources: string[];
};
export type Filings = Freshness & {
  filings: { accessionNumber: string; form: string; filingDate: string; url: string | null }[];
};

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, signal?: AbortSignal, method = "GET", body?: object): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method, signal,
    ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const message = typeof payload?.detail === "string" ? payload.detail : "Anfrage fehlgeschlagen.";
    throw new ApiError(response.status, message);
  }
  return response.json() as Promise<T>;
}

export const api = {
  settings: (signal?: AbortSignal) => request<Settings>("/settings", signal),
  saveSettings: (name: string, email: string) =>
    request<Settings>("/settings", undefined, "POST", { name, email }),
  search: (query: string, signal?: AbortSignal) =>
    request<SearchResult[]>(`/search?q=${encodeURIComponent(query)}`, signal),
  company: (ticker: string, signal?: AbortSignal) =>
    request<Company>(`/company/${encodeURIComponent(ticker)}`, signal),
  financials: (ticker: string, signal?: AbortSignal) =>
    request<Financials>(`/company/${encodeURIComponent(ticker)}/financials`, signal),
  prices: (ticker: string, signal?: AbortSignal) =>
    request<Prices>(`/company/${encodeURIComponent(ticker)}/prices`, signal),
  analysts: (ticker: string, signal?: AbortSignal) =>
    request<Analysts>(`/company/${encodeURIComponent(ticker)}/analysts`, signal),
  news: (ticker: string, signal?: AbortSignal) =>
    request<News>(`/company/${encodeURIComponent(ticker)}/news`, signal),
  filings: (ticker: string, signal?: AbortSignal) =>
    request<Filings>(`/company/${encodeURIComponent(ticker)}/filings`, signal),
  watchlist: (signal?: AbortSignal) => request<string[]>("/watchlist", signal),
  setWatched: (ticker: string, watched: boolean) =>
    request<string[]>("/watchlist", undefined, watched ? "POST" : "DELETE", { ticker }),
};
