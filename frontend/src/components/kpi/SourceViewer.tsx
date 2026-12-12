import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type KpiValue } from "../../api/client";
import { copy } from "../../text";
import { highlight } from "../../pages/company/kpiData";

export type EvidenceTarget = {
  accession: string;
  label: string;
  period: string;
  quote?: string;
  tag?: string;
  value?: number;
};

/**
 * Shows the verified source passage either as the sanitized original filing
 * excerpt inside a locked-down sandboxed iframe (`sandbox=""`) or as the
 * normalized plain text that the deterministic evidence check verified.
 */
export function SourceViewer({ text, value, excerptHtml, url, matched, onClose }: {
  text: string;
  value: KpiValue;
  excerptHtml?: string | null;
  url?: string | null;
  matched?: boolean;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<"html" | "text">(excerptHtml && matched ? "html" : "text");
  const parts = highlight(text, value);
  const showHtml = mode === "html" && Boolean(excerptHtml);
  return <section className="source-viewer" aria-labelledby="source-title">
    <div className="source-head">
      <h2 id="source-title">{copy.sourceExcerpt}</h2>
      <div className="segmented">
        {excerptHtml && <>
          <button type="button" className="control" aria-pressed={showHtml} onClick={() => setMode("html")}>
            {copy.originalFiling}
          </button>
          <button type="button" className="control" aria-pressed={!showHtml} onClick={() => setMode("text")}>
            {copy.verifiedText}
          </button>
        </>}
        {url && <a className="control" target="_blank" rel="noreferrer" href={url}>{copy.openOnSecGov}</a>}
        <button type="button" className="control" onClick={onClose}>{copy.close}</button>
      </div>
    </div>
    <p className="description">
      {value.name} · {value.period} · {value.status === "bestaetigt" ? copy.verified : copy.unconfirmed}
    </p>
    {showHtml && excerptHtml ? (
      <iframe
        className="source-frame"
        sandbox=""
        title={copy.originalFiling}
        srcDoc={excerptHtml}
      />
    ) : (
      <pre className="source-text" tabIndex={0} aria-label={copy.documentText}>
        {parts.before}
        {parts.quote && <mark>{parts.quote}</mark>}
        {parts.after}
      </pre>
    )}
  </section>;
}

export function FilingEvidencePanel({ ticker, target, onClose }: {
  ticker: string;
  target: EvidenceTarget;
  onClose: () => void;
}) {
  const result = useQuery({
    queryKey: ["evidence", ticker, target.accession, target.tag ?? "", target.quote ?? "", target.value ?? ""],
    queryFn: ({ signal }) => api.evidence(ticker, {
      accession: target.accession,
      quote: target.quote,
      tag: target.tag,
      value: target.value,
      label: target.label,
    }, signal),
  });
  return <section className="source-viewer" aria-labelledby="evidence-title">
    <div className="source-head">
      <h2 id="evidence-title">{copy.originalFiling}</h2>
      <div className="segmented">
        {result.data?.url && (
          <a className="control" target="_blank" rel="noreferrer" href={result.data.url}>
            {copy.openOnSecGov}
          </a>
        )}
        <button type="button" className="control" onClick={onClose}>{copy.close}</button>
      </div>
    </div>
    <p className="description">
      {target.label} · {target.period} · {target.accession}
    </p>
    {result.isPending && <p role="status">{copy.loadingFilingExcerpt}</p>}
    {result.isError && <p role="alert">{result.error.message}</p>}
    {result.isSuccess && <>
      {!result.data.matched && <p className="notice">{copy.passageNotHighlightedNotice}</p>}
      <iframe
        className="source-frame"
        sandbox=""
        title={copy.originalFiling}
        srcDoc={result.data.excerpt_html}
      />
    </>}
  </section>;
}
