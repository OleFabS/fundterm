import { copy } from "../../text";

export function LoadingStatus({
  label,
  firstLoadHint = true,
  compact = false,
}: {
  label: string;
  firstLoadHint?: boolean;
  compact?: boolean;
}) {
  if (compact) {
    return (
      <small className="loading-status loading-status-compact" role="status">
        <span>{label}</span>
        {firstLoadHint && <span className="loading-hint">{copy.firstLoadHint}</span>}
      </small>
    );
  }
  return (
    <div className="loading-status" role="status">
      <p>{label}</p>
      {firstLoadHint && <p className="loading-hint">{copy.firstLoadHint}</p>}
    </div>
  );
}
