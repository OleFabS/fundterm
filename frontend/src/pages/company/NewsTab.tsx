import { formatDate } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";

export function NewsTab({ ticker, preview = false }: { ticker: string; preview?: boolean }) {
  const result = useQuery({
    queryKey: ["news", ticker],
    queryFn: ({ signal }) => api.news(ticker, signal),
    refetchInterval: revalidateInterval,
    retry: false,
  });
  if (result.isPending) return <LoadingStatus label={copy.loadingNews} firstLoadHint={!preview} />;
  if (result.isError) return <p role="alert">{copy.newsIsCurrentlyUnavailable}</p>;
  const { articles, unavailable_sources, stale_sources, refreshing } = result.data;
  return (
    <section aria-labelledby="news-heading">
      <h2 id="news-heading" className="section-heading">
        {preview ? copy.latestNews : copy.news}
      </h2>
      {unavailable_sources.length > 0 && (
        <p role="status" className="mt-2">
          {copy.currentlyUnavailable} {unavailable_sources.join(", ")}
        </p>
      )}
      {stale_sources.length > 0 && !refreshing && (
        <p role="status" className="mt-1">
          {copy.cachedSource} {stale_sources.join(", ")}
        </p>
      )}
      {articles.length === 0 ? (
        <p className="description mt-2">{copy.noArticlesAvailable}</p>
      ) : (
        <ul className="article-list">
          {(preview ? articles.slice(0, 3) : articles).map((article) => (
            <li key={article.url}>
              <a href={article.url} target="_blank" rel="noreferrer">
                {article.title}
              </a>
              <p>
                <time dateTime={article.published_at}>{formatDate(article.published_at)}</time>
                {article.sources.map((source) => (
                  <span key={source}>
                    {" "}
                    ·{" "}
                    <a href={article.source_urls[source]} target="_blank" rel="noreferrer">
                      {source}
                    </a>
                  </span>
                ))}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
