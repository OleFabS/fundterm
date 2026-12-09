import { copy } from "../../text";
import type { KpiValue } from "../../api/client";
import { highlight } from "../../pages/company/kpiData";

/**
 * The source viewer shows the normalized document text as plain text with the
 * quoted sentence marked. It never renders the original filing HTML: the text
 * is what the evidence check compared against, so what the user reads is
 * exactly what was verified.
 */
export function SourceViewer({ text, value, onClose }: {
  text: string; value: KpiValue; onClose: () => void;
}) {
  const parts = highlight(text, value);
  return <section className="source-viewer" aria-labelledby="source-title">
    <div className="source-head">
      <h2 id="source-title">{copy.sourceExcerpt}</h2>
      <button type="button" className="control" onClick={onClose}>{copy.close}</button>
    </div>
    <p className="description">
      {value.name} · {value.period} · {value.status === "bestaetigt" ? copy.verified : copy.unconfirmed}
    </p>
    <pre className="source-text" tabIndex={0} aria-label={copy.documentText}>
      {parts.before}
      {parts.quote && <mark>{parts.quote}</mark>}
      {parts.after}
    </pre>
  </section>;
}
