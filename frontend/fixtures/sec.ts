import { marketFixture } from "./market";
import type { Company, Financials, FinancialValue, Statement } from "../src/api/client";

const issuers = [
  { ticker: "NVDA", name: "NVIDIA Corporation", cik: "0001045810", exchange: "Nasdaq" },
  { ticker: "NET", name: "Cloudflare, Inc.", cik: "0001477333", exchange: "NYSE" },
  { ticker: "NFLX", name: "Netflix, Inc.", cik: "0001065280", exchange: "Nasdaq" },
  { ticker: "AAPL", name: "Apple Inc.", cik: "0000320193", exchange: "Nasdaq" },
  { ticker: "ASML", name: "ASML Holding N.V.", cik: "0000937966", exchange: "Nasdaq" },
  { ticker: "NBIS", name: "Nebius Group N.V.", cik: "0001513845", exchange: "Nasdaq" },
];

const freshness = { stale: false, fetched_at: 1767225600 };
const accessions = ["0000000000-25-000001"];

function fixtures(company: Company): Financials {
  const apple = company.ticker === "AAPL";
  const [priorEnd, annualEnd, quarterEnd, quarterStart, prefixEnd] = apple
    ? ["2024-09-28", "2025-09-27", "2025-06-28", "2025-06-29", "2025-06-28"]
    : ["2024-12-31", "2025-12-31", "2025-09-30", "2025-10-01", "2025-09-30"];
  const annualStart = apple ? "2024-09-29" : "2025-01-01";
  const base: Pick<FinancialValue, "filed" | "namespace" | "unit" | "source" | "accessions" | "derived" | "derivation"> = {
    filed: "2026-02-01", namespace: company.foreign_issuer ? "ifrs-full" : "us-gaap",
    unit: company.ticker === "ASML" ? "EUR" : "USD", source: "SEC",
    accessions, derived: false, derivation: null,
  };
  const rows: [Statement, string, string, number][] = [
    ["income", "revenue", "Revenue", 38_000_000_000],
    ["income", "net_income", "NetIncomeLoss", 7_000_000_000],
    ["balance", "assets", "Assets", 53_000_000_000],
    ["balance", "cash", "CashAndCashEquivalents", 8_000_000_000],
    ["cashflow", "operating_cash_flow", "NetCashProvidedByUsedInOperatingActivities", 8_500_000_000],
    ["cashflow", "financing_cash_flow", "NetCashProvidedByUsedInFinancingActivities", 0],
  ];
  const values = rows.flatMap(([statement, metric, tag, value]): FinancialValue[] => {
    const instant = statement === "balance";
    const annual: FinancialValue = {
      ...base, statement, metric, tag, value, fiscal_year: 2025,
      fiscal_quarter: instant ? 4 : null, fiscal_year_end: annualEnd, end: annualEnd,
      start: instant ? null : annualStart, period: instant ? "instant" : "annual",
    };
    const prior = { ...annual, value: value * .8, fiscal_year: 2024, fiscal_year_end: priorEnd, end: priorEnd,
      start: instant ? null : apple ? "2023-10-01" : "2024-01-01" };
    if (company.foreign_issuer) {
      const years = metric === "net_income" ? [annual] : [prior, annual];
      if (company.ticker !== "NBIS") return years;
      return [...years, { ...annual, end: quarterEnd, start: null, period: "quarter",
        fiscal_quarter: 3, source: "Yahoo", namespace: "yahoo", accessions: [],
        filed: null, value: value / 5 }];
    }
    const quarter: FinancialValue = {
      ...annual, end: quarterEnd, start: instant ? null : apple ? "2025-03-30" : "2025-07-01",
      fiscal_quarter: 3, value: value / 4, period: instant ? "instant" : "quarter",
    };
    const fourth: FinancialValue = {
      ...quarter, end: annualEnd, start: quarterStart, fiscal_quarter: 4, derived: true,
      accessions: [...accessions, "0000000000-25-000002"],
      derivation: { operation: "subtract", periods: [[annualStart, annualEnd], [annualStart, prefixEnd]], tags: [tag, tag] },
    };
    return [prior, annual, ...(metric === "net_income" ? [] : [quarter]), ...(instant ? [] : [fourth])];
  });
  return {
    ...freshness, values, source: "SEC", foreign_issuer: company.foreign_issuer, hint: null,
    quarterly_note: company.ticker === "ASML"
      ? "Quartalswerte aus Yahoo bzw. 6-K folgen in einem späteren Meilenstein." : null,
  };
}

export function fixtureApi(startConfigured: boolean) {
  let settings = { configured: startConfigured, name: "Fixture" };
  const watched = new Set<string>();
  let llm: unknown = { provider: null, base_url: null, model: null, has_api_key: false,
    choices: [{ key: "openai", label: "OpenAI-kompatibler Endpunkt" }] };
  const kpiValues = [
    {
      name: "Gross Bookings", period: "2026-Q3", value: 59_819_000_000, unit: "USD",
      status: "bestaetigt", document: "0001543151-26-000039",
      quote: "Gross Bookings | $ | 49,740 | $ | 59,819",
      start_offset: 10, end_offset: 47, model: "Fixture", prompt_version: "kpi-extract-1",
    },
    {
      name: "Gross Bookings", period: "2026-Q2", value: 52_000_000_000, unit: "USD",
      status: "bestaetigt", document: "0001543151-26-000039",
      quote: "Gross Bookings | $ | 52,000", start_offset: 0, end_offset: 30,
      model: "Fixture", prompt_version: "kpi-extract-1",
    },
    {
      name: "Trips", period: "2026-Q3", value: 4_061_000_000, unit: "Anzahl",
      status: "unbestaetigt", document: "0001543151-26-000039",
      quote: "Trips | 3,512 | 4,061", start_offset: 0, end_offset: 22,
      model: "Fixture", prompt_version: "kpi-extract-1",
    },
  ];
  return (url: URL, method: string, body?: { name?: string; ticker?: string; entries?: { name: string; unit: string }[] }): [number, unknown] => {
    const path = url.pathname;
    if (path === "/api/settings") {
      if (method === "POST") settings = { configured: true, name: body?.name ?? "" };
      return [200, settings];
    }
    if (!settings.configured) return [428, { detail: "Einrichtung nötig." }];
    if (path === "/api/llm") {
      if (method === "POST") llm = { provider: "openai", base_url: "http://127.0.0.1:11434/v1",
        model: "qwen", has_api_key: false, choices: (llm as { choices: unknown }).choices };
      return [200, llm];
    }
    if (/^\/api\/company\/[^/]+\/kpis(?:\.*)?$/.test(path) || path.includes("/kpis")) {
      const ticker = path.split("/")[3];
      if (path.endsWith("/propose")) {
        return [200, { entries: [{ name: "Gross Bookings", unit: "USD" }, { name: "Trips", unit: "Anzahl" }] }];
      }
      if (path.endsWith("/list")) return [200, { entries: body?.entries ?? [] }];
      if (path.endsWith("/extract")) {
        return [200, { ticker, state: "laeuft", done: 0, total: 4, errors: [] }];
      }
      if (path.endsWith("/document")) {
        const text = "Uber Technologies, Inc. Third Quarter 2026 Results. Gross Bookings | $ | 49,740 | $ | 59,819. Trips | 3,512 | 4,061.";
        return [200, { text }];
      }
      return [200, {
        ticker, cik: "0001543151",
        entries: [{ name: "Gross Bookings", unit: "USD" }, { name: "Trips", unit: "Anzahl" }],
        values: ticker === "UBER" ? kpiValues : [],
        job: null,
        llm_configured: ticker === "NVDA" ? false : true,
      }];
    }
    if (path === "/api/search") {
      const term = url.searchParams.get("q")?.toLowerCase() ?? "";
      return [200, issuers.filter(row => row.ticker.toLowerCase().includes(term) || row.name.toLowerCase().includes(term))
        .sort((a, b) => Number(b.ticker.toLowerCase() === term) - Number(a.ticker.toLowerCase() === term))];
    }
    if (path === "/api/watchlist") {
      const ticker = body?.ticker ?? "";
      if (method === "POST") {
        if (!issuers.some(issuer => issuer.ticker === ticker)) return [404, { detail: "Unbekannter Ticker" }];
        watched.add(ticker);
      }
      if (method === "DELETE") watched.delete(ticker);
      return [200, [...watched].sort()];
    }
    const match = /^\/api\/company\/([^/]+)(?:\/(financials|prices|analysts|news|filings))?$/.exec(path);
    const issuer = issuers.find(row => row.ticker === match?.[1]);
    if (!issuer) return [404, { detail: "Unbekannter Ticker" }];
    const company: Company = {
      ...issuer, ...freshness, source: "SEC", foreign_issuer: ["ASML", "NBIS"].includes(issuer.ticker),
    };
    const panel = match?.[2];
    if (panel === "filings") {
      const accession = issuer.ticker === "NVDA" ? "0001045810-25-000023" : "0001104659-25-030628";
      const document = issuer.ticker === "NVDA" ? "nvda-20250126.htm" : "nbis-20241231x20f.htm";
      return [200, { ...freshness, filings: [{
        accessionNumber: accession, form: company.foreign_issuer ? "20-F" : "10-K",
        filingDate: "2025-04-01",
        url: `https://www.sec.gov/Archives/edgar/data/${Number(issuer.cik)}/${accession.replaceAll("-", "")}/${document}`,
      }] }];
    }
    return marketFixture(issuer.ticker, panel ?? "") ?? [200, panel === "financials" ? fixtures(company) : company];
  };
}
