"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api } from "../../../lib/api";
import {
  ArrowDown,
  ArrowUp,
  Check,
  Eye,
  EyeOff,
  GripVertical,
  LayoutGrid,
  Plus,
  RotateCcw,
  X,
} from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DashboardWidgetCard } from "../../../components/widgets/DashboardWidgets";
import { WidgetLibraryModal } from "../../../components/widgets/WidgetLibraryModal";
import {
  WidgetSize,
  getAuthorizedWidgets,
  getDefaultWidgetOrder,
  resolveWidgetSize,
} from "../../../lib/widgets";

const SIZE_LABELS: Record<WidgetSize, string> = {
  small: "Small",
  half: "Half",
  full: "Full",
};

function gridSpanClass(size: WidgetSize): string {
  if (size === "full") return "col-span-1 md:col-span-6 lg:col-span-12";
  if (size === "small") return "col-span-1 md:col-span-3 lg:col-span-4";
  return "col-span-1 md:col-span-3 lg:col-span-6";
}

function sameStringArray(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

function sameSizeMap(
  a: Record<string, WidgetSize>,
  b: Record<string, WidgetSize>,
): boolean {
  const keysA = Object.keys(a).sort();
  const keysB = Object.keys(b).sort();
  if (!sameStringArray(keysA, keysB)) return false;
  return keysA.every((k) => a[k] === b[k]);
}

export default function DashboardPage() {
  const { workspace, updatePrefs, resetPrefs, saving } = useWorkspace();
  const [customizing, setCustomizing] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [dragOverId, setDragOverId] = useState<string | null>(null);

  // Draft layout state while in inline editing mode
  const [draftOrder, setDraftOrder] = useState<string[]>([]);
  const [draftHidden, setDraftHidden] = useState<string[]>([]);
  const [draftSizes, setDraftSizes] = useState<Record<string, WidgetSize>>({});
  const [onboarding, setOnboarding] = useState<{
    school_id: string;
    dismissed: boolean;
    completed_count: number;
    total_count: number;
  } | null>(null);

  const school = workspace?.active_school;
  const prefs = workspace?.workspace_preferences;
  const isOwnerOrAdmin = Boolean(
    school?.roles.includes("owner") || school?.roles.includes("admin"),
  );

  useEffect(() => {
    if (!school?.id || !isOwnerOrAdmin) return;
    let live = true;
    api<{
      school_id: string;
      dismissed: boolean;
      completed_count: number;
      total_count: number;
    }>(`/schools/${school.id}/onboarding`)
      .then((res) => {
        if (live) setOnboarding(res);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [school?.id, isOwnerOrAdmin]);

  const authorized = useMemo(
    () => (school ? getAuthorizedWidgets(school) : []),
    [school],
  );
  const widgetMap = useMemo(
    () => new Map(authorized.map((w) => [w.id, w])),
    [authorized],
  );
  const defaultOrder = useMemo(
    () => (school ? getDefaultWidgetOrder(school) : []),
    [school],
  );

  // Compute the committed (saved) layout for currently authorized widgets
  const committedState = useMemo(() => {
    const savedOrder = prefs?.widget_order ?? null;
    const savedHidden = new Set(prefs?.hidden_widgets || []);
    const savedSizes = prefs?.widget_sizes || {};

    const baseOrder = savedOrder
      ? [
          ...savedOrder.filter((id) => widgetMap.has(id)),
          ...authorized
            .map((w) => w.id)
            .filter((id) => !savedOrder.includes(id)),
        ]
      : [
          ...defaultOrder.filter((id) => widgetMap.has(id)),
          ...authorized
            .map((w) => w.id)
            .filter((id) => !defaultOrder.includes(id)),
        ];

    const hiddenList = authorized
      .map((w) => w.id)
      .filter((id) => {
        const def = widgetMap.get(id);
        if (!def) return false;
        if (savedOrder) return savedHidden.has(id) && def.optional;
        // Before custom order is saved, only defaultOrder widgets are shown by default
        return (
          (!defaultOrder.includes(id) || savedHidden.has(id)) && def.optional
        );
      });

    const sizeMap: Record<string, WidgetSize> = {};
    for (const def of authorized) {
      sizeMap[def.id] = resolveWidgetSize(def, savedSizes[def.id]);
    }

    return { order: baseOrder, hidden: hiddenList, sizes: sizeMap };
  }, [authorized, defaultOrder, prefs, widgetMap]);

  const activeOrder = customizing ? draftOrder : committedState.order;
  const activeHiddenSet = useMemo(
    () => new Set(customizing ? draftHidden : committedState.hidden),
    [customizing, draftHidden, committedState.hidden],
  );
  const activeSizes = customizing ? draftSizes : committedState.sizes;

  const visibleWidgets = useMemo(
    () =>
      activeOrder.filter((id) => {
        const def = widgetMap.get(id);
        return Boolean(def && (!activeHiddenSet.has(id) || !def.optional));
      }),
    [activeOrder, activeHiddenSet, widgetMap],
  );

  const hiddenWidgets = useMemo(
    () =>
      activeOrder.filter((id) => {
        const def = widgetMap.get(id);
        return Boolean(def && def.optional && activeHiddenSet.has(id));
      }),
    [activeOrder, activeHiddenSet, widgetMap],
  );

  const isDirty = useMemo(() => {
    if (!customizing) return false;
    return (
      !sameStringArray(draftOrder, committedState.order) ||
      !sameStringArray(
        [...draftHidden].sort(),
        [...committedState.hidden].sort(),
      ) ||
      !sameSizeMap(draftSizes, committedState.sizes)
    );
  }, [customizing, draftOrder, draftHidden, draftSizes, committedState]);

  useEffect(() => {
    if (!isDirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [isDirty]);

  if (!workspace || !school) return null;

  function enterCustomizeMode() {
    setDraftOrder([...committedState.order]);
    setDraftHidden([...committedState.hidden]);
    setDraftSizes({ ...committedState.sizes });
    setCustomizing(true);
  }

  function cancelCustomizeMode() {
    if (isDirty && !window.confirm("Discard unsaved dashboard layout changes?")) {
      return;
    }
    setLibraryOpen(false);
    setCustomizing(false);
  }

  async function saveLayout() {
    // Preserve any saved preferences for widgets belonging to temporarily disabled extensions
    const disabledOrder = (prefs?.widget_order ?? []).filter(
      (id) => !widgetMap.has(id),
    );
    const disabledHidden = (prefs?.hidden_widgets ?? []).filter(
      (id) => !widgetMap.has(id),
    );
    const preservedSizes: Record<string, WidgetSize> = {};
    for (const [k, v] of Object.entries(prefs?.widget_sizes ?? {})) {
      if (!widgetMap.has(k) && (v === "small" || v === "half" || v === "full")) {
        preservedSizes[k] = v;
      }
    }

    await updatePrefs({
      widget_order: [...draftOrder, ...disabledOrder],
      hidden_widgets: [...draftHidden, ...disabledHidden],
      widget_sizes: { ...preservedSizes, ...draftSizes },
    });
    setLibraryOpen(false);
    setCustomizing(false);
  }

  async function handleRestoreDefaults() {
    if (
      !window.confirm(
        "Restore the default dashboard layout, widget visibility, and sizes for your role?",
      )
    ) {
      return;
    }
    await resetPrefs();
    setLibraryOpen(false);
    setCustomizing(false);
  }

  function moveVisibleWidget(id: string, direction: -1 | 1) {
    const idx = visibleWidgets.indexOf(id);
    const targetIdx = idx + direction;
    if (idx < 0 || targetIdx < 0 || targetIdx >= visibleWidgets.length) return;
    const targetId = visibleWidgets[targetIdx];
    const orderCopy = [...draftOrder];
    const a = orderCopy.indexOf(id);
    const b = orderCopy.indexOf(targetId);
    if (a < 0 || b < 0) return;
    [orderCopy[a], orderCopy[b]] = [orderCopy[b], orderCopy[a]];
    setDraftOrder(orderCopy);
  }

  function reorderByDrop(sourceId: string, targetId: string) {
    if (sourceId === targetId) return;
    const orderCopy = [...draftOrder];
    const fromIdx = orderCopy.indexOf(sourceId);
    const toIdx = orderCopy.indexOf(targetId);
    if (fromIdx < 0 || toIdx < 0) return;
    const [moved] = orderCopy.splice(fromIdx, 1);
    orderCopy.splice(toIdx, 0, moved);
    setDraftOrder(orderCopy);
  }

  function hideWidget(id: string) {
    const def = widgetMap.get(id);
    if (!def || !def.optional) return;
    setDraftHidden((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }

  function addOrRestoreWidget(id: string) {
    if (!widgetMap.has(id)) return;
    setDraftHidden((prev) => prev.filter((item) => item !== id));
    setDraftOrder((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }

  function changeWidgetSize(id: string, size: WidgetSize) {
    const def = widgetMap.get(id);
    if (!def || !def.supportedSizes.includes(size)) return;
    setDraftSizes((prev) => ({ ...prev, [id]: size }));
  }

  return (
    <div className="grid gap-6 min-w-0">
      {onboarding &&
        onboarding.school_id === school.id &&
        isOwnerOrAdmin &&
        !onboarding.dismissed &&
        onboarding.completed_count < onboarding.total_count && (
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-primary/30 bg-primary/5 p-4">
            <div>
              <p className="text-sm font-semibold text-foreground">
                Finish setting up {school.name} ({onboarding.completed_count} of{" "}
                {onboarding.total_count} steps completed)
              </p>
              <p className="text-xs text-muted mt-0.5">
                Configure operating hours, courses, instructors, fleet vehicles, and payment options in any order.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Link href="/onboarding" className="btn-primary text-xs">
                Continue setup
              </Link>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={async () => {
                  await api(
                    `/schools/${school.id}/onboarding`,
                    { dismissed: true },
                    "PATCH",
                  );
                  setOnboarding((prev) =>
                    prev ? { ...prev, dismissed: true } : prev,
                  );
                }}
              >
                Dismiss
              </button>
            </div>
          </div>
        )}
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4 min-w-0">
        <div className="min-w-0">
          <h1>Hello, {workspace.user.name}</h1>
          <p className="text-sm text-muted mt-1">
            {school.name} ·{" "}
            <span className="capitalize">{school.roles.join(", ")}</span>{" "}
            workspace
          </p>
        </div>
        {!customizing ? (
          <button
            type="button"
            className="inline-flex items-center gap-2 rounded-full border border-border bg-[var(--card)] px-3.5 min-h-10 text-xs font-semibold text-muted hover:text-foreground hover:border-[var(--border-accent)] shrink-0"
            onClick={enterCustomizeMode}
          >
            <LayoutGrid size={15} aria-hidden />
            Customize layout
          </button>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-secondary !min-h-9 !px-3 text-xs"
              onClick={() => setLibraryOpen(true)}
            >
              <Plus size={14} aria-hidden />
              Add widget
            </button>
            <button
              type="button"
              disabled={saving}
              className="btn-secondary !min-h-9 !px-3 text-xs"
              onClick={handleRestoreDefaults}
            >
              <RotateCcw size={14} aria-hidden />
              Restore defaults
            </button>
            <button
              type="button"
              disabled={saving}
              className="btn-secondary !min-h-9 !px-3 text-xs"
              onClick={cancelCustomizeMode}
            >
              <X size={14} aria-hidden />
              Cancel
            </button>
            <button
              type="button"
              disabled={saving || !isDirty}
              className="btn-primary !min-h-9 !px-3.5 text-xs"
              onClick={saveLayout}
            >
              <Check size={14} aria-hidden />
              {saving ? "Saving…" : "Save layout"}
            </button>
          </div>
        )}
      </div>

      {customizing && (
        <div
          role="region"
          aria-label="Dashboard layout editing controls"
          className="panel flex flex-wrap items-center justify-between gap-3 border-[var(--border-accent)] bg-[var(--card-elevated)]"
        >
          <div className="min-w-0">
            <p className="text-sm font-semibold text-foreground">
              Editing dashboard layout
              {isDirty && (
                <span className="ml-2 badge text-[11px]">Unsaved changes</span>
              )}
            </p>
            <p className="text-xs text-muted mt-0.5">
              Drag widgets by their handle or use the arrow buttons to reorder,
              choose supported widths, or hide optional widgets.
            </p>
          </div>
          {hiddenWidgets.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted mr-1">Hidden:</span>
              {hiddenWidgets.slice(0, 4).map((id) => {
                const def = widgetMap.get(id);
                if (!def) return null;
                return (
                  <button
                    key={id}
                    type="button"
                    className="inline-flex items-center gap-1 rounded-full border border-border bg-[var(--card)] px-2.5 min-h-8 text-xs font-medium text-foreground hover:border-[var(--border-accent)]"
                    onClick={() => addOrRestoreWidget(id)}
                  >
                    <Eye size={12} aria-hidden />
                    Restore {def.title}
                  </button>
                );
              })}
              {hiddenWidgets.length > 4 && (
                <button
                  type="button"
                  className="text-xs font-semibold text-primary px-2 min-h-8"
                  onClick={() => setLibraryOpen(true)}
                >
                  +{hiddenWidgets.length - 4} more
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {visibleWidgets.length === 0 ? (
        <section className="panel grid gap-3 justify-items-start">
          <h3>No widgets visible</h3>
          <p className="text-sm text-muted">
            All optional widgets are currently hidden. Critical operational
            alerts remain available in the Notifications inbox.
          </p>
          <button
            type="button"
            className="btn-primary text-xs"
            onClick={() => {
              if (!customizing) enterCustomizeMode();
              setLibraryOpen(true);
            }}
          >
            <Plus size={14} aria-hidden />
            Add widgets
          </button>
        </section>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-6 lg:grid-cols-12 gap-6 items-start min-w-0">
          {visibleWidgets.map((id, idx) => {
            const def = widgetMap.get(id);
            if (!def) return null;
            const size = activeSizes[id] ?? def.defaultSize;
            const isDragTarget = dragOverId === id && draggedId !== id;

            return (
              <div
                key={`${school.id}:${id}`}
                draggable={customizing}
                onDragStart={(e) => {
                  if (!customizing) return;
                  setDraggedId(id);
                  e.dataTransfer.effectAllowed = "move";
                  e.dataTransfer.setData("text/plain", id);
                }}
                onDragOver={(e) => {
                  if (!customizing || !draggedId) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = "move";
                  if (dragOverId !== id) setDragOverId(id);
                }}
                onDragLeave={() => {
                  if (dragOverId === id) setDragOverId(null);
                }}
                onDrop={(e) => {
                  if (!customizing) return;
                  e.preventDefault();
                  const src = draggedId || e.dataTransfer.getData("text/plain");
                  if (src) reorderByDrop(src, id);
                  setDraggedId(null);
                  setDragOverId(null);
                }}
                onDragEnd={() => {
                  setDraggedId(null);
                  setDragOverId(null);
                }}
                className={`${gridSpanClass(size)} min-w-0 grid gap-2 transition-all ${
                  customizing
                    ? `rounded-2xl border border-dashed p-2.5 ${
                        isDragTarget
                          ? "border-primary bg-[var(--card-elevated)]"
                          : "border-border bg-[var(--surface)]"
                      }`
                    : ""
                } ${draggedId === id ? "opacity-60" : ""}`}
              >
                {customizing && (
                  <div className="flex flex-wrap items-center justify-between gap-2 px-1 pb-1 border-b border-border/60 min-w-0">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span
                        className="grid place-items-center size-8 rounded-lg text-muted cursor-grab active:cursor-grabbing shrink-0"
                        title="Drag to reorder"
                        aria-hidden
                      >
                        <GripVertical size={15} />
                      </span>
                      <span className="text-xs font-semibold truncate">
                        {def.title}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      {def.supportedSizes.length > 1 && (
                        <div
                          className="inline-flex items-center rounded-lg border border-border bg-[var(--card)] p-0.5"
                          role="group"
                          aria-label={`${def.title} width`}
                        >
                          {def.supportedSizes.map((opt) => (
                            <button
                              key={opt}
                              type="button"
                              aria-pressed={size === opt}
                              className={`px-2 py-1 rounded-md text-[11px] font-semibold transition-colors ${
                                size === opt
                                  ? "bg-primary text-primary-foreground"
                                  : "text-muted hover:text-foreground"
                              }`}
                              onClick={() => changeWidgetSize(id, opt)}
                            >
                              {SIZE_LABELS[opt]}
                            </button>
                          ))}
                        </div>
                      )}

                      <button
                        type="button"
                        aria-label={`Move ${def.title} up`}
                        disabled={idx === 0}
                        className="grid place-items-center size-8 rounded-lg border border-border bg-[var(--card)] text-muted hover:text-foreground disabled:opacity-40"
                        onClick={() => moveVisibleWidget(id, -1)}
                      >
                        <ArrowUp size={14} />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move ${def.title} down`}
                        disabled={idx === visibleWidgets.length - 1}
                        className="grid place-items-center size-8 rounded-lg border border-border bg-[var(--card)] text-muted hover:text-foreground disabled:opacity-40"
                        onClick={() => moveVisibleWidget(id, 1)}
                      >
                        <ArrowDown size={14} />
                      </button>
                      {def.optional && (
                        <button
                          type="button"
                          aria-label={`Hide ${def.title}`}
                          className="grid place-items-center size-8 rounded-lg border border-border bg-[var(--card)] text-muted hover:text-[var(--error)]"
                          onClick={() => hideWidget(id)}
                        >
                          <EyeOff size={14} />
                        </button>
                      )}
                    </div>
                  </div>
                )}

                <div className="min-w-0">
                  <DashboardWidgetCard
                    key={
                      id === "quick_links"
                        ? `${school.id}:${id}`
                        : `${school.id}:${prefs?.selected_branch_id ?? "all"}:${id}`
                    }
                    widgetId={id}
                    title={def.title}
                    school={school}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}

      <WidgetLibraryModal
        open={libraryOpen}
        authorizedWidgets={authorized}
        visibleIds={new Set(visibleWidgets)}
        onAddWidget={addOrRestoreWidget}
        onClose={() => setLibraryOpen(false)}
      />
    </div>
  );
}
