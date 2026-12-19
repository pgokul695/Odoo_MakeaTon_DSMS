"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ChevronDown,
  ChevronRight,
  Columns3,
  LoaderCircle,
  MailPlus,
  Search,
  UserPlus,
  X,
} from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { ActionMenu } from "../../../components/ui/ActionMenu";
import {
  BulkActionBar,
  IndeterminateCheckbox,
  PaginationBar,
  SortableHeader,
} from "../../../components/ui/DataTableControls";
import { Dialog } from "../../../components/ui/Dialog";
import { Drawer } from "../../../components/ui/Drawer";
import { UsersViewPrefs, api, session } from "../../../lib/api";

type MemberRow = {
  id: string;
  name: string;
  email: string;
  phone: string | null;
  active: boolean;
  verified: boolean;
  roles: string[];
  created: string;
  last_login: string | null;
  has_learner_profile: boolean;
  has_instructor_profile: boolean;
};

type MemberDetail = MemberRow & {
  recent_activity: Array<{ id: string; event: string; created: string }>;
};

type InvitationRow = {
  id: string;
  email: string;
  role: string;
  invited_by: string;
  created: string;
  expires: string;
  consumed: string | null;
  status: "pending" | "accepted" | "expired" | "revoked";
};

type BulkResult = {
  updated: string[];
  failed: Array<{ id: string; reason: string }>;
};

const DEFAULT_VIEW_PREFS: UsersViewPrefs = {
  default_tab: "members",
  sort_by: "name",
  sort_dir: "asc",
  group_by: "none",
  page_size: 20,
  visible_columns: ["email", "roles", "status", "joined", "last_active"],
};

function memberStatusKey(m: MemberRow): "active" | "pending" | "inactive" {
  if (!m.active) return "inactive";
  return m.verified ? "active" : "pending";
}

function memberStatusLabel(m: MemberRow) {
  if (!m.active) return "Inactive";
  return m.verified ? "Active" : "Pending";
}

export default function UsersPage() {
  const { workspace, updatePrefs } = useWorkspace();
  const school = workspace?.active_school;
  const savedViewPrefs = workspace?.workspace_preferences.users_view_prefs;

  const [tab, setTab] = useState<"members" | "invitations">(
    savedViewPrefs?.default_tab ?? "members",
  );
  const [grants, setGrants] = useState<string[]>([]);

  // Members state
  const [members, setMembers] = useState<MemberRow[] | null>(null);
  const [membersTotal, setMembersTotal] = useState(0);
  const [availableRoles, setAvailableRoles] = useState<string[]>([]);
  const [groupCounts, setGroupCounts] = useState<Record<string, number>>({});
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(
    new Set(),
  );

  // Filters & view state
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [roleFilters, setRoleFilters] = useState<string[]>([]);
  const [statusFilter, setStatusFilter] = useState<
    "all" | "active" | "inactive" | "pending"
  >("all");
  const [verifiedFilter, setVerifiedFilter] = useState<
    "all" | "verified" | "unverified"
  >("all");
  const [sortBy, setSortBy] = useState<UsersViewPrefs["sort_by"]>(
    savedViewPrefs?.sort_by ?? "name",
  );
  const [sortDir, setSortDir] = useState<UsersViewPrefs["sort_dir"]>(
    savedViewPrefs?.sort_dir ?? "asc",
  );
  const [groupBy, setGroupBy] = useState<UsersViewPrefs["group_by"]>(
    savedViewPrefs?.group_by ?? "none",
  );
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(savedViewPrefs?.page_size ?? 20);
  const [visibleCols, setVisibleCols] = useState<
    UsersViewPrefs["visible_columns"]
  >(savedViewPrefs?.visible_columns ?? DEFAULT_VIEW_PREFS.visible_columns);
  const [showColPicker, setShowColPicker] = useState(false);

  // Selection & bulk state
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [bulkRoleOp, setBulkRoleOp] = useState<"add" | "remove" | null>(null);
  const [bulkRoleTarget, setBulkRoleTarget] = useState("");
  const [confirmBulkStatus, setConfirmBulkStatus] = useState<boolean | null>(
    null,
  );
  const [bulkOutcome, setBulkOutcome] = useState<BulkResult | null>(null);

  // Invitations state
  const [invitations, setInvitations] = useState<InvitationRow[] | null>(null);
  const [invTotal, setInvTotal] = useState(0);
  const [invCounts, setInvCounts] = useState({
    pending: 0,
    accepted: 0,
    expired: 0,
    revoked: 0,
  });
  const [invSearch, setInvSearch] = useState("");
  const [debouncedInvQ, setDebouncedInvQ] = useState("");
  const [invStatus, setInvStatus] = useState<
    "all" | "pending" | "accepted" | "expired" | "revoked"
  >("all");
  const [invSortBy, setInvSortBy] = useState<
    "email" | "role" | "created" | "expires"
  >("created");
  const [invSortDir, setInvSortDir] = useState<"asc" | "desc">("desc");
  const [invPage, setInvPage] = useState(1);
  const [selectedInvIds, setSelectedInvIds] = useState<Set<string>>(new Set());
  const [confirmInvBulk, setConfirmInvBulk] = useState<
    "resend" | "revoke" | null
  >(null);

  // Drawers & dialogs
  const [inviteOpen, setInviteOpen] = useState(false);
  const [detail, setDetail] = useState<MemberDetail | null>(null);
  const [roleManageMember, setRoleManageMember] = useState<MemberRow | null>(
    null,
  );
  const [confirmSingleDeactivate, setConfirmSingleDeactivate] =
    useState<MemberRow | null>(null);

  // Loading & feedback
  const [loadingList, setLoadingList] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [version, reload] = useState(0);

  const allowed = school?.permissions.includes("members.manage");

  // Debounce search inputs
  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedQ(searchInput.trim());
      setPage(1);
    }, 220);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedInvQ(invSearch.trim());
      setInvPage(1);
    }, 220);
    return () => clearTimeout(t);
  }, [invSearch]);

  const persistViewPrefs = useCallback(
    (patch: Partial<UsersViewPrefs>) => {
      const next: UsersViewPrefs = {
        default_tab: patch.default_tab ?? tab,
        sort_by: patch.sort_by ?? sortBy,
        sort_dir: patch.sort_dir ?? sortDir,
        group_by: patch.group_by ?? groupBy,
        page_size: patch.page_size ?? pageSize,
        visible_columns: patch.visible_columns ?? visibleCols,
      };
      updatePrefs({ users_view_prefs: next }).catch(() => {});
    },
    [tab, sortBy, sortDir, groupBy, pageSize, visibleCols, updatePrefs],
  );

  // Load grants
  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    session()
      .then((acct) => {
        if (!alive) return;
        const matched = acct.schools.find((s) => s.id === school.id);
        setGrants(matched?.grants || []);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [school, allowed]);

  // Load Members
  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      status: statusFilter,
      verified: verifiedFilter,
      sort_by: sortBy,
      sort_dir: sortDir,
      group_by: groupBy,
    });
    if (debouncedQ) params.set("q", debouncedQ);
    for (const r of roleFilters) params.append("role", r);

    api<{
      total: number;
      items: MemberRow[];
      group_counts: Record<string, number>;
      available_roles: string[];
    }>(`/schools/${school.id}/members/paged?${params.toString()}`)
      .then((res) => {
        if (!alive) return;
        setMembers(res.items);
        setMembersTotal(res.total);
        setGroupCounts(res.group_counts || {});
        setAvailableRoles(res.available_roles || []);
        setLoadingList(false);
      })
      .catch((e) => {
        if (!alive) return;
        setError((e as Error).message);
        setLoadingList(false);
      });
    return () => {
      alive = false;
    };
  }, [
    school,
    allowed,
    page,
    pageSize,
    statusFilter,
    verifiedFilter,
    sortBy,
    sortDir,
    groupBy,
    debouncedQ,
    roleFilters,
    version,
  ]);

  // Load Invitations
  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    const params = new URLSearchParams({
      page: String(invPage),
      page_size: String(pageSize),
      status: invStatus,
      sort_by: invSortBy,
      sort_dir: invSortDir,
    });
    if (debouncedInvQ) params.set("q", debouncedInvQ);

    api<{
      total: number;
      counts: {
        pending: number;
        accepted: number;
        expired: number;
        revoked: number;
      };
      items: InvitationRow[];
    }>(`/schools/${school.id}/invitations/paged?${params.toString()}`)
      .then((res) => {
        if (!alive) return;
        setInvitations(res.items);
        setInvTotal(res.total);
        setInvCounts(res.counts);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [
    school,
    allowed,
    invPage,
    pageSize,
    invStatus,
    invSortBy,
    invSortDir,
    debouncedInvQ,
    version,
  ]);

  const groupedMembers = useMemo(() => {
    if (!members) return [];
    if (groupBy === "none") return [{ key: "all", label: "", rows: members }];
    const map = new Map<string, MemberRow[]>();
    for (const m of members) {
      const key =
        groupBy === "role" ? m.roles[0] || "unassigned" : memberStatusKey(m);
      const arr = map.get(key) || [];
      arr.push(m);
      map.set(key, arr);
    }
    return Array.from(map.entries()).map(([key, rows]) => ({
      key,
      label: key.charAt(0).toUpperCase() + key.slice(1),
      rows,
    }));
  }, [members, groupBy]);

  if (!school) return null;
  if (!allowed) {
    return (
      <div className="panel">
        <h1>School users</h1>
        <p role="alert" className="mt-4">
          You do not have permission to manage school users.
        </p>
      </div>
    );
  }

  const currentPageIds = (members || []).map((m) => m.id);
  const allPageSelected =
    currentPageIds.length > 0 &&
    currentPageIds.every((id) => selectedIds.has(id));
  const somePageSelected =
    currentPageIds.some((id) => selectedIds.has(id)) && !allPageSelected;

  const eligiblePendingInvIds = (invitations || [])
    .filter((i) => i.status === "pending" && grants.includes(i.role))
    .map((i) => i.id);
  const allInvSelected =
    eligiblePendingInvIds.length > 0 &&
    eligiblePendingInvIds.every((id) => selectedInvIds.has(id));
  const someInvSelected =
    eligiblePendingInvIds.some((id) => selectedInvIds.has(id)) &&
    !allInvSelected;

  const activeFiltersCount =
    roleFilters.length +
    (statusFilter !== "all" ? 1 : 0) +
    (verifiedFilter !== "all" ? 1 : 0) +
    (debouncedQ ? 1 : 0);

  function toggleSort(col: UsersViewPrefs["sort_by"]) {
    const nextDir: "asc" | "desc" =
      sortBy === col && sortDir === "asc" ? "desc" : "asc";
    setSortBy(col);
    setSortDir(nextDir);
    setPage(1);
    persistViewPrefs({ sort_by: col, sort_dir: nextDir });
  }

  function toggleInvSort(col: "email" | "role" | "created" | "expires") {
    const nextDir: "asc" | "desc" =
      invSortBy === col && invSortDir === "asc" ? "desc" : "asc";
    setInvSortBy(col);
    setInvSortDir(nextDir);
    setInvPage(1);
  }

  function clearFilters() {
    setSearchInput("");
    setDebouncedQ("");
    setRoleFilters([]);
    setStatusFilter("all");
    setVerifiedFilter("all");
    setPage(1);
    setSelectedIds(new Set());
  }

  async function openMemberDetail(mid: string) {
    if (!school) return;
    setError("");
    try {
      const res = await api<MemberDetail>(
        `/schools/${school.id}/members/${mid}`,
      );
      setDetail(res);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function patchSingleMember(mid: string, data: object, msg: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/schools/${school.id}/members/${mid}`, data, "PATCH");
      setNotice(msg);
      reload((v) => v + 1);
      if (detail?.id === mid) openMemberDetail(mid);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function executeBulkStatus(active: boolean) {
    if (!school || selectedIds.size === 0) return;
    setBusy(true);
    setError("");
    setNotice("");
    setBulkOutcome(null);
    try {
      const res = await api<BulkResult>(
        `/schools/${school.id}/members/bulk/status`,
        { member_ids: Array.from(selectedIds), active },
      );
      setBulkOutcome(res);
      if (res.failed.length === 0) {
        setNotice(
          `${res.updated.length} membership(s) ${active ? "activated" : "deactivated"}.`,
        );
        setSelectedIds(new Set());
      }
      reload((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setConfirmBulkStatus(null);
    }
  }

  async function executeBulkRoles() {
    if (!school || !bulkRoleOp || !bulkRoleTarget || selectedIds.size === 0)
      return;
    setBusy(true);
    setError("");
    setNotice("");
    setBulkOutcome(null);
    try {
      const res = await api<BulkResult>(
        `/schools/${school.id}/members/bulk/roles`,
        {
          member_ids: Array.from(selectedIds),
          operation: bulkRoleOp,
          role: bulkRoleTarget,
        },
      );
      setBulkOutcome(res);
      if (res.failed.length === 0) {
        setNotice(
          `Role '${bulkRoleTarget}' ${bulkRoleOp === "add" ? "added to" : "removed from"} ${res.updated.length} member(s).`,
        );
        setSelectedIds(new Set());
      }
      reload((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setBulkRoleOp(null);
      setBulkRoleTarget("");
    }
  }

  async function executeBulkInvitations(action: "resend" | "revoke") {
    if (!school || selectedInvIds.size === 0) return;
    setBusy(true);
    setError("");
    setNotice("");
    setBulkOutcome(null);
    try {
      const res = await api<BulkResult>(
        `/schools/${school.id}/invitations/bulk/${action}`,
        { invitation_ids: Array.from(selectedInvIds) },
      );
      setBulkOutcome(res);
      if (res.failed.length === 0) {
        setNotice(
          `${res.updated.length} invitation(s) ${action === "resend" ? "resent" : "revoked"}.`,
        );
        setSelectedInvIds(new Set());
      }
      reload((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setConfirmInvBulk(null);
    }
  }

  async function submitInvite(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    try {
      await api("/auth/invitations", {
        school_id: school.id,
        email: String(fd.get("email") || ""),
        role: String(fd.get("role") || "student"),
      });
      setInviteOpen(false);
      setNotice("Invitation sent.");
      setTab("invitations");
      reload((v) => v + 1);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const colVisible = (c: UsersViewPrefs["visible_columns"][number]) =>
    visibleCols.includes(c);

  return (
    <div className="min-w-0 grid gap-4">
      {/* Compact Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <div className="flex items-center gap-3">
            <h1>School users</h1>
            <span className="badge">{membersTotal} members</span>
            {invCounts.pending > 0 && (
              <span className="badge off">{invCounts.pending} pending</span>
            )}
          </div>
          <p className="text-sm text-muted mt-0.5">
            Manage memberships, role grants, and invitations at {school.name}.
          </p>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => setInviteOpen(true)}
        >
          <UserPlus size={17} aria-hidden />
          Invite user
        </button>
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="User directory sections"
        className="flex items-center gap-2 border-b border-border"
      >
        {(
          [
            ["members", `Members (${membersTotal})`],
            ["invitations", `Invitations (${invTotal})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => {
              setTab(key);
              setBulkOutcome(null);
              persistViewPrefs({ default_tab: key });
            }}
            className={
              "px-4 py-2.5 text-sm font-semibold border-b-2 -mb-px transition-colors " +
              (tab === key
                ? "border-primary text-primary"
                : "border-transparent text-muted hover:text-foreground")
            }
          >
            {label}
          </button>
        ))}
      </div>

      {error && <p role="alert">{error}</p>}
      {notice && <p className="notice">{notice}</p>}
      {bulkOutcome && bulkOutcome.failed.length > 0 && (
        <div
          role="alert"
          className="grid gap-1 text-xs rounded-xl border border-[var(--error)]/40 p-3"
        >
          <strong>
            Updated {bulkOutcome.updated.length}, failed{" "}
            {bulkOutcome.failed.length}:
          </strong>
          {bulkOutcome.failed.map((f) => (
            <div key={f.id}>
              {f.id.slice(0, 8)}…: {f.reason}
            </div>
          ))}
        </div>
      )}

      {/* MEMBERS TAB */}
      {tab === "members" && (
        <div className="grid gap-3">
          {/* Toolbar */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex-1 min-w-56 flex items-center gap-2.5 rounded-xl border border-[var(--control)] bg-[var(--input)] px-3.5 min-h-10 focus-within:border-primary">
              <Search size={16} className="text-muted shrink-0" aria-hidden />
              <input
                type="search"
                value={searchInput}
                onChange={(e) => {
                  setLoadingList(true);
                  setSearchInput(e.target.value);
                }}
                placeholder="Search name, email, phone, or ID…"
                aria-label="Search school members"
                className="w-full min-w-0 border-0 bg-transparent p-0 min-h-0 text-sm focus:outline-none"
              />
              {loadingList ? (
                <LoaderCircle
                  size={15}
                  className="text-muted shrink-0 motion-safe:animate-spin"
                  aria-label="Searching"
                />
              ) : (
                searchInput && (
                  <button
                    type="button"
                    aria-label="Clear search"
                    onClick={() => setSearchInput("")}
                    className="text-muted hover:text-foreground shrink-0"
                  >
                    <X size={15} />
                  </button>
                )
              )}
            </div>

            <select
              aria-label="Filter by membership status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as typeof statusFilter);
                setPage(1);
                setSelectedIds(new Set());
              }}
              className="min-h-10 py-2 text-sm"
            >
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="pending">Pending verification</option>
              <option value="inactive">Inactive</option>
            </select>

            <select
              aria-label="Filter by email verification"
              value={verifiedFilter}
              onChange={(e) => {
                setVerifiedFilter(e.target.value as typeof verifiedFilter);
                setPage(1);
                setSelectedIds(new Set());
              }}
              className="min-h-10 py-2 text-sm"
            >
              <option value="all">All verification</option>
              <option value="verified">Verified</option>
              <option value="unverified">Unverified</option>
            </select>

            <select
              aria-label="Group members by"
              value={groupBy}
              onChange={(e) => {
                const next = e.target.value as UsersViewPrefs["group_by"];
                setGroupBy(next);
                setCollapsedGroups(new Set());
                persistViewPrefs({ group_by: next });
              }}
              className="min-h-10 py-2 text-sm"
            >
              <option value="none">No grouping</option>
              <option value="role">Group by role</option>
              <option value="status">Group by status</option>
            </select>

            <div className="relative">
              <button
                type="button"
                aria-expanded={showColPicker}
                onClick={() => setShowColPicker((v) => !v)}
                className="hidden md:inline-flex items-center gap-1.5 rounded-xl border border-border bg-[var(--card)] px-3 min-h-10 text-xs font-semibold text-muted hover:text-foreground"
              >
                <Columns3 size={15} aria-hidden />
                Columns
              </button>
              {showColPicker && (
                <div className="panel absolute right-0 mt-1 w-52 p-3 shadow-xl z-20 grid gap-2 text-sm">
                  {(
                    [
                      ["email", "Email"],
                      ["roles", "Roles"],
                      ["status", "Status"],
                      ["joined", "Joined date"],
                      ["last_active", "Last active"],
                    ] as const
                  ).map(([colKey, label]) => (
                    <label
                      key={colKey}
                      className="flex items-center gap-2.5 font-normal cursor-pointer whitespace-nowrap"
                    >
                      <input
                        type="checkbox"
                        checked={colVisible(colKey)}
                        onChange={(e) => {
                          const next = e.target.checked
                            ? [...visibleCols, colKey]
                            : visibleCols.filter((c) => c !== colKey);
                          setVisibleCols(next);
                          persistViewPrefs({ visible_columns: next });
                        }}
                        className="size-4 shrink-0"
                      />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Dynamic Multi-Role Filter Chips */}
          {availableRoles.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-muted font-medium">Roles:</span>
              {availableRoles.map((r) => {
                const active = roleFilters.includes(r);
                return (
                  <button
                    key={r}
                    type="button"
                    aria-pressed={active}
                    onClick={() => {
                      setRoleFilters((prev) =>
                        prev.includes(r)
                          ? prev.filter((x) => x !== r)
                          : [...prev, r],
                      );
                      setPage(1);
                      setSelectedIds(new Set());
                    }}
                    className={
                      "rounded-full border px-3 py-1 capitalize font-semibold transition-colors " +
                      (active
                        ? "border-primary bg-[var(--selected)] text-[var(--selected-foreground)]"
                        : "border-border bg-[var(--card)] text-muted hover:text-foreground")
                    }
                  >
                    {r}
                  </button>
                );
              })}
              {activeFiltersCount > 0 && (
                <button
                  type="button"
                  onClick={clearFilters}
                  className="action text-xs ml-1"
                >
                  Clear filters ({activeFiltersCount})
                </button>
              )}
            </div>
          )}

          {/* Contextual Bulk Action Bar */}
          <BulkActionBar
            selectedCount={selectedIds.size}
            scopeLabel="selected memberships"
            onClear={() => setSelectedIds(new Set())}
          >
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmBulkStatus(true)}
              className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)]"
            >
              Activate
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmBulkStatus(false)}
              className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)] text-[var(--error)]"
            >
              Deactivate
            </button>
            {grants.length > 0 && (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setBulkRoleOp("add");
                    setBulkRoleTarget(grants[0]);
                  }}
                  className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)]"
                >
                  Add role
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setBulkRoleOp("remove");
                    setBulkRoleTarget(grants[0]);
                  }}
                  className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)]"
                >
                  Remove role
                </button>
              </>
            )}
          </BulkActionBar>

          {/* Desktop Data Table */}
          <div className="hidden md:block rounded-2xl border border-border bg-[var(--card)] overflow-hidden">
            {members === null ? (
              <p className="p-6 text-sm text-muted">Loading members…</p>
            ) : members.length === 0 ? (
              <div className="p-8 text-center grid gap-2">
                <p className="text-sm font-medium">
                  No matching school members found.
                </p>
                {activeFiltersCount > 0 && (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="action text-xs mx-auto"
                  >
                    Reset filters
                  </button>
                )}
              </div>
            ) : (
              <table className="w-full text-left border-collapse text-sm">
                <thead className="sticky top-0 bg-[var(--card-elevated)] border-b border-border">
                  <tr>
                    <th className="w-10 px-4 py-3">
                      <IndeterminateCheckbox
                        label="Select all members on current page"
                        checked={allPageSelected}
                        indeterminate={somePageSelected}
                        onChange={(checked) => {
                          const next = new Set(selectedIds);
                          for (const id of currentPageIds) {
                            if (checked) next.add(id);
                            else next.delete(id);
                          }
                          setSelectedIds(next);
                        }}
                      />
                    </th>
                    <th className="px-3 py-3">
                      <SortableHeader
                        label="Member"
                        active={sortBy === "name"}
                        direction={sortDir}
                        onSort={() => toggleSort("name")}
                      />
                    </th>
                    {colVisible("email") && (
                      <th className="px-3 py-3">
                        <SortableHeader
                          label="Email"
                          active={sortBy === "email"}
                          direction={sortDir}
                          onSort={() => toggleSort("email")}
                        />
                      </th>
                    )}
                    {colVisible("roles") && (
                      <th className="px-3 py-3">
                        <SortableHeader
                          label="Roles"
                          active={sortBy === "role"}
                          direction={sortDir}
                          onSort={() => toggleSort("role")}
                        />
                      </th>
                    )}
                    {colVisible("status") && (
                      <th className="px-3 py-3">
                        <SortableHeader
                          label="Status"
                          active={sortBy === "status"}
                          direction={sortDir}
                          onSort={() => toggleSort("status")}
                        />
                      </th>
                    )}
                    {colVisible("joined") && (
                      <th className="px-3 py-3">
                        <SortableHeader
                          label="Joined"
                          active={sortBy === "joined"}
                          direction={sortDir}
                          onSort={() => toggleSort("joined")}
                        />
                      </th>
                    )}
                    {colVisible("last_active") && (
                      <th className="px-3 py-3">
                        <SortableHeader
                          label="Last active"
                          active={sortBy === "last_active"}
                          direction={sortDir}
                          onSort={() => toggleSort("last_active")}
                        />
                      </th>
                    )}
                    <th className="w-14 px-3 py-3 text-right">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {groupedMembers.map((group) => {
                    const isCollapsed = collapsedGroups.has(group.key);
                    const groupIds = group.rows.map((r) => r.id);
                    const allGroupSel =
                      groupIds.length > 0 &&
                      groupIds.every((id) => selectedIds.has(id));
                    const someGroupSel =
                      groupIds.some((id) => selectedIds.has(id)) &&
                      !allGroupSel;
                    const schoolTotalForGroup = groupCounts[group.key];

                    return (
                      <FragmentGroup key={group.key}>
                        {groupBy !== "none" && (
                          <tr className="bg-[var(--card-elevated)]/60">
                            <td className="px-4 py-2">
                              <IndeterminateCheckbox
                                label={`Select ${group.label} group on page`}
                                checked={allGroupSel}
                                indeterminate={someGroupSel}
                                onChange={(checked) => {
                                  const next = new Set(selectedIds);
                                  for (const id of groupIds) {
                                    if (checked) next.add(id);
                                    else next.delete(id);
                                  }
                                  setSelectedIds(next);
                                }}
                              />
                            </td>
                            <td colSpan={7} className="px-3 py-2">
                              <button
                                type="button"
                                onClick={() => {
                                  setCollapsedGroups((prev) => {
                                    const next = new Set(prev);
                                    if (next.has(group.key))
                                      next.delete(group.key);
                                    else next.add(group.key);
                                    return next;
                                  });
                                }}
                                className="inline-flex items-center gap-2 text-xs font-semibold text-foreground"
                              >
                                {isCollapsed ? (
                                  <ChevronRight size={14} />
                                ) : (
                                  <ChevronDown size={14} />
                                )}
                                <span>{group.label}</span>
                                <span className="text-muted font-normal">
                                  ({group.rows.length} on page
                                  {typeof schoolTotalForGroup === "number"
                                    ? ` · ${schoolTotalForGroup} total`
                                    : ""}
                                  )
                                </span>
                              </button>
                            </td>
                          </tr>
                        )}
                        {!isCollapsed &&
                          group.rows.map((mRow) => {
                            const canModify =
                              mRow.id !== school.member &&
                              mRow.roles.every((r) => grants.includes(r));
                            const menuItems = [
                              {
                                id: "details",
                                label: "View details",
                                onSelect: () => openMemberDetail(mRow.id),
                              },
                              ...(canModify
                                ? [
                                    {
                                      id: "roles",
                                      label: "Manage roles",
                                      onSelect: () => setRoleManageMember(mRow),
                                    },
                                    {
                                      id: "toggle",
                                      label: mRow.active
                                        ? "Deactivate membership"
                                        : "Activate membership",
                                      danger: mRow.active,
                                      onSelect: () => {
                                        if (mRow.active)
                                          setConfirmSingleDeactivate(mRow);
                                        else
                                          patchSingleMember(
                                            mRow.id,
                                            { active: true },
                                            "Membership activated.",
                                          );
                                      },
                                    },
                                  ]
                                : []),
                            ];
                            return (
                              <tr
                                key={mRow.id}
                                className="hover:bg-[var(--card-elevated)]/50"
                              >
                                <td className="px-4 py-2.5">
                                  <IndeterminateCheckbox
                                    label={`Select ${mRow.name}`}
                                    checked={selectedIds.has(mRow.id)}
                                    onChange={(checked) => {
                                      setSelectedIds((prev) => {
                                        const next = new Set(prev);
                                        if (checked) next.add(mRow.id);
                                        else next.delete(mRow.id);
                                        return next;
                                      });
                                    }}
                                  />
                                </td>
                                <td className="px-3 py-2.5">
                                  <button
                                    type="button"
                                    onClick={() => openMemberDetail(mRow.id)}
                                    className="flex items-center gap-2.5 text-left hover:text-primary"
                                  >
                                    <span className="grid place-items-center size-8 rounded-full bg-primary/12 text-primary text-xs font-bold shrink-0">
                                      {mRow.name.slice(0, 2).toUpperCase()}
                                    </span>
                                    <span className="min-w-0">
                                      <span className="block font-semibold truncate">
                                        {mRow.name}
                                      </span>
                                      {mRow.phone && (
                                        <span className="block text-xs text-muted">
                                          {mRow.phone}
                                        </span>
                                      )}
                                    </span>
                                  </button>
                                </td>
                                {colVisible("email") && (
                                  <td className="px-3 py-2.5 text-muted truncate max-w-52">
                                    {mRow.email}
                                  </td>
                                )}
                                {colVisible("roles") && (
                                  <td className="px-3 py-2.5">
                                    <div className="flex flex-wrap gap-1">
                                      {mRow.roles.map((r) => (
                                        <span
                                          key={r}
                                          className="rounded-full border border-border bg-[var(--card-elevated)] px-2 py-0.5 text-xs font-medium capitalize"
                                        >
                                          {r}
                                        </span>
                                      ))}
                                    </div>
                                  </td>
                                )}
                                {colVisible("status") && (
                                  <td className="px-3 py-2.5">
                                    <span
                                      className={
                                        mRow.active ? "badge" : "badge off"
                                      }
                                    >
                                      {memberStatusLabel(mRow)}
                                    </span>
                                  </td>
                                )}
                                {colVisible("joined") && (
                                  <td className="px-3 py-2.5 text-xs text-muted whitespace-nowrap">
                                    {new Date(mRow.created).toLocaleDateString(
                                      "en-IN",
                                      { timeZone: school.timezone },
                                    )}
                                  </td>
                                )}
                                {colVisible("last_active") && (
                                  <td className="px-3 py-2.5 text-xs text-muted whitespace-nowrap">
                                    {mRow.last_login
                                      ? new Date(
                                          mRow.last_login,
                                        ).toLocaleDateString("en-IN", {
                                          timeZone: school.timezone,
                                        })
                                      : "—"}
                                  </td>
                                )}
                                <td className="px-3 py-2.5 text-right">
                                  <ActionMenu
                                    label={`Actions for ${mRow.name}`}
                                    items={menuItems}
                                  />
                                </td>
                              </tr>
                            );
                          })}
                      </FragmentGroup>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {/* Mobile Card List (same selection & data model) */}
          <div className="md:hidden grid gap-2.5">
            {members === null ? (
              <p className="text-sm text-muted">Loading members…</p>
            ) : members.length === 0 ? (
              <p className="text-sm text-muted">
                No matching school members found.
              </p>
            ) : (
              members.map((mRow) => (
                <div
                  key={mRow.id}
                  className="panel flex items-start justify-between gap-3 p-3.5"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="pt-1">
                      <IndeterminateCheckbox
                        label={`Select ${mRow.name}`}
                        checked={selectedIds.has(mRow.id)}
                        onChange={(checked) => {
                          setSelectedIds((prev) => {
                            const next = new Set(prev);
                            if (checked) next.add(mRow.id);
                            else next.delete(mRow.id);
                            return next;
                          });
                        }}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => openMemberDetail(mRow.id)}
                      className="text-left min-w-0"
                    >
                      <div className="font-semibold text-sm truncate">
                        {mRow.name}
                      </div>
                      <div className="text-xs text-muted truncate">
                        {mRow.email}
                      </div>
                      <div className="flex flex-wrap gap-1.5 mt-2">
                        {mRow.roles.map((r) => (
                          <span
                            key={r}
                            className="rounded-full border border-border px-2 py-0.5 text-[11px] capitalize"
                          >
                            {r}
                          </span>
                        ))}
                        <span className={mRow.active ? "badge" : "badge off"}>
                          {memberStatusLabel(mRow)}
                        </span>
                      </div>
                    </button>
                  </div>
                  <ActionMenu
                    label={`Actions for ${mRow.name}`}
                    items={[
                      {
                        id: "details",
                        label: "View details",
                        onSelect: () => openMemberDetail(mRow.id),
                      },
                      ...(mRow.id !== school.member &&
                      mRow.roles.every((r) => grants.includes(r))
                        ? [
                            {
                              id: "roles",
                              label: "Manage roles",
                              onSelect: () => setRoleManageMember(mRow),
                            },
                            {
                              id: "toggle",
                              label: mRow.active ? "Deactivate" : "Activate",
                              danger: mRow.active,
                              onSelect: () => {
                                if (mRow.active)
                                  setConfirmSingleDeactivate(mRow);
                                else
                                  patchSingleMember(
                                    mRow.id,
                                    { active: true },
                                    "Membership activated.",
                                  );
                              },
                            },
                          ]
                        : []),
                    ]}
                  />
                </div>
              ))
            )}
          </div>

          <PaginationBar
            page={page}
            pageSize={pageSize}
            total={membersTotal}
            onPageChange={setPage}
            onPageSizeChange={(n) => {
              setPageSize(n);
              setPage(1);
              persistViewPrefs({ page_size: n });
            }}
          />
        </div>
      )}

      {/* INVITATIONS TAB */}
      {tab === "invitations" && (
        <div className="grid gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <input
              type="search"
              value={invSearch}
              onChange={(e) => setInvSearch(e.target.value)}
              placeholder="Search invitee email or role…"
              className="flex-1 min-w-52 min-h-10 py-2 text-sm"
            />
            <select
              aria-label="Filter invitations by status"
              value={invStatus}
              onChange={(e) => {
                setInvStatus(e.target.value as typeof invStatus);
                setInvPage(1);
                setSelectedInvIds(new Set());
              }}
              className="min-h-10 py-2 text-sm"
            >
              <option value="all">All statuses</option>
              <option value="pending">Pending ({invCounts.pending})</option>
              <option value="accepted">Accepted ({invCounts.accepted})</option>
              <option value="expired">Expired ({invCounts.expired})</option>
              <option value="revoked">Revoked ({invCounts.revoked})</option>
            </select>
          </div>

          <BulkActionBar
            selectedCount={selectedInvIds.size}
            scopeLabel="pending invitations"
            onClear={() => setSelectedInvIds(new Set())}
          >
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmInvBulk("resend")}
              className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)]"
            >
              Resend selected
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmInvBulk("revoke")}
              className="action text-xs px-3 min-h-9 rounded-full border border-border bg-[var(--card)] text-[var(--error)]"
            >
              Revoke selected
            </button>
          </BulkActionBar>

          <div className="rounded-2xl border border-border bg-[var(--card)] overflow-x-auto">
            {invitations === null ? (
              <p className="p-6 text-sm text-muted">Loading invitations…</p>
            ) : invitations.length === 0 ? (
              <p className="p-8 text-center text-sm text-muted">
                No matching invitations.
              </p>
            ) : (
              <table className="w-full text-left border-collapse text-sm">
                <thead className="bg-[var(--card-elevated)] border-b border-border">
                  <tr>
                    <th className="w-10 px-4 py-3">
                      <IndeterminateCheckbox
                        label="Select all pending invitations"
                        checked={allInvSelected}
                        indeterminate={someInvSelected}
                        onChange={(checked) => {
                          const next = new Set(selectedInvIds);
                          for (const id of eligiblePendingInvIds) {
                            if (checked) next.add(id);
                            else next.delete(id);
                          }
                          setSelectedInvIds(next);
                        }}
                      />
                    </th>
                    <th className="px-3 py-3">
                      <SortableHeader
                        label="Invitee"
                        active={invSortBy === "email"}
                        direction={invSortDir}
                        onSort={() => toggleInvSort("email")}
                      />
                    </th>
                    <th className="px-3 py-3">
                      <SortableHeader
                        label="Role"
                        active={invSortBy === "role"}
                        direction={invSortDir}
                        onSort={() => toggleInvSort("role")}
                      />
                    </th>
                    <th className="px-3 py-3 text-xs font-semibold uppercase tracking-wider text-muted">
                      Invited by
                    </th>
                    <th className="px-3 py-3">
                      <SortableHeader
                        label="Expires"
                        active={invSortBy === "expires"}
                        direction={invSortDir}
                        onSort={() => toggleInvSort("expires")}
                      />
                    </th>
                    <th className="px-3 py-3 text-xs font-semibold uppercase tracking-wider text-muted">
                      Status
                    </th>
                    <th className="w-14 px-3 py-3 text-right">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {invitations.map((inv) => {
                    const eligible =
                      inv.status === "pending" && grants.includes(inv.role);
                    return (
                      <tr
                        key={inv.id}
                        className="hover:bg-[var(--card-elevated)]/50"
                      >
                        <td className="px-4 py-2.5">
                          {eligible && (
                            <IndeterminateCheckbox
                              label={`Select invitation for ${inv.email}`}
                              checked={selectedInvIds.has(inv.id)}
                              onChange={(checked) => {
                                setSelectedInvIds((prev) => {
                                  const next = new Set(prev);
                                  if (checked) next.add(inv.id);
                                  else next.delete(inv.id);
                                  return next;
                                });
                              }}
                            />
                          )}
                        </td>
                        <td className="px-3 py-2.5 font-medium">{inv.email}</td>
                        <td className="px-3 py-2.5 capitalize">{inv.role}</td>
                        <td className="px-3 py-2.5 text-muted text-xs">
                          {inv.invited_by}
                        </td>
                        <td className="px-3 py-2.5 text-xs text-muted whitespace-nowrap">
                          {new Date(inv.expires).toLocaleString("en-IN", {
                            timeZone: school.timezone,
                          })}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={
                              inv.status === "pending" ||
                              inv.status === "accepted"
                                ? "badge"
                                : "badge off"
                            }
                          >
                            {inv.status}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          {eligible && (
                            <ActionMenu
                              label={`Actions for ${inv.email}`}
                              items={[
                                {
                                  id: "resend",
                                  label: "Resend invitation",
                                  onSelect: async () => {
                                    setBusy(true);
                                    try {
                                      await api(
                                        `/auth/invitations/${inv.id}/resend?school_id=${school.id}`,
                                        {},
                                      );
                                      setNotice("Invitation resent.");
                                      reload((v) => v + 1);
                                    } catch (e) {
                                      setError((e as Error).message);
                                    } finally {
                                      setBusy(false);
                                    }
                                  },
                                },
                                {
                                  id: "revoke",
                                  label: "Revoke invitation",
                                  danger: true,
                                  onSelect: async () => {
                                    setBusy(true);
                                    try {
                                      await api(
                                        `/auth/invitations/${inv.id}/revoke?school_id=${school.id}`,
                                        {},
                                      );
                                      setNotice("Invitation revoked.");
                                      reload((v) => v + 1);
                                    } catch (e) {
                                      setError((e as Error).message);
                                    } finally {
                                      setBusy(false);
                                    }
                                  },
                                },
                              ]}
                            />
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          <PaginationBar
            page={invPage}
            pageSize={pageSize}
            total={invTotal}
            onPageChange={setInvPage}
          />
        </div>
      )}

      {/* Invite User Drawer */}
      <Drawer
        open={inviteOpen}
        title="Invite school user"
        description={`Send an email invitation to join ${school.name}.`}
        onClose={() => setInviteOpen(false)}
      >
        <form onSubmit={submitInvite} className="grid gap-4">
          <label>
            Email address
            <input required type="email" name="email" placeholder="user@example.com" />
          </label>
          <label>
            Role
            <select name="role" defaultValue={grants[0] || "student"}>
              {grants.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={busy} className="btn">
            <MailPlus size={17} aria-hidden />
            Send invitation
          </button>
        </form>
      </Drawer>

      {/* Member Detail Drawer */}
      <Drawer
        open={Boolean(detail)}
        title={detail?.name || "Member details"}
        description={detail?.email}
        onClose={() => setDetail(null)}
      >
        {detail && (
          <div className="grid gap-5 text-sm">
            <div className="grid gap-2">
              <div className="flex flex-wrap gap-1.5">
                {detail.roles.map((r) => (
                  <span key={r} className="badge">
                    {r}
                  </span>
                ))}
                <span className={detail.active ? "badge" : "badge off"}>
                  {memberStatusLabel(detail)}
                </span>
              </div>
              {detail.phone && (
                <p className="text-xs text-muted">Phone: {detail.phone}</p>
              )}
              <p className="text-xs text-muted">
                Joined:{" "}
                {new Date(detail.created).toLocaleString("en-IN", {
                  timeZone: school.timezone,
                })}
              </p>
              <p className="text-xs text-muted">
                Last active:{" "}
                {detail.last_login
                  ? new Date(detail.last_login).toLocaleString("en-IN", {
                      timeZone: school.timezone,
                    })
                  : "No recorded login"}
              </p>
            </div>

            {(detail.has_learner_profile || detail.has_instructor_profile) && (
              <div className="flex flex-wrap gap-3 border-t border-border pt-3">
                {detail.has_learner_profile && (
                  <Link
                    href={`/learners?selected=${detail.id}`}
                    className="action text-xs"
                  >
                    Open learner workspace →
                  </Link>
                )}
                {detail.has_instructor_profile && (
                  <Link href="/instructors" className="action text-xs">
                    Open instructors →
                  </Link>
                )}
              </div>
            )}

            <div className="border-t border-border pt-3 grid gap-2">
              <h3 className="text-sm font-semibold">Recent account activity</h3>
              {detail.recent_activity.length === 0 ? (
                <p className="text-xs text-muted">No recorded events.</p>
              ) : (
                detail.recent_activity.map((ev) => (
                  <div
                    key={ev.id}
                    className="text-xs border-b border-border pb-2"
                  >
                    <span className="font-semibold">{ev.event}</span>
                    <span className="block text-muted">
                      {new Date(ev.created).toLocaleString("en-IN", {
                        timeZone: school.timezone,
                      })}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </Drawer>

      {/* Manage Single Member Roles Dialog */}
      <Dialog
        open={Boolean(roleManageMember)}
        title={
          roleManageMember ? `Manage roles · ${roleManageMember.name}` : "Roles"
        }
        description="Add or remove permitted roles without replacing unrelated assignments."
        onClose={() => setRoleManageMember(null)}
      >
        {roleManageMember && (
          <div className="grid gap-2">
            {grants.map((r) => {
              const has = roleManageMember.roles.includes(r);
              const canRemove = has && roleManageMember.roles.length > 1;
              return (
                <div
                  key={r}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border"
                >
                  <span className="text-sm font-medium capitalize">{r}</span>
                  {has ? (
                    <button
                      type="button"
                      disabled={busy || !canRemove}
                      onClick={() => {
                        const target = roleManageMember;
                        setRoleManageMember(null);
                        patchSingleMember(
                          target.id,
                          { remove: r },
                          `Removed role '${r}'.`,
                        );
                      }}
                      className="action text-xs text-[var(--error)]"
                    >
                      {canRemove ? "Remove" : "Required (last role)"}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        const target = roleManageMember;
                        setRoleManageMember(null);
                        patchSingleMember(
                          target.id,
                          { add: r },
                          `Added role '${r}'.`,
                        );
                      }}
                      className="action text-xs"
                    >
                      + Add
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Dialog>

      {/* Single Deactivate Confirmation */}
      <Dialog
        open={Boolean(confirmSingleDeactivate)}
        title="Deactivate membership?"
        description={
          confirmSingleDeactivate
            ? `${confirmSingleDeactivate.name} will lose access to ${school.name} without deleting their global account.`
            : ""
        }
        onClose={() => setConfirmSingleDeactivate(null)}
      >
        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            className="action px-4 min-h-10"
            onClick={() => setConfirmSingleDeactivate(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              const target = confirmSingleDeactivate;
              setConfirmSingleDeactivate(null);
              if (target)
                patchSingleMember(
                  target.id,
                  { active: false },
                  "Membership deactivated.",
                );
            }}
          >
            Deactivate
          </button>
        </div>
      </Dialog>

      {/* Bulk Status Confirmation */}
      <Dialog
        open={confirmBulkStatus !== null}
        title={`${confirmBulkStatus ? "Activate" : "Deactivate"} ${selectedIds.size} selected school memberships?`}
        description={
          confirmBulkStatus === false
            ? "This removes their access to this school without deleting their global user accounts or historical records."
            : "This restores school access for eligible selected memberships."
        }
        onClose={() => setConfirmBulkStatus(null)}
      >
        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            className="action px-4 min-h-10"
            onClick={() => setConfirmBulkStatus(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            className="btn"
            onClick={() => executeBulkStatus(Boolean(confirmBulkStatus))}
          >
            Confirm
          </button>
        </div>
      </Dialog>

      {/* Bulk Role Add/Remove Dialog */}
      <Dialog
        open={bulkRoleOp !== null}
        title={`${bulkRoleOp === "add" ? "Add role to" : "Remove role from"} ${selectedIds.size} selected members`}
        description="Existing unrelated role assignments are preserved."
        onClose={() => setBulkRoleOp(null)}
      >
        <div className="grid gap-4">
          <label>
            Select role
            <select
              value={bulkRoleTarget}
              onChange={(e) => setBulkRoleTarget(e.target.value)}
            >
              {grants.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <div className="flex justify-end gap-3">
            <button
              type="button"
              className="action px-4 min-h-10"
              onClick={() => setBulkRoleOp(null)}
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy || !bulkRoleTarget}
              className="btn"
              onClick={executeBulkRoles}
            >
              Apply
            </button>
          </div>
        </div>
      </Dialog>

      {/* Bulk Invitations Confirmation */}
      <Dialog
        open={confirmInvBulk !== null}
        title={`${confirmInvBulk === "resend" ? "Resend" : "Revoke"} ${selectedInvIds.size} selected invitations?`}
        description={
          confirmInvBulk === "resend"
            ? "Respects the 1-minute per-recipient resend cooldown."
            : "Revoked invitations can no longer be accepted."
        }
        onClose={() => setConfirmInvBulk(null)}
      >
        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            className="action px-4 min-h-10"
            onClick={() => setConfirmInvBulk(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            className="btn"
            onClick={() =>
              confirmInvBulk && executeBulkInvitations(confirmInvBulk)
            }
          >
            Confirm
          </button>
        </div>
      </Dialog>
    </div>
  );
}

function FragmentGroup({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
