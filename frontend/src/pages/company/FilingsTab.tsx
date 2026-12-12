import { formatDate } from "../../format";
import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Badge } from "../../components/ui/badge";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";

export function FilingsTab({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["filings", ticker],
    queryFn: ({ signal }) => api.filings(ticker, signal),
    refetchInterval: revalidateInterval,
    retry: false,
  });
  if (result.isPending) return <LoadingStatus label={copy.loadingFilings} />;
  if (result.isError) return <p role="alert">{copy.filingsAreCurrentlyUnavailable}</p>;
  const { filings, stale, refreshing } = result.data;
  return (
    <section aria-labelledby="filings-heading" className="grid gap-3">
      <h2 id="filings-heading" className="section-heading">
        {copy.secFilings}
      </h2>
      {stale && !refreshing && <p role="status">{copy.usingCachedSecFilings}</p>}
      {filings.length === 0 ? (
        <p className="description">{copy.noFilingsAvailable}</p>
      ) : (
        <div className="table-scroll" tabIndex={0} aria-label={copy.secFilings}>
          <table className="financial-table">
            <thead>
              <tr>
                <th scope="col">{copy.form}</th>
                <th scope="col">{copy.filed}</th>
                <th scope="col">{copy.original}</th>
              </tr>
            </thead>
            <tbody>
              {filings.map((filing) => (
                <tr key={filing.accessionNumber}>
                  <th scope="row">
                    <Badge
                      variant={
                        filing.form === "10-K" || filing.form === "20-F"
                          ? "default"
                          : filing.form === "10-Q" || filing.form === "6-K"
                            ? "secondary"
                            : "outline"
                      }
                      className="font-mono"
                    >
                      {filing.form}
                    </Badge>
                  </th>
                  <td>
                    <time dateTime={filing.filingDate}>{formatDate(filing.filingDate)}</time>
                  </td>
                  <td className="font-mono text-xs">
                    {filing.url ? (
                      <a href={filing.url} target="_blank" rel="noreferrer">
                        {filing.accessionNumber}
                      </a>
                    ) : (
                      "–"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
