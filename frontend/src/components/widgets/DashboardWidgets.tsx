"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  CheckCheck,
  Pin,
  PinOff,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import {
  ActionItem,
  ActiveSchoolContext,
  Invite,
  LearnerSummary,
  Member,
  NotificationItem,
  api,
  fetchActionItems,
  fetchNotifications,
  markNotificationRead,
} from "../../lib/api";
import {
  RegistryEntry,
  getAuthorizedEntries,
  getDefaultPinnedActionIds,
} from "../../lib/registry";
import { useWorkspace } from "../WorkspaceContext";
import { RegistryIcon } from "../shell/RegistryIcon";
import { Drawer } from "../ui/Drawer";

class WidgetErrorBoundary extends React.Component<
  { title: string; children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { title: string; children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return (
        <section className="panel">
          <h3>{this.props.title}</h3>
          <p role="alert" className="mt-3">
            This widget encountered an unexpected error.
          </p>
        </section>
      );
    }
    return this.props.children;
  }
}

function QuickLinksWidget({ school }: { school: ActiveSchoolContext }) {
  const router = useRouter();
  const {
    workspace,
    updatePrefs,
    setCommandPaletteOpen,
    cycleTheme,
    resetPrefs,
    recordRecent,
    saving,
  } = useWorkspace();
  const [editing, setEditing] = useState(false);

  const available = getAuthorizedEntries(school, "quick_link");
  const availableMap = new Map(available.map((e) => [e.id, e]));
  const savedIds = workspace?.workspace_preferences.pinned_actions;
  const activeIds = (savedIds ?? getDefaultPinnedActionIds(school)).filter(
    (id) => availableMap.has(id),
  );

  async function saveOrder(nextIds: string[]) {
    await updatePrefs({ pinned_actions: nextIds }).catch(() => {});
  }

  function runEntry(entry: RegistryEntry) {
    if (entry.href) {
      recordRecent({ id: entry.id, label: entry.label, route: entry.href });
      router.push(entry.href);
    } else if (entry.actionId === "open_command_palette") {
      setCommandPaletteOpen(true);
    } else if (entry.actionId === "toggle_theme") {
      cycleTheme().catch(() => {});
    } else if (entry.actionId === "reset_workspace") {
      resetPrefs().catch(() => {});
    }
  }

  return (
    <section className="panel md:col-span-2 grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3>Quick links</h3>
          <p className="text-xs text-muted">
            One-click access to your permitted actions
          </p>
        </div>
        <button
          type="button"
          className="action flex items-center gap-1.5 min-h-11 px-2"
          onClick={() => setEditing(true)}
        >
          <SlidersHorizontal size={15} aria-hidden />
          Customize
        </button>
      </div>

      {activeIds.length === 0 ? (
        <p className="text-sm text-muted">
          No quick links pinned. Open Customize to pin available actions.
        </p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {activeIds.map((id) => {
            const entry = availableMap.get(id);
            if (!entry) return null;
            return (
              <button
                key={entry.id}
                type="button"
                onClick={() => runEntry(entry)}
                className="flex items-start gap-3 p-3.5 rounded-xl border border-border bg-secondary hover:border-primary text-left min-h-14"
              >
                <span className="text-primary mt-0.5 shrink-0">
                  <RegistryIcon id={entry.icon} size={19} />
                </span>
                <span className="min-w-0">
                  <span className="block font-semibold text-sm truncate">
                    {entry.label}
                  </span>
                  <span className="block text-xs text-muted line-clamp-1">
                    {entry.description}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}

      <Drawer
        open={editing}
        title="Customize quick links"
        description="Pin, unpin, or reorder quick links for this school."
        onClose={() => setEditing(false)}
      >
        <div className="grid gap-4">
          <div className="grid gap-2">
            <h3 className="text-sm font-semibold">Pinned ({activeIds.length})</h3>
            {activeIds.map((id, index) => {
              const entry = availableMap.get(id);
              if (!entry) return null;
              return (
                <div
                  key={id}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border bg-secondary"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <RegistryIcon id={entry.icon} size={17} />
                    <span className="text-sm font-medium truncate">
                      {entry.label}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      aria-label={`Move ${entry.label} up`}
                      disabled={saving || index === 0}
                      className="grid place-items-center size-9 rounded-lg hover:bg-surface"
                      onClick={() => {
                        const copy = [...activeIds];
                        [copy[index - 1], copy[index]] = [
                          copy[index],
                          copy[index - 1],
                        ];
                        saveOrder(copy);
                      }}
                    >
                      <ArrowUp size={15} />
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${entry.label} down`}
                      disabled={saving || index === activeIds.length - 1}
                      className="grid place-items-center size-9 rounded-lg hover:bg-surface"
                      onClick={() => {
                        const copy = [...activeIds];
                        [copy[index + 1], copy[index]] = [
                          copy[index],
                          copy[index + 1],
                        ];
                        saveOrder(copy);
                      }}
                    >
                      <ArrowDown size={15} />
                    </button>
                    <button
                      type="button"
                      aria-label={`Unpin ${entry.label}`}
                      disabled={saving}
                      className="grid place-items-center size-9 rounded-lg text-muted hover:text-[var(--error)]"
                      onClick={() =>
                        saveOrder(activeIds.filter((item) => item !== id))
                      }
                    >
                      <PinOff size={15} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="grid gap-2">
            <h3 className="text-sm font-semibold">Available actions</h3>
            {available
              .filter((e) => !activeIds.includes(e.id))
              .map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <RegistryIcon id={entry.icon} size={17} />
                    <span className="text-sm truncate">{entry.label}</span>
                  </div>
                  <button
                    type="button"
                    disabled={saving}
                    aria-label={`Pin ${entry.label}`}
                    className="action flex items-center gap-1 min-h-9 px-2"
                    onClick={() => saveOrder([...activeIds, entry.id])}
                  >
                    <Pin size={14} /> Pin
                  </button>
                </div>
              ))}
          </div>

          <button
            type="button"
            disabled={saving}
            className="action flex items-center gap-2 pt-2"
            onClick={() =>
              saveOrder(getDefaultPinnedActionIds(school)).then(() =>
                setEditing(false),
              )
            }
          >
            <RotateCcw size={15} />
            Restore role defaults
          </button>
        </div>
      </Drawer>
    </section>
  );
}

function ActionCentreWidget({ school }: { school: ActiveSchoolContext }) {
  const [items, setItems] = useState<ActionItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    fetchActionItems(school.id)
      .then((res) => alive && setItems(res.items))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <div className="flex items-center justify-between gap-2">
        <h3>Action centre</h3>
        <Link href="/notifications" className="text-xs">
          View all
        </Link>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : items === null ? (
        <p className="text-sm text-muted">Checking unresolved tasks…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted">
          No unresolved operational items require your attention right now.
        </p>
      ) : (
        <div className="grid gap-2">
          {items.slice(0, 4).map((item) => (
            <Link
              key={item.id}
              href={item.route}
              className="p-3 rounded-xl border border-border bg-secondary hover:border-primary no-underline"
            >
              <div className="font-semibold text-sm text-foreground">
                {item.title}
              </div>
              <div className="text-xs text-muted">{item.description}</div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

function NotificationsSummaryWidget({
  school,
}: {
  school: ActiveSchoolContext;
}) {
  const { reload } = useWorkspace();
  const [items, setItems] = useState<NotificationItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    fetchNotifications(school.id)
      .then((res) => alive && setItems(res.items))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  async function readOne(id: string) {
    await markNotificationRead(id);
    setItems((prev) =>
      prev
        ? prev.map((n) =>
            n.id === id ? { ...n, read_at: new Date().toISOString() } : n,
          )
        : prev,
    );
    reload().catch(() => {});
  }

  return (
    <section className="panel grid gap-3 content-start">
      <div className="flex items-center justify-between gap-2">
        <h3>Recent notifications</h3>
        <Link href="/notifications" className="text-xs">
          Open inbox
        </Link>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : items === null ? (
        <p className="text-sm text-muted">Loading notifications…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted">You are all caught up.</p>
      ) : (
        <div className="grid gap-2">
          {items.slice(0, 4).map((n) => (
            <div
              key={n.id}
              className="flex items-start justify-between gap-2 p-2.5 rounded-xl border border-border bg-secondary"
            >
              <div className="min-w-0">
                <div className="text-sm font-semibold truncate">{n.title}</div>
                <div className="text-xs text-muted line-clamp-2">{n.body}</div>
              </div>
              {!n.read_at && (
                <button
                  type="button"
                  title="Mark as read"
                  aria-label={`Mark ${n.title} as read`}
                  className="grid place-items-center size-8 rounded-lg text-primary hover:bg-surface shrink-0"
                  onClick={() => readOne(n.id)}
                >
                  <CheckCheck size={15} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function UserManagementSummaryWidget({
  school,
}: {
  school: ActiveSchoolContext;
}) {
  const [counts, setCounts] = useState<{
    activeMembers: number;
    totalMembers: number;
    openInvites: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    Promise.all([
      api<Member[]>(`/schools/${school.id}/members`),
      api<Invite[]>(`/schools/${school.id}/invitations`),
    ])
      .then(([members, invites]) => {
        if (!alive) return;
        setCounts({
          activeMembers: members.filter((m) => m.active).length,
          totalMembers: members.length,
          openInvites: invites.length,
        });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <div className="flex items-center justify-between gap-2">
        <h3>School directory</h3>
        <Link href="/users" className="text-xs">
          Manage users
        </Link>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !counts ? (
        <p className="text-sm text-muted">Loading directory summary…</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <div className="p-3 rounded-xl bg-secondary border border-border">
            <div className="text-2xl font-bold">{counts.activeMembers}</div>
            <div className="text-xs text-muted">
              Active members ({counts.totalMembers} total)
            </div>
          </div>
          <div className="p-3 rounded-xl bg-secondary border border-border">
            <div className="text-2xl font-bold">{counts.openInvites}</div>
            <div className="text-xs text-muted">Open invitations</div>
          </div>
        </div>
      )}
    </section>
  );
}

function LinkedLearnersWidget({ school }: { school: ActiveSchoolContext }) {
  const [learners, setLearners] = useState<LearnerSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<LearnerSummary[]>(`/schools/${school.id}/learners`)
      .then((rows) => alive && setLearners(rows))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <div className="flex items-center justify-between gap-2">
        <h3>Permitted learners</h3>
        <Link href="/learners" className="text-xs">
          View all
        </Link>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : learners === null ? (
        <p className="text-sm text-muted">Loading learners…</p>
      ) : learners.length === 0 ? (
        <p className="text-sm text-muted">
          No active learner profiles linked to your account in this school.
        </p>
      ) : (
        <div className="grid gap-2">
          {learners.slice(0, 4).map((l) => (
            <Link
              key={l.id}
              href={`/learners?selected=${l.id}`}
              className="flex items-center justify-between p-2.5 rounded-xl border border-border bg-secondary hover:border-primary no-underline text-foreground"
            >
              <span className="font-semibold text-sm truncate">{l.name}</span>
              <span className="text-xs text-muted">Profile</span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

function SchoolContextWidget({ school }: { school: ActiveSchoolContext }) {
  return (
    <section className="panel grid gap-3 content-start">
      <h3>School access</h3>
      <div className="flex flex-wrap gap-2">
        {school.roles.map((r) => (
          <span className="badge" key={r}>
            {r}
          </span>
        ))}
      </div>
      <p className="text-sm text-muted">Timezone: {school.timezone}</p>
      <p className="text-xs text-muted">
        Active extensions:{" "}
        {school.enabled_extensions.length > 0
          ? school.enabled_extensions.join(", ")
          : "Core workspace only"}
      </p>
    </section>
  );
}

function AccountSecurityWidget() {
  const { workspace } = useWorkspace();
  if (!workspace) return null;
  return (
    <section className="panel grid gap-3 content-start">
      <div className="flex items-center justify-between gap-2">
        <h3>Account & preferences</h3>
        <Link href="/settings" className="text-xs">
          Settings
        </Link>
      </div>
      <p className="text-sm">
        Signed in as <strong>{workspace.user.name}</strong> ({workspace.user.email})
      </p>
      <p className="text-xs text-muted">
        Theme: {workspace.global_preferences.theme ?? "system"} · Density:{" "}
        {workspace.global_preferences.density}
      </p>
    </section>
  );
}

export function DashboardWidgetCard({
  widgetId,
  title,
  school,
}: {
  widgetId: string;
  title: string;
  school: ActiveSchoolContext;
}) {
  return (
    <WidgetErrorBoundary title={title}>
      {widgetId === "quick_links" && <QuickLinksWidget school={school} />}
      {widgetId === "action_centre" && <ActionCentreWidget school={school} />}
      {widgetId === "notifications_summary" && (
        <NotificationsSummaryWidget school={school} />
      )}
      {widgetId === "user_management_summary" && (
        <UserManagementSummaryWidget school={school} />
      )}
      {widgetId === "linked_learners" && (
        <LinkedLearnersWidget school={school} />
      )}
      {widgetId === "school_context" && <SchoolContextWidget school={school} />}
      {widgetId === "account_security" && <AccountSecurityWidget />}
    </WidgetErrorBoundary>
  );
}
