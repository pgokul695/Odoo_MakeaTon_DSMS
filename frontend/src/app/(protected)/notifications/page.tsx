"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCheck } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import {
  ActionItem,
  NotificationItem,
  fetchActionItems,
  markAllNotificationsRead,
  markNotificationRead,
} from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

export default function NotificationsPage() {
  const { workspace, reload } = useWorkspace();
  const school = workspace?.active_school;
  const table = useServerTable<NotificationItem>({
    endpoint: school ? `/notifications/paged?school_id=${encodeURIComponent(school.id)}` : null,
    schoolId: school?.id,
    defaultSortBy: "created",
    defaultSortDir: "desc",
    initialFilters: { unread_only: "all" },
  });
  const unreadCount = workspace?.unread_notifications ?? 0;
  const [actionItems, setActionItems] = useState<ActionItem[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    if (!school) return;
    setError("");
    table.refresh();
    try {
      const actionRes = await fetchActionItems(school.id);
      setActionItems(actionRes.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, table]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    fetchActionItems(school.id)
      .then((actionRes) => alive && setActionItems(actionRes.items))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school]);

  async function readOne(id: string) {
    setBusy(true);
    try {
      await markNotificationRead(id);
      await loadData();
      reload().catch(() => {});
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function readAll() {
    if (!school) return;
    setBusy(true);
    try {
      await markAllNotificationsRead(school.id);
      await loadData();
      reload().catch(() => {});
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Notifications &amp; tasks</h1>
          <p className="text-sm text-muted mt-1">
            Tasks needing attention and recent updates.
          </p>
        </div>
        {unreadCount > 0 && (
          <button
            type="button"
            disabled={busy}
            className="btn"
            onClick={readAll}
          >
            <CheckCheck size={17} aria-hidden />
            Mark all as read ({unreadCount})
          </button>
        )}
      </div>

      {error && <p role="alert">{error}</p>}

      <section className="panel grid gap-3">
        <h2>Unresolved action items</h2>
        {actionItems === null ? (
          <p className="text-sm text-muted">Checking action items…</p>
        ) : actionItems.length === 0 ? (
          <p className="text-sm text-muted">
            No unresolved operational action items for {school.name}.
          </p>
        ) : (
          actionItems.map((item) => (
            <div key={item.id} className="row">
              <div className="flex-1 min-w-44">
                <strong>{item.title}</strong>
                <p className="text-sm text-muted">{item.description}</p>
              </div>
              <span className="badge">{item.priority}</span>
              <Link href={item.route} className="action">
                Open
              </Link>
            </div>
          ))
        )}
      </section>

      <section className="grid gap-3">
        <h2>Notifications</h2>
        <DataTable
          rows={table.rows}
          rowKey={(r) => r.id}
          total={table.total}
          page={table.page}
          pageSize={table.pageSize}
          onPageChange={table.setPage}
          onPageSizeChange={table.setPageSize}
          search={table.searchInput}
          onSearchChange={table.setSearchInput}
          searchPlaceholder="Search notifications…"
          loading={table.loading}
          error={table.error}
          onRetry={table.refresh}
          onRefresh={table.refresh}
          filters={
            <label className="inline-flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                checked={table.filters.unread_only === "true"}
                onChange={(e) =>
                  table.setFilter("unread_only", e.target.checked ? "true" : "all")
                }
              />
              Unread only
            </label>
          }
          columns={[
            {
              key: "title",
              header: "Notification",
              hideable: false,
              cell: (r) => (
                <div>
                  <div className="font-medium">{r.title}</div>
                  <div className="text-xs text-muted">{r.body}</div>
                </div>
              ),
            },
            {
              key: "status",
              header: "State",
              cell: (r) => (
                <StatusBadge
                  status={r.read_at ? "INACTIVE" : "ISSUED"}
                  label={r.read_at ? "Read" : "Unread"}
                />
              ),
            },
            {
              key: "actions",
              header: "",
              hideable: false,
              cell: (r) => (
                <div className="flex items-center justify-end gap-2">
                  {r.route && (
                    <Link href={r.route} className="btn-secondary text-xs">
                      View
                    </Link>
                  )}
                  {!r.read_at && (
                    <button
                      type="button"
                      disabled={busy}
                      className="btn-quiet text-xs"
                      onClick={() => readOne(r.id)}
                    >
                      Mark read
                    </button>
                  )}
                </div>
              ),
            },
          ]}
        />
      </section>
    </div>
  );
}
