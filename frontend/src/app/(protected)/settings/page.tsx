"use client";
import { useState } from "react";
import { RotateCcw } from "lucide-react";
import ThemeSwitcher from "../../../app/theme";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Dialog } from "../../../components/ui/Dialog";
import { Density, ReducedMotionPref } from "../../../lib/api";
import { getAuthorizedEntries } from "../../../lib/registry";

export default function SettingsPage() {
  const { workspace, updatePrefs, resetPrefs, saving } = useWorkspace();
  const [confirmReset, setConfirmReset] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  if (!workspace || !workspace.active_school) return null;

  const school = workspace.active_school;
  const globalPrefs = workspace.global_preferences;
  const wsPrefs = workspace.workspace_preferences;
  const destinations = getAuthorizedEntries(school, "sidebar").filter(
    (e) => e.href,
  );

  async function save(patch: Parameters<typeof updatePrefs>[0], msg: string) {
    setError("");
    setNotice("");
    try {
      await updatePrefs(patch);
      setNotice(msg);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="grid gap-6 max-w-3xl">
      <div>
        <h1>Workspace settings</h1>
        <p className="text-sm text-muted mt-1">
          Appearance applies across your account. Layout preferences are saved
          per school ({school.name}).
        </p>
      </div>

      {notice && <p className="notice">{notice}</p>}
      {error && <p role="alert">{error}</p>}

      <section className="panel grid gap-5">
        <h2>Account appearance</h2>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <strong>Color theme</strong>
            <p className="text-sm text-muted">
              Light, dark, or follow your operating system.
            </p>
          </div>
          <ThemeSwitcher authenticated />
        </div>

        <label className="grid gap-1 max-w-xs">
          Interface density
          <select
            disabled={saving}
            value={globalPrefs.density}
            onChange={(e) =>
              save(
                { density: e.target.value as Density },
                "Interface density updated.",
              )
            }
          >
            <option value="comfortable">Comfortable</option>
            <option value="compact">Compact</option>
          </select>
        </label>

        <label className="grid gap-1 max-w-xs">
          Reduced motion
          <select
            disabled={saving}
            value={globalPrefs.reduced_motion}
            onChange={(e) =>
              save(
                { reduced_motion: e.target.value as ReducedMotionPref },
                "Motion preference updated.",
              )
            }
          >
            <option value="system">Follow system</option>
            <option value="reduce">Reduce motion</option>
            <option value="no-preference">Allow motion</option>
          </select>
        </label>
      </section>

      <section className="panel grid gap-5">
        <h2>{school.name} workspace layout</h2>

        <label className="grid gap-1 max-w-xs">
          Default destination
          <select
            disabled={saving}
            value={wsPrefs.default_destination || ""}
            onChange={(e) =>
              save(
                {
                  default_destination: e.target.value || null,
                },
                "Default destination updated.",
              )
            }
          >
            <option value="">Overview</option>
            {destinations.map((d) => (
              <option key={d.id} value={d.href}>
                {d.label}
              </option>
            ))}
          </select>
        </label>

        <label className="grid gap-1 max-w-xs">
          Sidebar layout
          <select
            disabled={saving}
            value={wsPrefs.sidebar_collapsed ? "collapsed" : "expanded"}
            onChange={(e) =>
              save(
                { sidebar_collapsed: e.target.value === "collapsed" },
                "Sidebar preference updated.",
              )
            }
          >
            <option value="expanded">Expanded with labels</option>
            <option value="collapsed">Compact icon-only</option>
          </select>
        </label>

        <label className="grid gap-1 max-w-xs">
          Default table page size
          <select
            disabled={saving}
            value={wsPrefs.users_view_prefs?.page_size ?? 20}
            onChange={(e) =>
              save(
                {
                  users_view_prefs: {
                    default_tab: wsPrefs.users_view_prefs?.default_tab ?? "members",
                    sort_by: wsPrefs.users_view_prefs?.sort_by ?? "name",
                    sort_dir: wsPrefs.users_view_prefs?.sort_dir ?? "asc",
                    group_by: wsPrefs.users_view_prefs?.group_by ?? "none",
                    visible_columns: wsPrefs.users_view_prefs?.visible_columns ?? [
                      "email",
                      "roles",
                      "status",
                      "joined",
                      "last_active",
                    ],
                    page_size: Number(e.target.value),
                  },
                },
                "Default page size updated.",
              )
            }
          >
            <option value={10}>10 rows</option>
            <option value={20}>20 rows</option>
            <option value={50}>50 rows</option>
            <option value={100}>100 rows</option>
          </select>
        </label>

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-4">
          <div>
            <strong>Restore school defaults</strong>
            <p className="text-sm text-muted">
              Reset pinned quick links, widget order, hidden widgets, and
              sidebar state for {school.name}.
            </p>
          </div>
          <button
            type="button"
            disabled={saving}
            className="action flex items-center gap-2 min-h-11 px-3 rounded-full border border-border"
            onClick={() => setConfirmReset(true)}
          >
            <RotateCcw size={16} aria-hidden />
            Restore defaults
          </button>
        </div>
      </section>

      <Dialog
        open={confirmReset}
        title="Restore workspace defaults?"
        description={`This resets your pinned quick links and dashboard widget layout for ${school.name}.`}
        onClose={() => setConfirmReset(false)}
      >
        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            className="action px-4 min-h-11"
            onClick={() => setConfirmReset(false)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            onClick={async () => {
              setConfirmReset(false);
              try {
                await resetPrefs();
                setNotice("Workspace defaults restored.");
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            Restore defaults
          </button>
        </div>
      </Dialog>
    </div>
  );
}
