"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";

export type SelectOption = {
  id: string;
  label: string;
  subtitle?: string;
};

export function SearchableSelect({
  options,
  value,
  onChange,
  onQueryChange,
  placeholder = "Select…",
  searchPlaceholder = "Type to search…",
  label,
  disabled = false,
}: {
  options: SelectOption[];
  value: string;
  onChange: (id: string) => void;
  onQueryChange?: (query: string) => void;
  placeholder?: string;
  searchPlaceholder?: string;
  label?: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  const selected = useMemo(
    () => options.find((o) => o.id === value) ?? null,
    [options, value],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options.slice(0, 50);
    return options
      .filter(
        (o) =>
          o.label.toLowerCase().includes(q) ||
          (o.subtitle && o.subtitle.toLowerCase().includes(q)),
      )
      .slice(0, 50);
  }, [options, query]);

  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  return (
    <div ref={containerRef} className="relative">
      {label && <span className="block text-xs font-semibold text-muted mb-1">{label}</span>}
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-2 rounded-xl border border-[var(--control)] bg-[var(--input)] px-3.5 min-h-10 text-sm text-left hover:border-primary disabled:opacity-50"
      >
        <span className={selected ? "text-foreground truncate" : "text-muted truncate"}>
          {selected ? selected.label : placeholder}
        </span>
        <ChevronDown size={15} className="text-muted shrink-0" aria-hidden />
      </button>

      {open && (
        <div
          id={listId}
          role="listbox"
          className="absolute z-40 mt-1.5 w-full min-w-64 rounded-xl border border-border bg-[var(--card)] shadow-xl p-2 grid gap-1.5"
        >
          <div className="flex items-center gap-2 rounded-lg border border-[var(--control)] bg-[var(--input)] px-2.5 min-h-9 focus-within:border-primary">
            <Search size={14} className="text-muted shrink-0" aria-hidden />
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                onQueryChange?.(e.target.value);
              }}
              placeholder={searchPlaceholder}
              className="w-full min-w-0 border-0 bg-transparent p-0 min-h-0 text-sm focus:outline-none"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear filter"
                onClick={() => {
                  setQuery("");
                  onQueryChange?.("");
                }}
                className="text-muted hover:text-foreground"
              >
                <X size={13} />
              </button>
            )}
          </div>

          <div className="max-h-60 overflow-y-auto grid gap-0.5">
            {filtered.map((opt) => (
              <button
                key={opt.id}
                type="button"
                role="option"
                aria-selected={opt.id === value}
                onClick={() => {
                  onChange(opt.id);
                  setOpen(false);
                }}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm transition-colors ${
                  opt.id === value
                    ? "bg-[var(--selected)] text-[var(--selected-foreground)] font-semibold"
                    : "text-foreground hover:bg-[var(--card-elevated)]"
                }`}
              >
                <div className="truncate">{opt.label}</div>
                {opt.subtitle && (
                  <div className="text-xs text-muted truncate">{opt.subtitle}</div>
                )}
              </button>
            ))}
            {filtered.length === 0 && (
              <div className="px-3 py-4 text-xs text-center text-muted">
                No matching options.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
