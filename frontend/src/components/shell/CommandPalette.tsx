"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Command, LoaderCircle, Search } from "lucide-react";
import { SearchResult, searchWorkspace } from "../../lib/api";
import {
  RegistryEntry,
  getAuthorizedEntries,
  scoreEntryMatch,
} from "../../lib/registry";
import { useWorkspace } from "../WorkspaceContext";
import { RegistryIcon } from "./RegistryIcon";

type PaletteItem =
  | { kind: "entry"; key: string; entry: RegistryEntry }
  | {
      kind: "recent";
      key: string;
      label: string;
      subtitle: string;
      route: string;
    }
  | { kind: "record"; key: string; result: SearchResult };

export function CommandPalette() {
  const router = useRouter();
  const {
    workspace,
    commandPaletteOpen,
    setCommandPaletteOpen,
    switchSchool,
    recordRecent,
    cycleTheme,
    resetPrefs,
  } = useWorkspace();

  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [records, setRecords] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);

  const school = workspace?.active_school ?? null;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen(!commandPaletteOpen);
      } else if (e.key === "Escape" && commandPaletteOpen) {
        e.preventDefault();
        setCommandPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [commandPaletteOpen, setCommandPaletteOpen]);

  useEffect(() => {
    if (commandPaletteOpen) {
      previousFocus.current = document.activeElement as HTMLElement | null;
      requestAnimationFrame(() => inputRef.current?.focus());
    } else {
      previousFocus.current?.focus();
    }
  }, [commandPaletteOpen]);

  useEffect(() => {
    if (!commandPaletteOpen || !school) return;
    const trimmed = query.trim();
    if (!trimmed) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setSearching(true);
      setSearchError("");
      searchWorkspace(school.id, trimmed, controller.signal)
        .then((res) => {
          setRecords(res.results);
          setSearching(false);
        })
        .catch((err) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setSearchError((err as Error).message || "Search failed");
          setSearching(false);
        });
    }, 180);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [commandPaletteOpen, query, school]);

  const items: PaletteItem[] = useMemo(() => {
    const entries = getAuthorizedEntries(school, "command_palette")
      .map((entry) => ({ entry, score: scoreEntryMatch(entry, query) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .map((x) => ({
        kind: "entry" as const,
        key: "entry:" + x.entry.id,
        entry: x.entry,
      }));

    const recents: PaletteItem[] = !query.trim()
      ? (workspace?.workspace_preferences.recent_destinations || [])
          .slice(0, 4)
          .map((r) => ({
            kind: "recent" as const,
            key: "recent:" + r.route,
            label: r.label,
            subtitle: r.entity_type ? `Recent ${r.entity_type}` : "Recent page",
            route: r.route,
          }))
      : [];

    const recordItems: PaletteItem[] = records.map((r) => ({
      kind: "record" as const,
      key: `record:${r.entity_type}:${r.entity_id}`,
      result: r,
    }));

    return [...recordItems, ...entries, ...recents];
  }, [query, records, school, workspace?.workspace_preferences]);

  function closePalette() {
    setQuery("");
    setActiveIndex(0);
    setRecords([]);
    setSearchError("");
    setSearching(false);
    setCommandPaletteOpen(false);
  }

  async function activate(item: PaletteItem) {
    closePalette();
    if (item.kind === "entry") {
      if (item.entry.href) {
        recordRecent({
          id: item.entry.id,
          label: item.entry.label,
          route: item.entry.href,
        });
        router.push(item.entry.href);
      } else if (item.entry.actionId === "toggle_theme") {
        await cycleTheme().catch(() => {});
      } else if (item.entry.actionId === "reset_workspace") {
        await resetPrefs().catch(() => {});
      }
      return;
    }
    if (item.kind === "recent") {
      router.push(item.route);
      return;
    }
    if (item.kind === "record") {
      const { result } = item;
      if (
        result.entity_type === "school" &&
        typeof result.metadata?.school_id === "string"
      ) {
        await switchSchool(result.metadata.school_id);
        router.push("/dashboard");
        return;
      }
      recordRecent({
        id: result.entity_id,
        label: result.title,
        route: result.route,
        entity_type: result.entity_type,
      });
      router.push(result.route);
    }
  }

  if (!commandPaletteOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-start justify-center bg-[var(--scrim)] px-4 pt-[12vh]"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) closePalette();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl rounded-2xl border border-border bg-[var(--card)] p-3 text-foreground shadow-2xl"
      >
        <div className="flex items-center gap-2 border-b border-border px-2 pb-3">
          <Search size={17} className="text-muted shrink-0" aria-hidden />
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(e) => {
              const val = e.target.value;
              setQuery(val);
              setActiveIndex(0);
              if (!val.trim()) {
                setRecords([]);
                setSearching(false);
                setSearchError("");
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIndex((i) =>
                  items.length ? (i + 1) % items.length : 0,
                );
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIndex((i) =>
                  items.length ? (i - 1 + items.length) % items.length : 0,
                );
              } else if (e.key === "Enter" && items[activeIndex]) {
                e.preventDefault();
                activate(items[activeIndex]);
              }
            }}
            placeholder="Search pages, actions, learners, or staff…"
            aria-label="Search commands and records"
            aria-controls="command-results"
            className="min-w-0 flex-1 bg-transparent border-0 p-0 min-h-8 text-sm outline-none placeholder:text-muted focus:outline-none"
          />
          {searching && (
            <LoaderCircle
              size={16}
              className="text-muted motion-safe:animate-spin shrink-0"
              aria-label="Searching"
            />
          )}
          <button
            type="button"
            aria-label="Close command palette"
            onClick={() => closePalette()}
            className="rounded border border-border px-1.5 py-0.5 text-[10px] font-medium text-muted hover:text-foreground shrink-0"
          >
            ESC
          </button>
        </div>

        <div
          id="command-results"
          role="listbox"
          aria-label="Search results"
          className="mt-2 max-h-[60vh] overflow-y-auto grid gap-0.5"
        >
          {searchError && (
            <p role="alert" className="mx-1">
              {searchError}
            </p>
          )}
          {!searching && items.length === 0 && (
            <p className="px-3 py-8 text-center text-sm text-muted">
              No matching pages, actions, or records.
            </p>
          )}
          {items.map((item, idx) => {
            const active = idx === activeIndex;
            const cls =
              "flex min-h-11 w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-primary " +
              (active
                ? "bg-[var(--card-elevated)] text-foreground"
                : "text-muted hover:text-foreground");
            if (item.kind === "entry") {
              return (
                <button
                  key={item.key}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className={cls}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => activate(item)}
                >
                  <span className="flex items-center gap-3 min-w-0">
                    <span className="text-muted shrink-0">
                      <RegistryIcon id={item.entry.icon} size={16} />
                    </span>
                    <span className="min-w-0">
                      <span className="block text-[10px] uppercase tracking-wider text-[var(--faint-foreground)]">
                        {item.entry.category}
                      </span>
                      <span className="block font-medium truncate">
                        {item.entry.label}
                      </span>
                    </span>
                  </span>
                  <ArrowUpRight size={14} className="shrink-0 opacity-70" aria-hidden />
                </button>
              );
            }
            if (item.kind === "recent") {
              return (
                <button
                  key={item.key}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className={cls}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => activate(item)}
                >
                  <span className="min-w-0">
                    <span className="block text-[10px] uppercase tracking-wider text-[var(--faint-foreground)]">
                      {item.subtitle}
                    </span>
                    <span className="block font-medium truncate">
                      {item.label}
                    </span>
                  </span>
                  <ArrowUpRight size={14} className="shrink-0 opacity-70" aria-hidden />
                </button>
              );
            }
            return (
              <button
                key={item.key}
                type="button"
                role="option"
                aria-selected={active}
                className={cls}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => activate(item)}
              >
                <span className="min-w-0">
                  <span className="block text-[10px] uppercase tracking-wider text-[var(--faint-foreground)]">
                    {item.result.entity_type}
                  </span>
                  <span className="block font-medium truncate">
                    {item.result.title}
                  </span>
                  {item.result.subtitle && (
                    <span className="block text-xs text-muted truncate">
                      {item.result.subtitle}
                    </span>
                  )}
                </span>
                <ArrowUpRight size={14} className="shrink-0 opacity-70" aria-hidden />
              </button>
            );
          })}
        </div>

        <div className="mt-2 flex items-center gap-4 border-t border-border px-2 pt-2 text-[10px] text-muted">
          <span>
            <Command size={11} className="mr-1 inline" aria-hidden />K to open
          </span>
          <span>↑↓ to navigate</span>
          <span>Enter to select</span>
        </div>
      </div>
    </div>
  );
}
