import type { FinancialValue } from "../../api/client";
import { formatValue, provenance } from "./financialData";

export function FinancialCell({ value }: { value: FinancialValue | undefined }) {
  if (!value) return <span className="missing" aria-label="Kein Wert vorhanden">–</span>;
  const source = provenance(value);
  return <details className="provenance">
    <summary title={source} aria-label={`${formatValue(value.value)} ${value.unit} · ${source}`}>
      {formatValue(value.value)}{value.derived && <sup aria-hidden="true"> †</sup>}
    </summary>
    <div className="source-detail">{source}</div>
  </details>;
}
