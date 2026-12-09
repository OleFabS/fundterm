import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type SearchResult } from "../../api/client";

export function CompanySearch() {
  const [input, setInput] = useState("");
  const [selected, setSelected] = useState(0);
  const [focused, setFocused] = useState(false);
  const navigate = useNavigate();
  const term = input.trim();
  const search = useQuery({
    queryKey: ["search", term],
    queryFn: ({ signal }) => api.search(term, signal),
    enabled: focused && term.length > 0,
    staleTime: 60_000,
  });
  const results = search.data ?? [];
  const active = Math.min(selected, results.length - 1);
  const open = focused && results.length > 0;

  useEffect(() => {
    if (open) document.getElementById(`company-suggestion-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active]);

  function choose(result: SearchResult) {
    navigate(`/company/${encodeURIComponent(result.ticker)}/overview`);
    setInput("");
    setSelected(0);
    setFocused(false);
  }

  return <div className="search">
    <input
      aria-label={copy.searchCompaniesOrTickers}
      placeholder={copy.searchCompaniesOrTickers}
      role="combobox"
      aria-autocomplete="list"
      aria-expanded={open}
      aria-controls={open ? "company-suggestions" : undefined}
      aria-activedescendant={open ? `company-suggestion-${active}` : undefined}
      autoComplete="off"
      maxLength={200}
      value={input}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      onChange={event => { setInput(event.target.value); setSelected(0); setFocused(true); }}
      onKeyDown={event => {
        if (event.key === "Escape") setFocused(false);
        if (!open) return;
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          const step = event.key === "ArrowDown" ? 1 : -1;
          setSelected((active + step + results.length) % results.length);
        }
        if (event.key === "Enter") {
          event.preventDefault();
          choose(results[active]);
        }
      }}
    />
    {open && <ul id="company-suggestions" role="listbox" aria-label={copy.companies}>
      {results.map((result, index) => <li
        id={`company-suggestion-${index}`} key={result.ticker} role="option"
        aria-selected={index === active}
        onMouseDown={event => event.preventDefault()} onClick={() => choose(result)}
      ><strong>{result.ticker}</strong> {result.name}</li>)}
    </ul>}
    {focused && term && !open && <div className="search-status" role="status">
      {search.isError ? search.error.message : search.isPending ? copy.searching : copy.noResults}
    </div>}
  </div>;
}
