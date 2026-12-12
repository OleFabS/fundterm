import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button } from "../../components/ui/button";
import { copy } from "../../text";

type ChatGptLoginProps = {
  signedIn: boolean;
  disabled?: boolean;
  onNavigate?: (url: string) => void;
};

export function ChatGptLogin({ signedIn, disabled, onNavigate }: ChatGptLoginProps) {
  const cache = useQueryClient();
  const start = useMutation({
    mutationFn: () => api.startChatGptLogin(),
    onSuccess: ({ auth_url }) => {
      if (onNavigate) {
        onNavigate(auth_url);
      } else {
        window.location.assign(auth_url);
      }
    },
  });
  const logout = useMutation({
    mutationFn: () => api.logoutChatGpt(),
    onSuccess: (settings) => {
      cache.setQueryData(["llm"], settings);
      void cache.invalidateQueries({ queryKey: ["kpis"] });
    },
  });
  const busy = Boolean(disabled) || start.isPending || logout.isPending;

  return (
    <div className="chatgpt-login">
      {signedIn ? (
        <>
          <p role="status">{copy.signedInWithChatgpt}</p>
          <Button type="button" disabled={busy} onClick={() => logout.mutate()}>
            {logout.isPending ? copy.signingOut : copy.signOut}
          </Button>
        </>
      ) : (
        <>
          <p className="description">{copy.signInWithChatgptHint}</p>
          <Button
            type="button"
            className="chatgpt-continue-button"
            disabled={busy}
            onClick={() => start.mutate()}
          >
            {start.isPending ? copy.signingIn : copy.continueWithChatgpt}
          </Button>
        </>
      )}
      {start.isError && <p role="alert">{start.error.message}</p>}
      {logout.isError && <p role="alert">{logout.error.message}</p>}
    </div>
  );
}
