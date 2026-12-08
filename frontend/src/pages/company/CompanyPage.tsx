import { useQuery } from "@tanstack/react-query";
import { Navigate, NavLink, useParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import { WatchButton } from "../../components/watchlist/Watchlist";
import { AnalystsTab } from "./AnalystsTab";
import { FilingsTab } from "./FilingsTab";
import { NewsTab } from "./NewsTab";
import { PricePanel } from "./PricePanel";
import { FinancialsTab } from "./FinancialsTab";
import { OverviewTab } from "./OverviewTab";
import { RatioOverview } from "./RatiosTab";

const tabs = [
  ["overview", "Übersicht"], ["financials", "Financials"],
  ["analysts", "Analysten"], ["news", "News"], ["filings", "Filings"],
] as const;

export function CompanyPage() {
  const { ticker = "", tab } = useParams();
  const canonical = ticker.toUpperCase().replaceAll(".", "-");
  const base = `/company/${encodeURIComponent(canonical)}`;
  if (!tab || canonical !== ticker) return <Navigate to={`${base}/${encodeURIComponent(tab ?? "overview")}`} replace />;
  if (tab !== "ratios" && tab !== "kpis" && !tabs.some(([key]) => key === tab)) return <h1>Tab nicht gefunden</h1>;
  return <CompanyView key={canonical} ticker={canonical} tab={tab} base={base} />;
}

function CompanyView({ ticker, tab, base }: { ticker: string; tab: string; base: string }) {
  const company = useQuery({
    queryKey: ["company", ticker], queryFn: ({ signal }) => api.company(ticker, signal),
  });
  if (company.isPending) return <p role="status">Unternehmen wird geladen …</p>;
  if (company.isError) {
    if (company.error instanceof ApiError && company.error.status === 404) {
      return <section><h1>Unternehmen nicht gefunden</h1><p className="description">Für {ticker} ist kein SEC-Ticker bekannt.</p></section>;
    }
    return <p role="alert">{company.error.message}</p>;
  }

  const { data } = company;
  return <>
    <div className="company-heading">
      <div>
        <p className="eyebrow">{[data.ticker, data.exchange, "SEC EDGAR"].filter(Boolean).join(" · ")}</p>
        <h1>{data.name}</h1>
        {data.sic_description && <p className="description">{data.sic_description}</p>}
      </div>
      <WatchButton key={data.ticker} ticker={data.ticker} />
    </div>
    <nav className="company-tabs" aria-label="Firmenseite">
      {tabs.map(([key, label]) => <NavLink key={key} to={`${base}/${key}`}>{label}</NavLink>)}
    </nav>
    {tab === "overview" && <><PricePanel ticker={ticker} /><RatioOverview ticker={ticker} /></>}
    {tab === "overview" && <><CompanyOverview ticker={ticker} /><NewsTab ticker={ticker} preview /></>}
    {["financials", "ratios", "kpis"].includes(tab) && <CompanyFinancials key={tab} ticker={ticker} cik={data.cik} companyName={data.name}
      initial={tab === "ratios" || tab === "kpis" ? tab : "income"} />}
    {tab === "analysts" && <AnalystsTab ticker={ticker} />}
    {tab === "news" && <NewsTab ticker={ticker} />}
    {tab === "filings" && <FilingsTab ticker={ticker} />}
  </>;
}

function CompanyOverview({ ticker }: { ticker: string }) {
  return <FinancialData ticker={ticker} render={data => <OverviewTab data={data} />} />;
}

function CompanyFinancials({ ticker, cik, companyName, initial }: {
  ticker: string; cik: string; companyName: string; initial: "income" | "ratios" | "kpis";
}) {
  return <FinancialData ticker={ticker} render={data => <FinancialsTab data={data} ticker={ticker} cik={cik} companyName={companyName} initial={initial} />} />;
}

function FinancialData({ ticker, render }: {
  ticker: string; render: (data: Awaited<ReturnType<typeof api.financials>>) => React.ReactNode;
}) {
  const result = useQuery({
    queryKey: ["financials", ticker], queryFn: ({ signal }) => api.financials(ticker, signal),
  });
  if (result.isPending) return <p role="status">Finanzdaten werden geladen …</p>;
  if (result.isError) return <p role="alert">{result.error.message}</p>;
  const { data } = result;
  return <>
    {data.stale && <p className="notice" role="status">
      SEC-Daten aus dem Cache · Stand {new Date(data.fetched_at * 1000).toLocaleString("de-DE")}
    </p>}
    {render(data)}
  </>;
}
