import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";

export function FilingsTab({ ticker }: { ticker: string }) {
  const result = useQuery({
    queryKey: ["filings", ticker], queryFn: ({ signal }) => api.filings(ticker, signal), retry: false,
  });
  if (result.isPending) return <p role="status">Filings werden geladen …</p>;
  if (result.isError) return <p role="alert">Filings sind derzeit nicht verfügbar.</p>;
  const { filings, stale } = result.data;
  return <section aria-labelledby="filings-heading">
    <h2 id="filings-heading">SEC-Filings</h2>
    {stale && <p role="status">SEC-Filings aus dem Cache.</p>}
    {filings.length === 0 ? <p>Keine Filings verfügbar.</p> : <div className="table-scroll" tabIndex={0} aria-label="SEC-Filings">
      <table className="financial-table">
        <thead><tr><th scope="col">Formular</th><th scope="col">Eingereicht</th><th scope="col">Original</th></tr></thead>
        <tbody>{filings.map(filing => <tr key={filing.accessionNumber}>
          <th scope="row">{filing.form}</th>
          <td><time dateTime={filing.filingDate}>{filing.filingDate}</time></td>
          <td>{filing.url ? <a href={filing.url} target="_blank" rel="noreferrer">{filing.accessionNumber}</a> : "–"}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>;
}
