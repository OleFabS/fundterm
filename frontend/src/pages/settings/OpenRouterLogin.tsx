import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button } from "../../components/ui/button";
import { copy } from "../../text";

type OpenRouterLoginProps = {
  connected: boolean;
  disabled?: boolean;
  onNavigate?: (url: string) => void;
};

export function OpenRouterLogin({ connected, disabled, onNavigate }: OpenRouterLoginProps) {
  const cache = useQueryClient();
  const start = useMutation({
    mutationFn: () => api.startOpenRouterLogin(),
    onSuccess: ({ auth_url }) => {
      if (onNavigate) {
        onNavigate(auth_url);
      } else {
        window.location.assign(auth_url);
      }
    },
  });
  const logout = useMutation({
    mutationFn: () => api.logoutOpenRouter(),
    onSuccess: (settings) => {
      cache.setQueryData(["llm"], settings);
      void cache.invalidateQueries({ queryKey: ["kpis"] });
    },
  });
  const busy = Boolean(disabled) || start.isPending || logout.isPending;

  return (
    <div className="openrouter-login">
      {connected ? (
        <>
          <p role="status">{copy.openrouterConnected}</p>
          <Button type="button" disabled={busy} onClick={() => logout.mutate()}>
            {logout.isPending ? copy.disconnecting : copy.disconnect}
          </Button>
        </>
      ) : (
        <>
          <p className="description">{copy.connectOpenrouterHint}</p>
          <Button type="button" disabled={busy} onClick={() => start.mutate()}>
            {start.isPending ? copy.redirectingToOpenrouter : copy.continueWithOpenrouter}
          </Button>
        </>
      )}
      {start.isError && <p role="alert">{start.error.message}</p>}
      {logout.isError && <p role="alert">{logout.error.message}</p>}
    </div>
  );
}
