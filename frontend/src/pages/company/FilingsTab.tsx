import { formatDate } from "../../format";
import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";

export function FilingsTab({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["filings", ticker], queryFn: ({ signal }) => api.filings(ticker, signal), retry: false,
  });
  if (result.isPending) return <p role="status">{copy.loadingFilings}</p>;
  if (result.isError) return <p role="alert">{copy.filingsAreCurrentlyUnavailable}</p>;
  const { filings, stale } = result.data;
  return <section aria-labelledby="filings-heading">
    <h2 id="filings-heading">{copy.secFilings}</h2>
    {stale && <p role="status">{copy.usingCachedSecFilings}</p>}
    {filings.length === 0 ? <p>{copy.noFilingsAvailable}</p> : <div className="table-scroll" tabIndex={0} aria-label={copy.secFilings}>
      <table className="financial-table">
        <thead><tr><th scope="col">{copy.form}</th><th scope="col">{copy.filed}</th><th scope="col">{copy.original}</th></tr></thead>
        <tbody>{filings.map(filing => <tr key={filing.accessionNumber}>
          <th scope="row">{filing.form}</th>
          <td><time dateTime={filing.filingDate}>{formatDate(filing.filingDate)}</time></td>
          <td>{filing.url ? <a href={filing.url} target="_blank" rel="noreferrer">{filing.accessionNumber}</a> : "–"}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>;
}
