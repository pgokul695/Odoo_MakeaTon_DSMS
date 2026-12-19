"use client";
import { useMemo, useState } from "react";
import { Check, Plus, Search } from "lucide-react";
import { Dialog } from "../ui/Dialog";
import {
  WIDGET_CATEGORIES,
  WidgetCategory,
  WidgetDefinition,
} from "../../lib/widgets";

export function WidgetLibraryModal({
  open,
  authorizedWidgets,
  visibleIds,
  onAddWidget,
  onClose,
}: {
  open: boolean;
  authorizedWidgets: WidgetDefinition[];
  visibleIds: Set<string>;
  onAddWidget: (widgetId: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<
    WidgetCategory | "All"
  >("All");

  const availableCategories = useMemo(() => {
    const present = new Set(authorizedWidgets.map((w) => w.category));
    return WIDGET_CATEGORIES.filter((cat) => present.has(cat));
  }, [authorizedWidgets]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return authorizedWidgets.filter((w) => {
      if (selectedCategory !== "All" && w.category !== selectedCategory) {
        return false;
      }
      if (!q) return true;
      return (
        w.title.toLowerCase().includes(q) ||
        w.description.toLowerCase().includes(q) ||
        w.category.toLowerCase().includes(q) ||
        (w.extensionName && w.extensionName.toLowerCase().includes(q))
      );
    });
  }, [authorizedWidgets, query, selectedCategory]);

  const grouped = useMemo(() => {
    const map = new Map<WidgetCategory, WidgetDefinition[]>();
    for (const cat of WIDGET_CATEGORIES) {
      const items = filtered.filter((w) => w.category === cat);
      if (items.length > 0) map.set(cat, items);
    }
    return map;
  }, [filtered]);

  return (
    <Dialog
      open={open}
      title="Widget library"
      description="Add widgets available for your role and enabled school features."
      size="xl"
      onClose={onClose}
    >
      <div className="grid gap-4 min-w-0">
        <div className="relative">
          <Search
            size={16}
            className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted"
            aria-hidden
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search widgets by name, topic, or extension..."
            aria-label="Search widgets"
            className="w-full !pl-10"
          />
        </div>

        <div
          className="flex flex-wrap gap-2"
          role="tablist"
          aria-label="Widget categories"
        >
          <button
            type="button"
            role="tab"
            aria-selected={selectedCategory === "All"}
            className={`tab ${selectedCategory === "All" ? "tab-active" : ""}`}
            onClick={() => setSelectedCategory("All")}
          >
            All ({authorizedWidgets.length})
          </button>
          {availableCategories.map((cat) => (
            <button
              key={cat}
              type="button"
              role="tab"
              aria-selected={selectedCategory === cat}
              className={`tab ${selectedCategory === cat ? "tab-active" : ""}`}
              onClick={() => setSelectedCategory(cat)}
            >
              {cat}
            </button>
          ))}
        </div>

        <div className="grid gap-5 max-h-[55vh] overflow-y-auto pr-1 min-w-0">
          {grouped.size === 0 ? (
            <p className="text-sm text-muted py-6 text-center">
              No widgets match your search.
            </p>
          ) : (
            Array.from(grouped.entries()).map(([category, widgets]) => (
              <section key={category} className="grid gap-2.5 min-w-0">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted">
                  {category}
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 min-w-0">
                  {widgets.map((w) => {
                    const isAdded = visibleIds.has(w.id);
                    return (
                      <div
                        key={w.id}
                        className="flex items-start justify-between gap-3 p-3.5 rounded-xl border border-border bg-[var(--card-elevated)] min-w-0"
                      >
                        <div className="min-w-0 grid gap-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-sm text-foreground">
                              {w.title}
                            </span>
                            {w.extensionName && (
                              <span className="badge text-[11px]">
                                {w.extensionName}
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-muted leading-relaxed">
                            {w.description}
                          </p>
                          <p className="text-[11px] text-[var(--faint-foreground)]">
                            Sizes: {w.supportedSizes.join(" · ")}
                          </p>
                        </div>
                        {isAdded ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-border bg-[var(--card)] px-3 min-h-9 text-xs font-semibold text-muted shrink-0">
                            <Check size={14} aria-hidden />
                            Added
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="btn-primary !min-h-9 !px-3 text-xs shrink-0"
                            onClick={() => onAddWidget(w.id)}
                          >
                            <Plus size={14} aria-hidden />
                            Add
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            ))
          )}
        </div>

        <div className="flex justify-end pt-2 border-t border-border">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </Dialog>
  );
}
