import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { copy } from "../../text";

export const REVALIDATE_POLL_MS = 1500;

export function revalidateInterval(query: { state: { data?: unknown } }): number | false {
  const data = query.state.data as { refreshing?: boolean } | undefined;
  return data?.refreshing ? REVALIDATE_POLL_MS : false;
}

export function useCompanyRevalidating(ticker: string): boolean {
  const queryClient = useQueryClient();
  const check = () =>
    queryClient
      .getQueryCache()
      .getAll()
      .some((query) => {
        if (!Array.isArray(query.queryKey) || query.queryKey[1] !== ticker) return false;
        const data = query.state.data as { refreshing?: boolean } | undefined;
        return Boolean(data?.refreshing);
      });

  const [active, setActive] = useState(check);

  useEffect(() => {
    setActive(check());
    return queryClient.getQueryCache().subscribe(() => {
      setActive(check());
    });
  }, [queryClient, ticker]);

  return active;
}

export function RevalidationBar({
  active,
  label = copy.checkingForNewData,
}: {
  active: boolean;
  label?: string;
}) {
  if (!active) return null;
  return (
    <div className="revalidation-bar" role="status" aria-live="polite">
      <span className="revalidation-label">{label}</span>
      <span className="revalidation-track" aria-hidden="true">
        <span className="revalidation-progress" />
      </span>
    </div>
  );
}
