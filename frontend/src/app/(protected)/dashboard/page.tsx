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
    ...defaultOrder.filter((id) => !(savedOrder ?? defaultOrder).includes(id)),
  ];

  const visibleWidgets = resolvedOrder.filter(
    (id) => !hidden.has(id) || widgetMap.get(id)?.optional === false,
  );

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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Hello, {workspace.user.name}</h1>
          <p className="text-sm text-muted mt-1">
            Your {school.roles.join(", ")} workspace at {school.name}
          </p>
        </div>
        <button
          type="button"
          className="action flex items-center gap-2 min-h-11 px-3 rounded-full border border-border bg-surface"
          onClick={() => setCustomizing(true)}
        >
          <LayoutGrid size={16} aria-hidden />
          Customize layout
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {visibleWidgets.map((id) => {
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

      <Drawer
        open={customizing}
        title="Customize dashboard widgets"
        description="Reorder or hide optional widgets for this school."
        onClose={() => setCustomizing(false)}
      >
        <div className="grid gap-3">
          {resolvedOrder.map((id, idx) => {
            const def = widgetMap.get(id);
            if (!def) return null;
            const isHidden = hidden.has(id) && def.optional;
            return (
              <div
                key={id}
                className="flex items-center justify-between gap-2 p-3 rounded-xl border border-border bg-secondary"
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
                    className="grid place-items-center size-9 rounded-lg hover:bg-surface"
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
                    className="grid place-items-center size-9 rounded-lg hover:bg-surface"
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
                        isHidden ? `Show ${def.title}` : `Hide ${def.title}`
                      }
                      disabled={saving}
                      className="grid place-items-center size-9 rounded-lg hover:bg-surface text-muted"
                      onClick={() => toggleHidden(id)}
                    >
                      {isHidden ? <EyeOff size={15} /> : <Eye size={15} />}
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
