import { copy } from "../text";
import type { ChartTemplate } from "../pages/charts/chartTemplates";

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
  period: "annual" | "quarter" | "instant" | "ltm";
  fiscal_year: number | null;
  fiscal_quarter: number | null;
  fiscal_year_end: string | null;
  start: string | null;
  end: string;
  filed: string | null;
  namespace: string | null;
  tag: string | null;
  unit: string;
  value: number;
  source: string;
  accessions: string[];
  derived: boolean;
  derivation: { operation: "subtract" | "ltm" | "formula"; formula?: string; periods?: [string | null, string][]; tags?: (string | null)[] } | null;
};
export type SegmentValue = FinancialValue & {
  namespace: string;
  tag: string;
  axis: string | null;
  member: string | null;
  parent?: string | null;
  fixed_axis: string | null;
  fixed_member: string | null;
};
type SegmentRow = { member: string | null; parent?: string | null; label: string; values: SegmentValue[] };
export type SegmentBlock = {
  title: string;
  group_key?: string;
  tag: string;
  axis: string;
  fixed_axis: string | null;
  fixed_member: string | null;
  rows: SegmentRow[];
  total: SegmentRow;
  warning: string | null;
  mismatches: (SegmentValue & { difference: number })[];
};
export type Segments = Freshness & { blocks: SegmentBlock[] };
export type Financials = Freshness & {
  values: FinancialValue[];
  ltm?: { end: string; values: FinancialValue[] } | null;
  source: string;
  foreign_issuer: boolean;
  quarterly_note: string | null;
  quarterly_stale?: boolean;
  hint: string | null;
};

export type RatioCadence = "annual" | "quarter" | "ltm";
export type ChartTransform = "value" | "growth" | "margin" | "per_share";
export type ChartValue = {
  value: number | null;
  source: string;
  derived: boolean;
  confirmed: boolean | null;
  reason: string | null;
  accessions: string[];
};
export type ChartPoint = ChartValue & {
  end: string;
  calendar_quarter: string;
  status?: string;
  document?: string;
  document_url?: string | null;
  quote?: string;
  estimated_end?: boolean;
  stack_component?: boolean;
  conversions: Partial<Record<Exclude<ChartTransform, "value"> | "asset_share" | "quarter_growth", ChartValue & { unit: string }>>;
  reported_period?: string;
  tag?: string | null;
  namespace?: string | null;
  derivation?: FinancialValue["derivation"];
  inputs?: RatioInput[];
  basis_start?: string | null;
  basis_end?: string | null;
  convention?: string | null;
  quote_end?: string | null;
  axis?: string;
  member?: string;
  fixed_axis?: string;
  fixed_member?: string;
};
export type ForwardHorizon = "current_fy" | "next_fy" | "ntm";
export type ChartSeries = {
  id: string;
  kind: "financial" | "segment" | "kpi" | "ratio";
  name: string;
  unit: string;
  group?: string;
  group_key?: string;
  statement?: Statement;
  section?: string;
  formula?: string;
  total?: boolean;
  order?: number | null;
  parent?: string | null;
  observation?: boolean;
  current?: ChartPoint;
  consensus?: Partial<Record<ForwardHorizon, ChartPoint & { fiscal_end: string | null }>>;
  daily?: boolean;
  points: Record<RatioCadence, ChartPoint[]>;
};
export type ChartCatalog = {
  ticker: string;
  name?: string | null;
  fiscal_year_end: string | null;
  series: ChartSeries[];
  warnings?: string[];
  financial_notes?: Partial<Pick<Financials, "stale" | "fetched_at" | "quarterly_note" | "quarterly_stale" | "hint">>;
};
export type RatioInput = {
  key?: string;
  name?: string;
  metric?: string;
  value: number;
  unit: string;
  source: string;
  start?: string | null;
  end?: string | null;
  filed?: string | null;
  tag?: string;
  namespace?: string;
  accessions?: (string | null)[];
  formula?: string;
  derivation?: FinancialValue["derivation"];
  weight?: number;
  analysts?: number | null;
  observed?: string;
  availability?: string;
  components?: RatioInput[];
};
export type RatioPoint = { end: string; convention?: string; basis_start?: string | null; basis_end?: string | null; value: number | null; reason: string | null; derived: boolean };
export type RatioCellData = RatioPoint & { inputs: RatioInput[] };
export type RatioDefinition = { key: string; name: string; group: string; unit: string; formula: string };
export type RatioOverviewData = { rows: RatioDefinition[]; current: Record<string, RatioCellData> };
export type RatioTable = {
  columns: string[];
  rows: (RatioDefinition & { cells: RatioCellData[] })[];
  current: Record<string, RatioCellData>;
  forward: Record<string, RatioCellData[]>;
  stale: boolean;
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

export type KpiEntry = { name: string; unit: string };
export type KpiStatus = "bestaetigt" | "unbestaetigt" | "nicht_berichtet" | "fehlgeschlagen";
export type KpiValue = {
  name: string;
  period: string;
  value: number | null;
  unit: string;
  status: KpiStatus;
  document: string | null;
  quote: string | null;
  start_offset: number | null;
  end_offset: number | null;
  model: string | null;
  prompt_version: string | null;
};
export type KpiJob = {
  ticker: string; state: string; done: number; total: number; errors: string[];
  filing: { form: string; accession: string } | null;
  period: string | null;
};
export type KpiView = {
  ticker: string;
  cik: string;
  entries: KpiEntry[];
  values: KpiValue[];
  job: KpiJob | null;
  llm_configured: boolean;
  llm_unavailable_reason: string | null;
};
export type KpiSource = { text: string };
export type FilingEvidence = {
  accession: string;
  url: string | null;
  matched: boolean;
  match_kind: "ixbrl_tag" | "quote" | "cell" | "none";
  excerpt_html: string;
  text: string | null;
};

export type InsiderTransaction = {
  date: string;
  filing_date: string;
  insider: string;
  role: string;
  code: string;
  action: string;
  acquired_disposed: string;
  shares: number | null;
  price: number | null;
  value: number | null;
  shares_after: number | null;
  accession: string;
  url: string;
};
export type InstitutionalHolder = {
  holder: string;
  shares: number | null;
  date_reported: string | null;
  pct_held: number | null;
  value: number | null;
  pct_change: number | null;
};
export type OwnershipData = {
  ticker: string;
  insiders: InsiderTransaction[];
  institutions: InstitutionalHolder[];
  major_holders: {
    insiders_pct: number | null;
    institutions_pct: number | null;
    institutions_float_pct: number | null;
    institutions_count: number | null;
  };
  events: {
    earnings_dates: string[];
    eps_estimate: number | null;
    revenue_estimate: number | null;
    ex_dividend_date: string | null;
    dividend_date: string | null;
  };
  stale: boolean;
  warnings: string[];
};

export type ScreenerScope = "all" | "watchlist" | "peers";
export type ScreenerMetricDef = { key: string; name: string; group: string; unit: string };
export type ScreenerRow = {
  ticker: string;
  name: string;
  cik: string;
  sic_description: string;
  currency: string;
  watched: boolean;
  metrics: Record<string, number | null>;
};
export type ScreenerResponse = {
  metrics: ScreenerMetricDef[];
  default_columns: string[];
  rows: ScreenerRow[];
  total_loaded: number;
};

export type LlmProviderKey = "chatgpt" | "openrouter" | "gemini" | "anthropic" | "openai" | "claude";
export type LlmChoice = { key: LlmProviderKey; label: string };
export type LlmSettings = {
  provider: LlmProviderKey | null;
  base_url: string | null;
  model: string | null;
  has_api_key: boolean;
  chatgpt_signed_in?: boolean;
  openrouter_connected?: boolean;
  choices: LlmChoice[];
  available: boolean;
  reason: string | null;
  claude_model: string;
  claude_effort: string;
};
export type LlmUpdate = {
  provider: LlmProviderKey | null;
  base_url: string | null;
  model: string | null;
  api_key: string | null;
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
    const message = typeof payload?.detail === "string" ? payload.detail : copy.requestFailed;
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
  segments: (ticker: string, signal?: AbortSignal) =>
    request<Segments>(`/company/${encodeURIComponent(ticker)}/segments`, signal),
  chartTemplates: (signal?: AbortSignal) => request<ChartTemplate[]>("/chart-templates", signal),
  saveChartTemplate: (template: ChartTemplate) =>
    request<ChartTemplate>("/chart-templates", undefined, "POST", template),
  chartDaily: (ticker: string, key: string, signal?: AbortSignal) =>
    request<{ points: ChartPoint[] }>(`/company/${encodeURIComponent(ticker)}/chart-series/daily?key=${encodeURIComponent(key)}`, signal),
  chartSeries: (ticker: string, signal?: AbortSignal) =>
    request<ChartCatalog>(`/company/${encodeURIComponent(ticker)}/chart-series`, signal),
  ratios: (ticker: string, cadence: RatioCadence, signal?: AbortSignal) =>
    request<RatioTable>(`/company/${encodeURIComponent(ticker)}/ratios?cadence=${cadence}`, signal),
  ratioOverview: (ticker: string, signal?: AbortSignal) =>
    request<RatioOverviewData>(`/company/${encodeURIComponent(ticker)}/ratios/overview`, signal),
  dailyRatio: (ticker: string, key: string, signal?: AbortSignal) =>
    request<{ points: RatioPoint[] }>(`/company/${encodeURIComponent(ticker)}/ratios/daily?key=${encodeURIComponent(key)}`, signal),
  prices: (ticker: string, signal?: AbortSignal) =>
    request<Prices>(`/company/${encodeURIComponent(ticker)}/prices`, signal),
  analysts: (ticker: string, signal?: AbortSignal) =>
    request<Analysts>(`/company/${encodeURIComponent(ticker)}/analysts`, signal),
  ownership: (ticker: string, signal?: AbortSignal) =>
    request<OwnershipData>(`/company/${encodeURIComponent(ticker)}/ownership`, signal),
  news: (ticker: string, signal?: AbortSignal) =>
    request<News>(`/company/${encodeURIComponent(ticker)}/news`, signal),
  filings: (ticker: string, signal?: AbortSignal) =>
    request<Filings>(`/company/${encodeURIComponent(ticker)}/filings`, signal),
  watchlist: (signal?: AbortSignal) => request<string[]>("/watchlist", signal),
  screener: (
    params: {
      scope?: ScreenerScope;
      tickers?: string;
      q?: string;
      sort?: string;
      dir?: "asc" | "desc";
      filters?: string[];
    },
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams();
    if (params.scope) query.set("scope", params.scope);
    if (params.tickers) query.set("tickers", params.tickers);
    if (params.q) query.set("q", params.q);
    if (params.sort) query.set("sort", params.sort);
    if (params.dir) query.set("dir", params.dir);
    for (const item of params.filters ?? []) query.append("filter", item);
    return request<ScreenerResponse>(`/screener?${query}`, signal);
  },
  setWatched: (ticker: string, watched: boolean) =>
    request<string[]>("/watchlist", undefined, watched ? "POST" : "DELETE", { ticker }),
  kpis: (ticker: string, signal?: AbortSignal) =>
    request<KpiView>(`/company/${encodeURIComponent(ticker)}/kpis`, signal),
  proposeKpis: (ticker: string) =>
    request<{ entries: KpiEntry[]; source: "template" | "model"; reason: string }>(`/company/${encodeURIComponent(ticker)}/kpis/propose`, undefined, "POST", {}),
  saveKpiList: (ticker: string, entries: KpiEntry[]) =>
    request<{ entries: KpiEntry[] }>(`/company/${encodeURIComponent(ticker)}/kpis/list`, undefined, "POST", { entries }),
  extractKpis: (ticker: string, body: { entries?: KpiEntry[]; quarters?: number; only?: string[] }) =>
    request<KpiJob>(`/company/${encodeURIComponent(ticker)}/kpis/extract`, undefined, "POST", body),
  kpiSource: (ticker: string, accession: string, signal?: AbortSignal) =>
    request<KpiSource>(
      `/company/${encodeURIComponent(ticker)}/kpis/document?accession=${encodeURIComponent(accession)}`,
      signal,
    ),
  evidence: (
    ticker: string,
    params: { accession: string; quote?: string; tag?: string; value?: number; label?: string },
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams({ accession: params.accession });
    if (params.quote) query.set("quote", params.quote);
    if (params.tag) query.set("tag", params.tag);
    if (params.value !== undefined) query.set("value", String(params.value));
    if (params.label) query.set("label", params.label);
    return request<FilingEvidence>(`/company/${encodeURIComponent(ticker)}/evidence?${query}`, signal);
  },
  llm: (signal?: AbortSignal) => request<LlmSettings>("/llm", signal),
  saveLlm: (body: LlmUpdate) => request<LlmSettings>("/llm", undefined, "POST", body),
  llmModels: (baseUrl: string, provider?: Exclude<LlmProviderKey, "claude">) => {
    const params = provider && provider !== "openai"
      ? new URLSearchParams({ provider })
      : new URLSearchParams({ base_url: baseUrl });
    return request<{ models: string[] }>(`/llm/models?${params}`);
  },
  testLlm: (body: LlmUpdate) => request<{ ok: boolean }>("/llm/test", undefined, "POST", body),
  startChatGptLogin: () => request<{ auth_url: string }>("/llm/chatgpt/start", undefined, "POST", {}),
  logoutChatGpt: () => request<LlmSettings>("/llm/chatgpt/logout", undefined, "POST", {}),
  startOpenRouterLogin: () => request<{ auth_url: string }>("/llm/openrouter/start", undefined, "POST", {}),
  logoutOpenRouter: () => request<LlmSettings>("/llm/openrouter/logout", undefined, "POST", {}),
};
