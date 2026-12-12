import { copy } from "../../text";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { api, type SearchResult } from "../../api/client";

export function CompanySearch() {
  const [input, setInput] = useState("");
  const [selected, setSelected] = useState(0);
  const [focused, setFocused] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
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
    if (open) {
      document.getElementById(`company-suggestion-${active}`)?.scrollIntoView({ block: "nearest" });
    }
  }, [open, active]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      event.preventDefault();
      inputRef.current?.focus();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function choose(result: SearchResult) {
    navigate(`/company/${encodeURIComponent(result.ticker)}/overview`);
    setInput("");
    setSelected(0);
    setFocused(false);
  }

  return (
    <div className="search">
      <div className="search-input-wrap">
        <Search className="search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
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
          onChange={(event) => {
            setInput(event.target.value);
            setSelected(0);
            setFocused(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setFocused(false);
              inputRef.current?.blur();
            }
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
        {!focused && !input && (
          <kbd className="search-kbd" aria-hidden="true">
            /
          </kbd>
        )}
      </div>
      {open && (
        <ul id="company-suggestions" role="listbox" aria-label={copy.companies}>
          {results.map((result, index) => (
            <li
              id={`company-suggestion-${index}`}
              key={result.ticker}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(result)}
            >
              <strong>{result.ticker}</strong>
              <span className="truncate">{result.name}</span>
            </li>
          ))}
        </ul>
      )}
      {focused && term && !open && (
        <div className="search-status" role="status">
          {search.isError ? search.error.message : search.isPending ? copy.searching : copy.noResults}
        </div>
      )}
    </div>
  );
}
