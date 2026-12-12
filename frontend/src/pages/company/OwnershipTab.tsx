import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { formatDate, numberFormatter } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";

function formatCompact(value: number | null, prefix = ""): string {
  if (value === null || Number.isNaN(value)) return "–";
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1e9) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 2 }).format(abs / 1e9)}B`;
  if (abs >= 1e6) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 2 }).format(abs / 1e6)}M`;
  if (abs >= 1e3) return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 1 }).format(abs / 1e3)}K`;
  return `${sign}${prefix}${numberFormatter({ maximumFractionDigits: 2 }).format(abs)}`;
}

export function OwnershipTab({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["ownership", ticker],
    queryFn: ({ signal }) => api.ownership(ticker, signal),
    refetchInterval: revalidateInterval,
  });

  if (result.isPending) return <LoadingStatus label={copy.loadingOwnership} />;
  if (result.isError) return <p role="alert">{result.error.message}</p>;

  const { insiders, institutions, major_holders: major, events, warnings } = result.data;
  const hasEvents = Boolean(
    events.earnings_dates.length ||
    events.ex_dividend_date ||
    events.dividend_date ||
    events.eps_estimate !== null ||
    events.revenue_estimate !== null,
  );

  return (
    <section className="ownership-tab" aria-label={copy.ownership}>
      {warnings.map(warning => (
        <p className="notice" role="status" key={warning}>{warning}</p>
      ))}

      <section aria-labelledby="events-heading">
        <h2 id="events-heading">{copy.upcomingEvents}</h2>
        {!hasEvents ? (
          <p className="notice">{copy.noUpcomingEvents}</p>
        ) : (
          <dl className="summary-grid">
            {events.earnings_dates.length > 0 && (
              <div className="summary-card">
                <dt>{copy.nextEarningsDate}</dt>
                <dd>{events.earnings_dates.map(d => formatDate(d)).join(" – ")}</dd>
              </div>
            )}
            {events.eps_estimate !== null && (
              <div className="summary-card">
                <dt>{copy.epsEstimate}</dt>
                <dd>{numberFormatter({ minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(events.eps_estimate)}</dd>
              </div>
            )}
            {events.revenue_estimate !== null && (
              <div className="summary-card">
                <dt>{copy.revenueEstimate}</dt>
                <dd>{formatCompact(events.revenue_estimate, "$")}</dd>
              </div>
            )}
            {events.ex_dividend_date && (
              <div className="summary-card">
                <dt>{copy.exDividendDate}</dt>
                <dd>{formatDate(events.ex_dividend_date)}</dd>
              </div>
            )}
            {events.dividend_date && (
              <div className="summary-card">
                <dt>{copy.dividendDate}</dt>
                <dd>{formatDate(events.dividend_date)}</dd>
              </div>
            )}
          </dl>
        )}
      </section>

      <section aria-labelledby="institutions-heading">
        <h2 id="institutions-heading">{copy.institutionalOwnership}</h2>
        {(major.insiders_pct !== null || major.institutions_pct !== null || major.institutions_count !== null) && (
          <dl className="summary-grid">
            {major.insiders_pct !== null && (
              <div className="summary-card">
                <dt>{copy.insidersHeld}</dt>
                <dd>{numberFormatter({ maximumFractionDigits: 2 }).format(major.insiders_pct)}%</dd>
              </div>
            )}
            {major.institutions_pct !== null && (
              <div className="summary-card">
                <dt>{copy.institutionsHeld}</dt>
                <dd>{numberFormatter({ maximumFractionDigits: 2 }).format(major.institutions_pct)}%</dd>
              </div>
            )}
            {major.institutions_count !== null && (
              <div className="summary-card">
                <dt>{copy.institutionCount}</dt>
                <dd>{numberFormatter({ maximumFractionDigits: 0 }).format(major.institutions_count)}</dd>
              </div>
            )}
          </dl>
        )}
        {institutions.length === 0 ? (
          <p className="notice">{copy.noInstitutionalHolders}</p>
        ) : (
          <div className="table-scroll" tabIndex={0} aria-label={copy.institutionalOwnership}>
            <table>
              <thead>
                <tr>
                  <th scope="col">{copy.holder}</th>
                  <th scope="col">{copy.shares}</th>
                  <th scope="col">{copy.percentHeld}</th>
                  <th scope="col">{copy.valueLabel}</th>
                  <th scope="col">{copy.reported}</th>
                </tr>
              </thead>
              <tbody>
                {institutions.map(item => (
                  <tr key={`${item.holder}-${item.date_reported ?? ""}`}>
                    <th scope="row">{item.holder}</th>
                    <td>{formatCompact(item.shares)}</td>
                    <td>{item.pct_held !== null ? `${numberFormatter({ maximumFractionDigits: 2 }).format(item.pct_held)}%` : "–"}</td>
                    <td>{formatCompact(item.value, "$")}</td>
                    <td>{item.date_reported ? formatDate(item.date_reported) : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="insiders-heading">
        <h2 id="insiders-heading">{copy.insiderTransactions}</h2>
        {insiders.length === 0 ? (
          <p className="notice">{copy.noInsiderTransactions}</p>
        ) : (
          <div className="table-scroll" tabIndex={0} aria-label={copy.insiderTransactions}>
            <table>
              <thead>
                <tr>
                  <th scope="col">{copy.date}</th>
                  <th scope="col" className="text-left">{copy.insider}</th>
                  <th scope="col" className="text-left">{copy.role}</th>
                  <th scope="col" className="text-left">{copy.action}</th>
                  <th scope="col">{copy.shares}</th>
                  <th scope="col">{copy.price}</th>
                  <th scope="col">{copy.valueLabel}</th>
                  <th scope="col">{copy.sharesAfter}</th>
                </tr>
              </thead>
              <tbody>
                {insiders.map((txn, idx) => (
                  <tr key={`${txn.accession}-${idx}`}>
                    <th scope="row">
                      <a target="_blank" rel="noreferrer" href={txn.url}>
                        {formatDate(txn.date)}
                      </a>
                    </th>
                    <td className="text-left">{txn.insider}</td>
                    <td className="text-left">{txn.role || "–"}</td>
                    <td className="text-left">{txn.action}</td>
                    <td>{formatCompact(txn.shares)}</td>
                    <td>{txn.price !== null ? `$${numberFormatter({ minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(txn.price)}` : "–"}</td>
                    <td>{formatCompact(txn.value, "$")}</td>
                    <td>{formatCompact(txn.shares_after)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
