import { formatDate } from "../../format";
import { copy } from "../../text";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, useParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import { WatchButton } from "../../components/watchlist/Watchlist";
import { AnalystsTab } from "./AnalystsTab";
import { FilingsTab } from "./FilingsTab";
import { NewsTab } from "./NewsTab";
import { OwnershipTab } from "./OwnershipTab";
import { PricePanel } from "./PricePanel";
import { FinancialsTab } from "./FinancialsTab";
import { OverviewTab } from "./OverviewTab";
import { RatioOverview } from "./RatiosTab";

const tabs = [
  ["overview", copy.overview], ["financials", copy.financials],
  ["analysts", copy.analysts], ["ownership", copy.ownership], ["news", copy.news], ["filings", copy.filings],
] as const;

export function CompanyPage() {
  const { ticker = "", tab } = useParams();
  const canonical = ticker.toUpperCase().replaceAll(".", "-");
  const base = `/company/${encodeURIComponent(canonical)}`;
  if (!tab || canonical !== ticker) return <Navigate to={`${base}/${encodeURIComponent(tab ?? "overview")}`} replace />;
  if (tab !== "ratios" && tab !== "kpis" && !tabs.some(([key]) => key === tab)) return <h1>{copy.tabNotFound}</h1>;
  return <CompanyView key={canonical} ticker={canonical} tab={tab} base={base} />;
}

function CompanyView({ ticker, tab, base }: { ticker: string; tab: string; base: string }) {
  const queryClient = useQueryClient();
  const company = useQuery({
    queryKey: ["company", ticker], queryFn: ({ signal }) => api.company(ticker, signal),
  });
  const refresh = useMutation({
    mutationFn: () => api.refreshCompany(ticker),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        predicate: query => Array.isArray(query.queryKey) && query.queryKey[1] === ticker,
      });
    },
  });
  if (company.isPending) return <p role="status">{copy.loadingCompany}</p>;
  if (company.isError) {
    if (company.error instanceof ApiError && company.error.status === 404) {
      return <section><h1>{copy.companyNotFound}</h1><p className="description">{copy.unknownTicker(ticker)}</p></section>;
    }
    return <p role="alert">{company.error.message}</p>;
  }

  const { data } = company;
  return <>
    <div className="company-heading">
      <div>
        <p className="eyebrow">{[data.ticker, data.exchange, copy.secEdgar].filter(Boolean).join(" · ")}</p>
        <h1>{data.name}</h1>
        {data.sic_description && <p className="description">{data.sic_description}</p>}
      </div>
      <div className="company-actions">
        <button
          type="button"
          className="control"
          disabled={refresh.isPending}
          onClick={() => refresh.mutate()}
        >
          {refresh.isPending ? copy.refreshing : copy.refresh}
        </button>
        <WatchButton key={data.ticker} ticker={data.ticker} />
      </div>
    </div>
    <nav className="company-tabs" aria-label={copy.companyPage}>
      {tabs.map(([key, label]) => <NavLink key={key} to={`${base}/${key}`}>{label}</NavLink>)}
    </nav>
    {tab === "overview" && <><PricePanel ticker={ticker} /><RatioOverview ticker={ticker} /></>}
    {tab === "overview" && <><CompanyOverview ticker={ticker} /><NewsTab ticker={ticker} preview /></>}
    {["financials", "ratios", "kpis"].includes(tab) && <FinancialsTab key={tab} ticker={ticker} cik={data.cik} companyName={data.name}
      initial={tab === "ratios" || tab === "kpis" ? tab : "income"} />}
    {tab === "analysts" && <AnalystsTab ticker={ticker} />}
    {tab === "ownership" && <OwnershipTab ticker={ticker} />}
    {tab === "news" && <NewsTab ticker={ticker} />}
    {tab === "filings" && <FilingsTab ticker={ticker} />}
  </>;
}

function CompanyOverview({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["financials", ticker], queryFn: ({ signal }) => api.financials(ticker, signal),
  });
  if (result.isPending) return <p role="status">{copy.loadingFinancialData}</p>;
  if (result.isError) return <p role="alert">{result.error.message}</p>;
  const { data } = result;
  return <>
    {data.stale && <p className="notice" role="status">
 {copy.usingCachedSecData} {copy.lastUpdated} {formatDate(data.fetched_at * 1000)}
    </p>}
    <OverviewTab data={data} />
  </>;
}
