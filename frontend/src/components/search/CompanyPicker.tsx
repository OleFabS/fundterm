import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { api, type SearchResult } from "../../api/client";
import { copy } from "../../text";

export function CompanyPicker({
  value,
  onChange,
  onSelect,
  onReset,
  showReset = false,
  disabled = false,
  placeholder = copy.searchCompaniesOrTickers,
  ariaLabel,
  excludeTickers = [],
}: {
  value: string;
  onChange: (value: string) => void;
  onSelect: (result: SearchResult) => void;
  onReset?: () => void;
  showReset?: boolean;
  disabled?: boolean;
  placeholder?: string;
  ariaLabel?: string;
  excludeTickers?: string[];
}) {
  const [selected, setSelected] = useState(0);
  const [focused, setFocused] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const term = value.trim();
  const search = useQuery({
    queryKey: ["search", term],
    queryFn: ({ signal }) => api.search(term, signal),
    enabled: !disabled && focused && term.length > 0,
    staleTime: 60_000,
  });
  const results = search.data ?? [];
  const active = Math.min(selected, Math.max(results.length - 1, 0));
  const open = !disabled && focused && results.length > 0;
  const excluded = new Set(excludeTickers);

  useEffect(() => {
    if (open) {
      document.getElementById(`${listId}-option-${active}`)?.scrollIntoView?.({ block: "nearest" });
    }
  }, [open, active, listId]);

  function choose(result: SearchResult) {
    if (excluded.has(result.ticker)) return;
    onSelect(result);
    setSelected(0);
    setFocused(false);
  }

  return (
    <div className="search company-picker">
      <div className="search-input-wrap">
        <Search className="search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          aria-label={ariaLabel}
          placeholder={placeholder}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          aria-activedescendant={open ? `${listId}-option-${active}` : undefined}
          autoComplete="off"
          maxLength={200}
          disabled={disabled}
          value={value}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onChange={(event) => {
            onChange(event.target.value);
            setSelected(0);
            setFocused(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setFocused(false);
              inputRef.current?.blur();
              return;
            }
            if (!open) return;
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              const step = event.key === "ArrowDown" ? 1 : -1;
              setSelected((active + step + results.length) % results.length);
            }
            if (event.key === "Enter") {
              const candidate = results[active];
              if (candidate && !excluded.has(candidate.ticker)) {
                event.preventDefault();
                choose(candidate);
              }
            }
          }}
        />
        {showReset && onReset && (
          <button
            type="button"
            className="search-inline-reset"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              onReset();
              onChange("");
            }}
          >
            {copy.reset}
          </button>
        )}
      </div>
      {open && (
        <ul id={listId} role="listbox" aria-label={copy.companies}>
          {results.map((result, index) => {
            const alreadyAdded = excluded.has(result.ticker);
            return (
              <li
                id={`${listId}-option-${index}`}
                key={result.ticker}
                role="option"
                aria-selected={index === active}
                aria-disabled={alreadyAdded || undefined}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => choose(result)}
              >
                <strong>{result.ticker}</strong>
                <span className="truncate">{result.name}</span>
                {alreadyAdded && <small className="picker-added">{copy.added}</small>}
              </li>
            );
          })}
        </ul>
      )}
      {!disabled && focused && term && !open && (
        <div className="search-status" role="status">
          {search.isError ? search.error.message : search.isPending ? copy.searching : copy.noResults}
        </div>
      )}
    </div>
  );
}
