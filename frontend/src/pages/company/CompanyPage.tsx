import { formatDate } from "../../format";
import { copy } from "../../text";
import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, useParams } from "react-router-dom";
import {
  FileText,
  LayoutDashboard,
  Newspaper,
  RefreshCw,
  TableProperties,
  TrendingUp,
  Users,
} from "lucide-react";
import { api, ApiError } from "../../api/client";
import { Badge } from "../../components/ui/badge";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import {
  revalidateInterval,
  RevalidationBar,
  useCompanyRevalidating,
} from "../../components/ui/RevalidationBar";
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
  ["overview", copy.overview, LayoutDashboard],
  ["financials", copy.financials, TableProperties],
  ["analysts", copy.analysts, TrendingUp],
  ["ownership", copy.ownership, Users],
  ["news", copy.news, Newspaper],
  ["filings", copy.filings, FileText],
] as const;

export function CompanyPage() {
  const { ticker = "", tab } = useParams();
  const canonical = ticker.toUpperCase().replaceAll(".", "-");
  const base = `/company/${encodeURIComponent(canonical)}`;
  if (!tab || canonical !== ticker) {
    return <Navigate to={`${base}/${encodeURIComponent(tab ?? "overview")}`} replace />;
  }
  if (tab !== "ratios" && tab !== "kpis" && !tabs.some(([key]) => key === tab)) {
    return <h1>{copy.tabNotFound}</h1>;
  }
  return <CompanyView key={canonical} ticker={canonical} tab={tab} base={base} />;
}

function CompanyView({ ticker, tab, base }: { ticker: string; tab: string; base: string }) {
  const queryClient = useQueryClient();
  const company = useQuery({
    queryKey: ["company", ticker],
    queryFn: ({ signal }) => api.company(ticker, signal),
    refetchInterval: revalidateInterval,
  });
  const isRevalidating = useCompanyRevalidating(ticker);
  const wasCompanyRefreshing = useRef(false);
  useEffect(() => {
    const refreshingNow = Boolean(company.data?.refreshing);
    if (wasCompanyRefreshing.current && !refreshingNow) {
      void queryClient.invalidateQueries({
        predicate: (query) =>
          Array.isArray(query.queryKey) &&
          query.queryKey[1] === ticker &&
          query.queryKey[0] !== "company",
      });
    }
    wasCompanyRefreshing.current = refreshingNow;
  }, [company.data?.refreshing, queryClient, ticker]);
  const refresh = useMutation({
    mutationFn: () => api.refreshCompany(ticker),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        predicate: (query) => Array.isArray(query.queryKey) && query.queryKey[1] === ticker,
      });
    },
  });
  if (company.isPending) return <LoadingStatus label={copy.loadingCompany} />;
  if (company.isError) {
    if (company.error instanceof ApiError && company.error.status === 404) {
      return (
        <section>
          <h1>{copy.companyNotFound}</h1>
          <p className="description">{copy.unknownTicker(ticker)}</p>
        </section>
      );
    }
    return <p role="alert">{company.error.message}</p>;
  }

  const { data } = company;
  return (
    <>
      <div className="company-heading">
        <div>
          <div className="company-meta">
            <Badge variant="default" className="font-mono font-semibold">
              {data.ticker}
            </Badge>
            {data.exchange && <Badge variant="secondary">{data.exchange}</Badge>}
            <Badge variant="outline">{copy.secEdgar}</Badge>
          </div>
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
            <RefreshCw
              className={refresh.isPending ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"}
              aria-hidden="true"
            />
            {refresh.isPending ? copy.refreshing : copy.refresh}
          </button>
          <WatchButton key={data.ticker} ticker={data.ticker} />
        </div>
      </div>
      <RevalidationBar active={isRevalidating} />
      <nav className="company-tabs" aria-label={copy.companyPage}>
        {tabs.map(([key, label, Icon]) => (
          <NavLink key={key} to={`${base}/${key}`}>
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>
      {tab === "overview" && (
        <div className="grid gap-6">
          <PricePanel ticker={ticker} />
          <RatioOverview ticker={ticker} />
          <CompanyOverview ticker={ticker} />
          <NewsTab ticker={ticker} preview />
        </div>
      )}
      {["financials", "ratios", "kpis"].includes(tab) && (
        <FinancialsTab
          key={tab}
          ticker={ticker}
          cik={data.cik}
          companyName={data.name}
          initial={tab === "ratios" || tab === "kpis" ? tab : "income"}
        />
      )}
      {tab === "analysts" && <AnalystsTab ticker={ticker} />}
      {tab === "ownership" && <OwnershipTab ticker={ticker} />}
      {tab === "news" && <NewsTab ticker={ticker} />}
      {tab === "filings" && <FilingsTab ticker={ticker} />}
    </>
  );
}

function CompanyOverview({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["financials", ticker],
    queryFn: ({ signal }) => api.financials(ticker, signal),
    refetchInterval: revalidateInterval,
  });
  if (result.isPending) return <LoadingStatus label={copy.loadingFinancialData} />;
  if (result.isError) return <p role="alert">{result.error.message}</p>;
  const { data } = result;
  return (
    <>
      {data.stale && !data.refreshing && (
        <p className="notice" role="status">
          {copy.usingCachedSecData} {copy.lastUpdated} {formatDate(data.fetched_at * 1000)}
        </p>
      )}
      <OverviewTab data={data} />
    </>
  );
}
