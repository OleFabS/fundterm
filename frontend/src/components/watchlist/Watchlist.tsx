import { copy } from "../../text";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink } from "react-router-dom";
import { api } from "../../api/client";

function useWatchlist() {
  return useQuery({ queryKey: ["watchlist"], queryFn: ({ signal }) => api.watchlist(signal) });
}

export function Watchlist() {
  const watchlist = useWatchlist();
  return <aside className="watchlist" aria-labelledby="watchlist-title">
    <h2 id="watchlist-title">{copy.watchlist}</h2>
    {watchlist.isError && <p role="alert">{watchlist.error.message}</p>}
    {watchlist.isPending && <p role="status">{copy.loading}</p>}
    {watchlist.data?.length === 0 && <p>{copy.useTheStarOnACompanyPageToAddIt}</p>}
    <ul>{watchlist.data?.map(ticker => <li key={ticker}>
      <NavLink end={false} to={`/company/${encodeURIComponent(ticker)}`}>{ticker}</NavLink>
    </li>)}</ul>
  </aside>;
}

export function WatchButton({ ticker }: { ticker: string }) {
  const watchlist = useWatchlist();
  const cache = useQueryClient();
  const mutation = useMutation({
    scope: { id: "watchlist" },
    mutationFn: (watched: boolean) => api.setWatched(ticker, watched),
    onMutate: () => cache.cancelQueries({ queryKey: ["watchlist"] }),
    onSuccess: entries => { cache.setQueryData(["watchlist"], entries); },
    onError: () => { void cache.invalidateQueries({ queryKey: ["watchlist"] }); },
  });
  const watched = watchlist.data?.includes(ticker) ?? false;
  return <div>
    <button type="button" className="control watch-button" aria-pressed={watched}
      aria-label={watched ? copy.removeFromWatchlist : copy.addToWatchlist}
      disabled={!watchlist.data || mutation.isPending}
      onClick={() => mutation.mutate(!watched)}
    >{watched ? "★" : "☆"}</button>
    {mutation.isError && <p role="alert">{mutation.error.message}</p>}
  </div>;
}
