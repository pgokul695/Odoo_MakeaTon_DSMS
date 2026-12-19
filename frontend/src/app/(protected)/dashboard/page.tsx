"use client";
import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Eye,
  EyeOff,
  LayoutGrid,
  RotateCcw,
} from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { DashboardWidgetCard } from "../../../components/widgets/DashboardWidgets";
import {
  getAuthorizedWidgets,
  getDefaultWidgetOrder,
} from "../../../lib/widgets";

export default function DashboardPage() {
  const { workspace, updatePrefs, resetPrefs, saving } = useWorkspace();
  const [customizing, setCustomizing] = useState(false);

  const school = workspace?.active_school;
  if (!workspace || !school) return null;

  const authorized = getAuthorizedWidgets(school);
  const widgetMap = new Map(authorized.map((w) => [w.id, w]));
  const hidden = new Set(workspace.workspace_preferences.hidden_widgets || []);

  const defaultOrder = getDefaultWidgetOrder(school);
  const savedOrder = workspace.workspace_preferences.widget_order;
  const resolvedOrder = [
    ...(savedOrder ?? defaultOrder).filter((id) => widgetMap.has(id)),
    ...authorized
      .map((w) => w.id)
      .filter((id) => !(savedOrder ?? defaultOrder).includes(id)),
  ];

  const visibleWidgets = resolvedOrder.filter((id) => {
    const def = widgetMap.get(id);
    if (!def) return false;
    if (savedOrder) return !hidden.has(id) || !def.optional;
    return defaultOrder.includes(id) && (!hidden.has(id) || !def.optional);
  });

  const showQuickLinks = visibleWidgets.includes("quick_links");
  const bodyWidgets = visibleWidgets.filter((id) => id !== "quick_links");
  const primaryIds = new Set([
    "action_centre",
    "schedule_overview",
    "finance_overview",
    "learning_progress",
    "licence_overview",
    "fleet_overview",
    "garage_overview",
    "availability_overview",
    "crm_overview",
    "enrollment_overview",
    "documents_overview",
    "user_management_summary",
    "linked_learners",
  ]);
  const primaryWidgets = bodyWidgets.filter((id) => primaryIds.has(id));
  const secondaryWidgets = bodyWidgets.filter((id) => !primaryIds.has(id));

  async function saveOrder(nextOrder: string[]) {
    await updatePrefs({ widget_order: nextOrder }).catch(() => {});
  }

  async function toggleHidden(id: string) {
    const next = new Set(hidden);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    await updatePrefs({ hidden_widgets: Array.from(next) }).catch(() => {});
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4">
        <div>
          <h1>Hello, {workspace.user.name}</h1>
          <p className="text-sm text-muted mt-1">
            {school.name} ·{" "}
            <span className="capitalize">{school.roles.join(", ")}</span>{" "}
            workspace
          </p>
        </div>
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-full border border-border bg-[var(--card)] px-3.5 min-h-10 text-xs font-semibold text-muted hover:text-foreground hover:border-[var(--border-accent)]"
          onClick={() => setCustomizing(true)}
        >
          <LayoutGrid size={15} aria-hidden />
          Customize layout
        </button>
      </div>

      {showQuickLinks && (
        <DashboardWidgetCard
          key={`${school.id}:quick_links`}
          widgetId="quick_links"
          title="Quick links"
          school={school}
        />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {primaryWidgets.length > 0 && (
          <div className="lg:col-span-7 grid gap-6">
            {primaryWidgets.map((id) => {
              const def = widgetMap.get(id);
              if (!def) return null;
              return (
                <DashboardWidgetCard
                  key={`${school.id}:${id}`}
                  widgetId={id}
                  title={def.title}
                  school={school}
                />
              );
            })}
          </div>
        )}
        {secondaryWidgets.length > 0 && (
          <div
            className={
              (primaryWidgets.length > 0 ? "lg:col-span-5" : "lg:col-span-12") +
              " grid gap-6"
            }
          >
            {secondaryWidgets.map((id) => {
              const def = widgetMap.get(id);
              if (!def) return null;
              return (
                <DashboardWidgetCard
                  key={`${school.id}:${id}`}
                  widgetId={id}
                  title={def.title}
                  school={school}
                />
              );
            })}
          </div>
        )}
      </div>

      <Drawer
        open={customizing}
        title="Customize dashboard widgets"
        description="Reorder or toggle optional widgets for this school."
        onClose={() => setCustomizing(false)}
      >
        <div className="grid gap-3">
          {resolvedOrder.map((id, idx) => {
            const def = widgetMap.get(id);
            if (!def) return null;
            const isVisible = visibleWidgets.includes(id);
            return (
              <div
                key={id}
                className="flex items-center justify-between gap-2 p-3 rounded-xl border border-border bg-[var(--card-elevated)]"
              >
                <div className="min-w-0">
                  <div className="font-semibold text-sm truncate">
                    {def.title}
                  </div>
                  <div className="text-xs text-muted truncate">
                    {def.description}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label={`Move ${def.title} up`}
                    disabled={saving || idx === 0}
                    className="grid place-items-center size-9 rounded-lg hover:bg-[var(--card)]"
                    onClick={() => {
                      const copy = [...resolvedOrder];
                      [copy[idx - 1], copy[idx]] = [copy[idx], copy[idx - 1]];
                      saveOrder(copy);
                    }}
                  >
                    <ArrowUp size={15} />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${def.title} down`}
                    disabled={saving || idx === resolvedOrder.length - 1}
                    className="grid place-items-center size-9 rounded-lg hover:bg-[var(--card)]"
                    onClick={() => {
                      const copy = [...resolvedOrder];
                      [copy[idx + 1], copy[idx]] = [copy[idx], copy[idx + 1]];
                      saveOrder(copy);
                    }}
                  >
                    <ArrowDown size={15} />
                  </button>
                  {def.optional && (
                    <button
                      type="button"
                      aria-label={
                        isVisible ? `Hide ${def.title}` : `Show ${def.title}`
                      }
                      disabled={saving}
                      className="grid place-items-center size-9 rounded-lg hover:bg-[var(--card)] text-muted"
                      onClick={() => {
                        if (!savedOrder) {
                          saveOrder(resolvedOrder).then(() => toggleHidden(id));
                        } else {
                          toggleHidden(id);
                        }
                      }}
                    >
                      {isVisible ? <Eye size={15} /> : <EyeOff size={15} />}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          <button
            type="button"
            disabled={saving}
            className="action flex items-center gap-2 pt-2"
            onClick={() => resetPrefs().then(() => setCustomizing(false))}
          >
            <RotateCcw size={15} />
            Restore role defaults
          </button>
        </div>
      </Drawer>
    </div>
  );
}
