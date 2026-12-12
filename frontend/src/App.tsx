import { copy } from "./text";
import { lazy, Suspense } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api/client";
import { RouteErrorBoundary } from "./components/RouteErrorBoundary";
import { CompanySearch } from "./components/search/CompanySearch";
import { Watchlist } from "./components/watchlist/Watchlist";
import { CompanyPage } from "./pages/company/CompanyPage";
import { ScreenerPage } from "./pages/screener/ScreenerPage";
import { LlmSettings } from "./pages/settings/LlmSettings";
import { Setup } from "./pages/setup/Setup";

const ChartsPage = lazy(() => import("./pages/charts/ChartsPage"));

export function App() {
  const cache = useQueryClient();
  const location = useLocation();
  const settings = useQuery({
    queryKey: ["settings"], queryFn: ({ signal }) => api.settings(signal), staleTime: Infinity,
  });
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem("fundterm-theme");
    if (saved === "dark" || saved === "light") return saved;
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("fundterm-theme", theme);
  }, [theme]);

  return <>
    <header className="app-header">
      <Link to="/" aria-label={copy.fundtermHome}>fundterm<span>_</span></Link>
      {settings.data?.configured && <CompanySearch />}
      <div className="theme-toggle">
        {settings.data?.configured && <Link to="/screener" className="control">{copy.screener}</Link>}
        {settings.data?.configured && <Link to="/charts" className="control">{copy.charts}</Link>}
        {settings.data?.configured && <Link to="/settings" className="control">{copy.settings}</Link>}
        <button type="button" className="control" onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
          {theme === "light" ? copy.darkTheme : copy.lightTheme}
        </button>
      </div>
    </header>
    {settings.isPending ? <main><p role="status">{copy.loading}</p></main> :
      settings.isError ? <main><p role="alert">{settings.error.message}</p></main> :
      settings.data.configured ? <div className="workspace">
        <Watchlist />
        <main className="content">
          <RouteErrorBoundary locationKey={location.key}>
            <Routes>
              <Route path="/" element={<section className="welcome">
                <p className="eyebrow">{copy.secEdgar}</p><h1>{copy.findACompany}</h1>
                <p className="description">{copy.searchByCompanyNameOrTickerToOpenSecFinancialData}</p>
              </section>} />
              <Route path="/company/:ticker/:tab?" element={<CompanyPage />} />
              <Route path="/screener" element={<ScreenerPage />} />
              <Route path="/charts" element={<Suspense fallback={<p role="status">{copy.loadingCharts}</p>}><ChartsPage /></Suspense>} />
              <Route path="/settings" element={<LlmSettings />} />
              <Route path="*" element={<h1>{copy.pageNotFound}</h1>} />
            </Routes>
          </RouteErrorBoundary>
        </main>
      </div> :
      <main><Setup onSave={async (name, email) => {
        cache.setQueryData(["settings"], await api.saveSettings(name, email));
      }} /></main>}
    <footer>{copy.originalDataStoredLocally}</footer>
  </>;
}
