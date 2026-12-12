import { copy } from "./text";
import { lazy, Suspense, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { LineChart, Moon, Search, Settings, Sun } from "lucide-react";
import { api } from "./api/client";
import { RouteErrorBoundary } from "./components/RouteErrorBoundary";
import { CompanySearch } from "./components/search/CompanySearch";
import { Watchlist } from "./components/watchlist/Watchlist";
import { CompanyPage } from "./pages/company/CompanyPage";
import { LlmSettings } from "./pages/settings/LlmSettings";
import { Setup } from "./pages/setup/Setup";

const ChartsPage = lazy(() => import("./pages/charts/ChartsPage"));

export function App() {
  const cache = useQueryClient();
  const location = useLocation();
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => api.settings(signal),
    staleTime: Infinity,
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

  return (
    <>
      <header className="app-header">
        <Link to="/" className="brand-link" aria-label={copy.fundtermHome}>
          fundterm<span>_</span>
        </Link>
        {settings.data?.configured && <CompanySearch />}
        <div className="theme-toggle">
          {settings.data?.configured && (
            <NavLink to="/charts" className="control">
              <LineChart className="h-3.5 w-3.5" aria-hidden="true" />
              {copy.charts}
            </NavLink>
          )}
          {settings.data?.configured && (
            <NavLink to="/settings" className="control">
              <Settings className="h-3.5 w-3.5" aria-hidden="true" />
              {copy.settings}
            </NavLink>
          )}
          <button
            type="button"
            className="control"
            onClick={() => setTheme(theme === "light" ? "dark" : "light")}
          >
            {theme === "light" ? (
              <Moon className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Sun className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {theme === "light" ? copy.darkTheme : copy.lightTheme}
          </button>
        </div>
      </header>
      {settings.isPending ? (
        <main>
          <p role="status">{copy.loading}</p>
        </main>
      ) : settings.isError ? (
        <main>
          <p role="alert">{settings.error.message}</p>
        </main>
      ) : settings.data.configured ? (
        <div className="workspace">
          <Watchlist />
          <main className="content">
            <RouteErrorBoundary locationKey={location.key}>
              <Routes>
                <Route
                  path="/"
                  element={
                    <section className="welcome">
                      <div className="mb-4 inline-flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-secondary text-primary">
                        <Search className="h-5 w-5" aria-hidden="true" />
                      </div>
                      <p className="eyebrow">{copy.secEdgar}</p>
                      <h1>{copy.findACompany}</h1>
                      <p className="description">
                        {copy.searchByCompanyNameOrTickerToOpenSecFinancialData}
                      </p>
                    </section>
                  }
                />
                <Route path="/company/:ticker/:tab?" element={<CompanyPage />} />
                <Route
                  path="/charts"
                  element={
                    <Suspense fallback={<p role="status">{copy.loadingCharts}</p>}>
                      <ChartsPage />
                    </Suspense>
                  }
                />
                <Route path="/settings" element={<LlmSettings />} />
                <Route path="*" element={<h1>{copy.pageNotFound}</h1>} />
              </Routes>
            </RouteErrorBoundary>
          </main>
        </div>
      ) : (
        <main>
          <Setup
            onSave={async (name, email) => {
              cache.setQueryData(["settings"], await api.saveSettings(name, email));
            }}
          />
        </main>
      )}
      <footer>{copy.originalDataStoredLocally}</footer>
    </>
  );
}
