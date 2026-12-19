"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  CheckCheck,
  CheckCircle2,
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
import { Dialog } from "../ui/Dialog";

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

function SectionHeader({
  title,
  action,
}: {
  title: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-3 mb-3">
      <div className="flex items-center gap-3 min-w-0">
        <h2 className="text-base font-semibold tracking-tight text-foreground truncate">
          {title}
        </h2>
        <div
          className="hidden sm:block h-px w-10 bg-[var(--border-accent)]"
          aria-hidden
        />
      </div>
      {action}
    </div>
  );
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
    <section aria-label="Quick actions" className="grid gap-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-[var(--faint-foreground)]">
          Quick actions
        </span>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted hover:text-primary min-h-9 px-2 rounded-lg"
          onClick={() => setEditing(true)}
        >
          <SlidersHorizontal size={13} aria-hidden />
          Customize
        </button>
      </div>

      {activeIds.length === 0 ? (
        <p className="text-sm text-muted">
          No quick actions pinned. Use Customize to pin frequent destinations.
        </p>
      ) : (
        <div className="flex flex-wrap gap-2.5">
          {activeIds.map((id) => {
            const entry = availableMap.get(id);
            if (!entry) return null;
            return (
              <button
                key={entry.id}
                type="button"
                onClick={() => runEntry(entry)}
                className="glow-hover inline-flex items-center gap-2 rounded-full border border-border bg-[var(--card)] px-4 min-h-11 text-sm font-semibold text-foreground"
              >
                <span className="text-primary shrink-0">
                  <RegistryIcon id={entry.icon} size={16} />
                </span>
                <span>{entry.label}</span>
              </button>
            );
          })}
        </div>
      )}

      <Dialog
        open={editing}
        title="Customize quick actions"
        description="Pin, unpin, or reorder shortcuts for this school."
        size="lg"
        onClose={() => setEditing(false)}
      >
        <div className="grid gap-4 max-h-[70vh] overflow-y-auto pr-1">
          <div className="grid gap-2">
            <h4 className="text-sm font-semibold">Pinned ({activeIds.length})</h4>
            {activeIds.map((id, index) => {
              const entry = availableMap.get(id);
              if (!entry) return null;
              return (
                <div
                  key={id}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border bg-[var(--card-elevated)] min-w-0"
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
                      className="grid place-items-center size-9 rounded-lg hover:bg-[var(--card)]"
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
                      className="grid place-items-center size-9 rounded-lg hover:bg-[var(--card)]"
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
            <h4 className="text-sm font-semibold">Available actions</h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {available
                .filter((e) => !activeIds.includes(e.id))
                .map((entry) => (
                  <div
                    key={entry.id}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border min-w-0"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <RegistryIcon id={entry.icon} size={17} />
                      <span className="text-sm truncate">{entry.label}</span>
                    </div>
                    <button
                      type="button"
                      disabled={saving}
                      aria-label={`Pin ${entry.label}`}
                      className="action flex items-center gap-1 min-h-9 px-2 shrink-0"
                      onClick={() => saveOrder([...activeIds, entry.id])}
                    >
                      <Pin size={14} /> Pin
                    </button>
                  </div>
                ))}
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 pt-2 border-t border-border">
            <button
              type="button"
              disabled={saving}
              className="action flex items-center gap-2"
              onClick={() =>
                saveOrder(getDefaultPinnedActionIds(school)).then(() =>
                  setEditing(false),
                )
              }
            >
              <RotateCcw size={15} />
              Restore role defaults
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setEditing(false)}
            >
              Done
            </button>
          </div>
        </div>
      </Dialog>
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

  if (error) {
    return (
      <section>
        <SectionHeader title="Action centre" />
        <p role="alert">{error}</p>
      </section>
    );
  }

  if (items === null) {
    return (
      <section>
        <SectionHeader title="Action centre" />
        <p className="text-sm text-muted">Checking unresolved tasks…</p>
      </section>
    );
  }

  if (items.length === 0) {
    return (
      <section
        aria-label="Action centre"
        className="flex items-center justify-between gap-3 rounded-xl border border-border bg-[var(--card)] px-4 py-3"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <CheckCircle2
            size={18}
            className="text-[var(--accent-2)] shrink-0"
            aria-hidden
          />
          <p className="text-sm text-foreground">
            <strong className="font-semibold">You&apos;re all caught up.</strong>{" "}
            <span className="text-muted">
              No unresolved operational items require attention.
            </span>
          </p>
        </div>
        <Link href="/notifications" className="text-xs shrink-0">
          History
        </Link>
      </section>
    );
  }

  return (
    <section>
      <SectionHeader
        title="Needs attention"
        action={
          <Link href="/notifications" className="text-xs">
            View all
          </Link>
        }
      />
      <div className="divide-y divide-border rounded-2xl border border-border bg-[var(--card)] overflow-hidden">
        {items.slice(0, 5).map((item) => (
          <Link
            key={item.id}
            href={item.route}
            className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-[var(--card-elevated)] no-underline"
          >
            <div className="min-w-0">
              <div className="font-semibold text-sm text-foreground truncate">
                {item.title}
              </div>
              <div className="text-xs text-muted truncate">
                {item.description}
              </div>
            </div>
            <ArrowUpRight size={16} className="text-muted shrink-0" aria-hidden />
          </Link>
        ))}
      </div>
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
      .then((res) =>
        alive &&
        setItems(res.items.filter((n) => !n.kind.startsWith("extension."))),
      )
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
    <section>
      <SectionHeader
        title="Recent updates"
        action={
          <Link href="/notifications" className="text-xs">
            Open inbox
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : items === null ? (
        <p className="text-sm text-muted">Loading notifications…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted py-2">
          No recent notifications for {school.name}.
        </p>
      ) : (
        <div className="divide-y divide-border rounded-2xl border border-border bg-[var(--card)]">
          {items.slice(0, 5).map((n) => (
            <div
              key={n.id}
              className="flex items-start justify-between gap-3 px-4 py-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  {!n.read_at && (
                    <span
                      className="size-2 rounded-full bg-[var(--accent-2)] shrink-0"
                      aria-label="Unread"
                    />
                  )}
                  <span className="text-sm font-semibold truncate">
                    {n.title}
                  </span>
                </div>
                <p className="text-xs text-muted line-clamp-1 mt-0.5">
                  {n.body}
                </p>
              </div>
              {!n.read_at && (
                <button
                  type="button"
                  title="Mark as read"
                  aria-label={`Mark ${n.title} as read`}
                  className="grid place-items-center size-8 rounded-lg text-primary hover:bg-[var(--card-elevated)] shrink-0"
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
    <section>
      <SectionHeader
        title="School directory"
        action={
          <Link href="/users" className="text-xs">
            Manage users
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : !counts ? (
        <p className="text-sm text-muted">Loading directory summary…</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Link
            href="/users"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold">
              {counts.activeMembers}
            </div>
            <div className="text-xs text-muted mt-0.5">
              Active members ({counts.totalMembers} total)
            </div>
          </Link>
          <Link
            href="/users"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold">
              {counts.openInvites}
            </div>
            <div className="text-xs text-muted mt-0.5">Open invitations</div>
          </Link>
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
    <section>
      <SectionHeader
        title="Permitted learners"
        action={
          <Link href="/learners" className="text-xs">
            View all
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : learners === null ? (
        <p className="text-sm text-muted">Loading learners…</p>
      ) : learners.length === 0 ? (
        <p className="text-sm text-muted py-2">
          No active learner profiles linked to your account in this school.
        </p>
      ) : (
        <div className="divide-y divide-border rounded-2xl border border-border bg-[var(--card)] overflow-hidden">
          {learners.slice(0, 6).map((l) => (
            <Link
              key={l.id}
              href={`/learners?selected=${l.id}`}
              className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-[var(--card-elevated)] no-underline text-foreground"
            >
              <span className="font-semibold text-sm truncate">{l.name}</span>
              <ArrowUpRight size={15} className="text-muted shrink-0" aria-hidden />
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}

const EXTENSION_DISPLAY_NAMES: Record<string, string> = {
  garage: "Garage & Workshop",
  simulator: "Simulator Management",
  payroll: "Staff Payroll",
  accounting_advanced: "Advanced Accounting",
  multi_branch: "Multi-Branch Operations",
};

function SchoolContextWidget({ school }: { school: ActiveSchoolContext }) {
  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader title="School access" />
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
          ? school.enabled_extensions
              .map((ext) => EXTENSION_DISPLAY_NAMES[ext] || ext)
              .join(", ")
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
      <SectionHeader
        title="Account & preferences"
        action={
          <Link href="/settings" className="text-xs">
            Settings
          </Link>
        }
      />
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

function CrmOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    total: number;
    overdue: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    Promise.all([
      api<{ total: number }>(`/schools/${school.id}/enquiries?page_size=1`),
      api<{ items: unknown[] }>(
        `/schools/${school.id}/follow-ups?overdue_only=true&completed=false`,
      ),
    ])
      .then(([enq, fu]) => {
        if (!alive) return;
        setData({ total: enq.total, overdue: fu.items.length });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section>
      <SectionHeader
        title="Enquiries & follow-ups"
        action={
          <Link href="/enquiries" className="text-xs">
            Open CRM
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : !data ? (
        <p className="text-sm text-muted">Loading enquiries…</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Link
            href="/enquiries"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold">{data.total}</div>
            <div className="text-xs text-muted mt-0.5">Total enquiries</div>
          </Link>
          <Link
            href="/enquiries?overdue=1"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div
              className={
                "font-heading text-2xl font-bold " +
                (data.overdue > 0 ? "text-[var(--warning)]" : "")
              }
            >
              {data.overdue}
            </div>
            <div className="text-xs text-muted mt-0.5">Overdue follow-ups</div>
          </Link>
        </div>
      )}
    </section>
  );
}

function EnrollmentOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [counts, setCounts] = useState<{
    active: number;
    pending: number;
    total: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{ items: Array<{ status: string }> }>(
      `/schools/${school.id}/enrollments`,
    )
      .then((res) => {
        if (!alive) return;
        setCounts({
          active: res.items.filter((i) => i.status === "ACTIVE").length,
          pending: res.items.filter((i) =>
            [
              "DRAFT",
              "PENDING_DOCUMENTS",
              "PENDING_AGREEMENT",
              "PENDING_APPROVAL",
            ].includes(i.status),
          ).length,
          total: res.items.length,
        });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section>
      <SectionHeader
        title="Enrollments"
        action={
          <Link href="/enrollments" className="text-xs">
            View all
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : !counts ? (
        <p className="text-sm text-muted">Loading enrollments…</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Link
            href="/enrollments"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold text-[var(--accent-2)]">
              {counts.active}
            </div>
            <div className="text-xs text-muted mt-0.5">Active enrollments</div>
          </Link>
          <Link
            href="/enrollments"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold">
              {counts.pending}
            </div>
            <div className="text-xs text-muted mt-0.5">In progress / pending</div>
          </Link>
        </div>
      )}
    </section>
  );
}

function ReferralOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [stats, setStats] = useState<{
    active_links: number;
    total_attributed_enquiries: number;
    converted_enquiries: number;
    conversion_rate: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      active_links: number;
      total_attributed_enquiries: number;
      converted_enquiries: number;
      conversion_rate: number;
    }>(`/schools/${school.id}/referrals/stats`)
      .then((res) => alive && setStats(res))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section>
      <SectionHeader
        title="Referral performance"
        action={
          <Link href="/referrals" className="text-xs">
            Manage links
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : !stats ? (
        <p className="text-sm text-muted">Loading referral stats…</p>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-[var(--card)] p-4">
          <div>
            <div className="font-heading text-xl font-bold">
              {stats.converted_enquiries} / {stats.total_attributed_enquiries}
            </div>
            <div className="text-xs text-muted">
              Converted enquiries ({Math.round(stats.conversion_rate * 100)}%)
            </div>
          </div>
          <span className="badge">{stats.active_links} active links</span>
        </div>
      )}
    </section>
  );
}

function DocumentsOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [counts, setCounts] = useState<{
    pending: number;
    failed: number;
    total: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      items: Array<{ review_status: string; job_status: string | null }>;
    }>(`/schools/${school.id}/documents/queue`)
      .then((res) => {
        if (!alive) return;
        setCounts({
          pending: res.items.filter((i) => i.review_status === "PENDING")
            .length,
          failed: res.items.filter((i) => i.job_status === "FAILED").length,
          total: res.items.length,
        });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section>
      <SectionHeader
        title="Document review"
        action={
          <Link href="/documents" className="text-xs">
            Open queue
          </Link>
        }
      />
      {error ? (
        <p role="alert">{error}</p>
      ) : !counts ? (
        <p className="text-sm text-muted">Loading document queue…</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Link
            href="/documents"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div className="font-heading text-2xl font-bold">
              {counts.pending}
            </div>
            <div className="text-xs text-muted mt-0.5">
              Pending review ({counts.total} total)
            </div>
          </Link>
          <Link
            href="/documents"
            className="glow-hover rounded-2xl border border-border bg-[var(--card)] p-4 no-underline text-foreground"
          >
            <div
              className={
                "font-heading text-2xl font-bold " +
                (counts.failed > 0 ? "text-[var(--warning)]" : "")
              }
            >
              {counts.failed}
            </div>
            <div className="text-xs text-muted mt-0.5">Failed extractions</div>
          </Link>
        </div>
      )}
    </section>
  );
}

function ScheduleOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    confirmed_lessons: number;
    completed_lessons: number;
    disrupted_lessons: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      confirmed_lessons: number;
      completed_lessons: number;
      disrupted_lessons: number;
    }>(`/schools/${school.id}/scheduling/analytics`)
      .then((res) => {
        if (!alive) return;
        setData(res);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Lesson schedule"
        action={
          <Link href="/schedule" className="text-xs">
            Open schedule
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading schedule…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Confirmed</p>
            <p className="text-xl font-semibold">{data.confirmed_lessons}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Completed</p>
            <p className="text-xl font-semibold">{data.completed_lessons}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Disrupted</p>
            <p className="text-xl font-semibold">{data.disrupted_lessons}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function FinanceOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    total_invoiced_paise: number;
    total_collected_paise: number;
    outstanding_receivables_paise: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      total_invoiced_paise: number;
      total_collected_paise: number;
      outstanding_receivables_paise: number;
    }>(`/schools/${school.id}/finance/reports?period=month`)
      .then((res) => {
        if (!alive) return;
        setData(res);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  const fmt = (p: number) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 0,
    }).format(p / 100);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Finance & collections"
        action={
          <Link href="/finance" className="text-xs">
            Open finance
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading finance…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Invoiced (mo)</p>
            <p className="text-lg font-semibold">{fmt(data.total_invoiced_paise)}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Collected</p>
            <p className="text-lg font-semibold">{fmt(data.total_collected_paise)}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Receivables</p>
            <p className="text-lg font-semibold">{fmt(data.outstanding_receivables_paise)}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function LicenceOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    total_journeys: number;
    expiring_ll_count: number;
    first_attempt_pass_rate_pct: number | null;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      total_journeys: number;
      expiring_ll_count: number;
      first_attempt_pass_rate_pct: number | null;
    }>(`/schools/${school.id}/licences/analytics`)
      .then((res) => {
        if (!alive) return;
        setData(res);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Licences & driving tests"
        action={
          <Link href="/licences" className="text-xs">
            Manage licences
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading licences…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Active journeys</p>
            <p className="text-xl font-semibold">{data.total_journeys}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Expiring LL</p>
            <p className="text-xl font-semibold">{data.expiring_ll_count}</p>
          </div>
          <div>
            <p className="text-muted text-xs">1st-attempt pass</p>
            <p className="text-xl font-semibold">
              {data.first_attempt_pass_rate_pct !== null
                ? `${data.first_attempt_pass_rate_pct}%`
                : "—"}
            </p>
          </div>
        </div>
      )}
    </section>
  );
}

function FleetOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    total: number;
    available: number;
    restricted: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      total: number;
      group_counts: Record<string, number>;
    }>(`/schools/${school.id}/vehicles/paged?group_by=operational_status&page_size=1`)
      .then((res) => {
        if (!alive) return;
        const gc = res.group_counts || {};
        setData({
          total: res.total,
          available: gc.available || 0,
          restricted: res.total - (gc.available || 0),
        });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Fleet & compliance"
        action={
          <Link href="/fleet" className="text-xs">
            Open fleet
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading fleet…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Total</p>
            <p className="text-xl font-semibold">{data.total}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Available</p>
            <p className="text-xl font-semibold">{data.available}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Offline / Flagged</p>
            <p className="text-xl font-semibold">{data.restricted}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function AvailabilityOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    instructors: number;
    eligible: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      eligible_instructors: Array<{ eligible_now: boolean }>;
    }>(`/schools/${school.id}/scheduling/resources`)
      .then((res) => {
        if (!alive) return;
        setData({
          instructors: res.eligible_instructors.length,
          eligible: res.eligible_instructors.filter((i) => i.eligible_now).length,
        });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Instructor availability"
        action={
          <Link href="/availability" className="text-xs">
            Manage shifts
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading roster…</p>}
      {data && (
        <div className="grid grid-cols-2 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Active instructors</p>
            <p className="text-xl font-semibold">{data.instructors}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Eligible today</p>
            <p className="text-xl font-semibold">{data.eligible}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function GarageOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    open_work_orders: number;
    in_progress: number;
    awaiting_inspection: number;
    low_stock_parts: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      open_work_orders: number;
      in_progress: number;
      awaiting_inspection: number;
      low_stock_parts: number;
    }>(`/schools/${school.id}/garage/overview`)
      .then((res) => {
        if (!alive) return;
        setData(res);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Garage & work orders"
        action={
          <Link href="/garage" className="text-xs">
            Open garage
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading garage…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Active jobs</p>
            <p className="text-xl font-semibold">
              {data.open_work_orders + data.in_progress}
            </p>
          </div>
          <div>
            <p className="text-muted text-xs">Needs inspection</p>
            <p className="text-xl font-semibold">{data.awaiting_inspection}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Low stock</p>
            <p className="text-xl font-semibold">{data.low_stock_parts}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function LearningProgressWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    total: number;
    readyCount: number;
    pendingAssessments: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      total: number;
      items: Array<{
        readiness_status: string;
        pending_assessments: number;
      }>;
    }>("/learning/learners/paged?page=1&page_size=25")
      .then((res) => {
        if (!alive) return;
        const readyCount = res.items.filter(
          (i) => i.readiness_status === "READY",
        ).length;
        const pendingAssessments = res.items.reduce(
          (acc, i) => acc + (i.pending_assessments || 0),
          0,
        );
        setData({ total: res.total, readyCount, pendingAssessments });
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Learning & readiness"
        action={
          <Link href="/learning" className="text-xs">
            Open learning
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading progress…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Learners</p>
            <p className="text-xl font-semibold">{data.total}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Test ready</p>
            <p className="text-xl font-semibold">{data.readyCount}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Pending reviews</p>
            <p className="text-xl font-semibold">{data.pendingAssessments}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function SimulatorOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    active_bays: number;
    total_bays: number;
    scheduled_sessions: number;
    completed_sessions: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      active_bays: number;
      total_bays: number;
      scheduled_sessions: number;
      completed_sessions: number;
    }>("/simulators/analytics")
      .then((res) => alive && setData(res))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Simulator bays & sessions"
        action={
          <Link href="/simulators" className="text-xs">
            Open simulators
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading simulators…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Active bays</p>
            <p className="text-xl font-semibold">
              {data.active_bays}/{data.total_bays}
            </p>
          </div>
          <div>
            <p className="text-muted text-xs">Scheduled</p>
            <p className="text-xl font-semibold">{data.scheduled_sessions}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Completed</p>
            <p className="text-xl font-semibold">{data.completed_sessions}</p>
          </div>
        </div>
      )}
    </section>
  );
}

function PayrollOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    active_staff_count: number;
    pending_approvals_count: number;
    outstanding_salary_paise: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      active_staff_count: number;
      pending_approvals_count: number;
      outstanding_salary_paise: number;
    }>("/payroll/overview")
      .then((res) => alive && setData(res))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Staff payroll"
        action={
          <Link href="/payroll" className="text-xs">
            Open payroll
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading payroll…</p>}
      {data && (
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Active staff</p>
            <p className="text-xl font-semibold">{data.active_staff_count}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Pending runs</p>
            <p className="text-xl font-semibold">{data.pending_approvals_count}</p>
          </div>
          <div>
            <p className="text-muted text-xs">Approved unpaid</p>
            <p className="text-xl font-semibold">
              ₹{Math.round(data.outstanding_salary_paise / 100).toLocaleString("en-IN")}
            </p>
          </div>
        </div>
      )}
    </section>
  );
}

function AccountingOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    revenue_paise: number;
    expenses_paise: number;
    net_profit_paise: number;
    accounts_receivable_paise: number;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      revenue_paise: number;
      expenses_paise: number;
      net_profit_paise: number;
      accounts_receivable_paise: number;
    }>("/accounting/overview")
      .then((res) => alive && setData(res))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Accounting & ledgers"
        action={
          <Link href="/accounting" className="text-xs">
            Open accounting
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading ledgers…</p>}
      {data && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
          <div>
            <p className="text-muted text-xs">Revenue</p>
            <p className="text-lg font-semibold">
              ₹{Math.round(data.revenue_paise / 100).toLocaleString("en-IN")}
            </p>
          </div>
          <div>
            <p className="text-muted text-xs">Expenses</p>
            <p className="text-lg font-semibold">
              ₹{Math.round(data.expenses_paise / 100).toLocaleString("en-IN")}
            </p>
          </div>
          <div>
            <p className="text-muted text-xs">Net profit</p>
            <p className="text-lg font-semibold">
              ₹{Math.round(data.net_profit_paise / 100).toLocaleString("en-IN")}
            </p>
          </div>
          <div>
            <p className="text-muted text-xs">Receivables</p>
            <p className="text-lg font-semibold">
              ₹{Math.round(data.accounts_receivable_paise / 100).toLocaleString("en-IN")}
            </p>
          </div>
        </div>
      )}
    </section>
  );
}

function BranchOverviewWidget({ school }: { school: ActiveSchoolContext }) {
  const [data, setData] = useState<{
    branches: Array<{
      branch_id: string;
      name: string;
      active_enrollments: number;
    }>;
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    api<{
      branches: Array<{
        branch_id: string;
        name: string;
        active_enrollments: number;
      }>;
    }>("/branches/analytics")
      .then((res) => alive && setData(res))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school.id]);

  return (
    <section className="panel grid gap-3 content-start">
      <SectionHeader
        title="Branch operations"
        action={
          <Link href="/branches" className="text-xs">
            Open branches
          </Link>
        }
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      {!error && !data && <p className="text-xs text-muted">Loading branches…</p>}
      {data && (
        <div className="grid gap-2 text-sm">
          <p className="text-xs text-muted">
            {data.branches.length} active branch{data.branches.length === 1 ? "" : "es"}
          </p>
          <div className="divide-y divide-border rounded-xl border border-border bg-[var(--card)]">
            {data.branches.slice(0, 4).map((b) => (
              <div
                key={b.branch_id}
                className="flex items-center justify-between gap-2 px-3 py-2"
              >
                <span className="font-medium truncate">{b.name}</span>
                <span className="text-xs text-muted shrink-0">
                  {b.active_enrollments} active
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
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
      {widgetId === "crm_overview" && <CrmOverviewWidget school={school} />}
      {widgetId === "enrollment_overview" && (
        <EnrollmentOverviewWidget school={school} />
      )}
      {widgetId === "documents_overview" && (
        <DocumentsOverviewWidget school={school} />
      )}
      {widgetId === "schedule_overview" && (
        <ScheduleOverviewWidget school={school} />
      )}
      {widgetId === "finance_overview" && (
        <FinanceOverviewWidget school={school} />
      )}
      {widgetId === "learning_progress" && (
        <LearningProgressWidget school={school} />
      )}
      {widgetId === "licence_overview" && (
        <LicenceOverviewWidget school={school} />
      )}
      {widgetId === "fleet_overview" && (
        <FleetOverviewWidget school={school} />
      )}
      {widgetId === "availability_overview" && (
        <AvailabilityOverviewWidget school={school} />
      )}
      {widgetId === "garage_overview" && (
        <GarageOverviewWidget school={school} />
      )}
      {widgetId === "simulator_overview" && (
        <SimulatorOverviewWidget school={school} />
      )}
      {widgetId === "payroll_overview" && (
        <PayrollOverviewWidget school={school} />
      )}
      {widgetId === "accounting_overview" && (
        <AccountingOverviewWidget school={school} />
      )}
      {widgetId === "branch_overview" && (
        <BranchOverviewWidget school={school} />
      )}
      {widgetId === "referral_overview" && (
        <ReferralOverviewWidget school={school} />
      )}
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
