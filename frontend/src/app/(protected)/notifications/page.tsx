"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCheck } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import {
  ActionItem,
  NotificationItem,
  fetchActionItems,
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../../../lib/api";

export default function NotificationsPage() {
  const { workspace, reload } = useWorkspace();
  const school = workspace?.active_school;
  const [notifications, setNotifications] = useState<NotificationItem[] | null>(
    null,
  );
  const [unreadCount, setUnreadCount] = useState(0);
  const [actionItems, setActionItems] = useState<ActionItem[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const [notifRes, actionRes] = await Promise.all([
        fetchNotifications(school.id),
        fetchActionItems(school.id),
      ]);
      setNotifications(notifRes.items);
      setUnreadCount(notifRes.unread_count);
      setActionItems(actionRes.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    Promise.all([fetchNotifications(school.id), fetchActionItems(school.id)])
      .then(([notifRes, actionRes]) => {
        if (!alive) return;
        setNotifications(notifRes.items);
        setUnreadCount(notifRes.unread_count);
        setActionItems(actionRes.items);
      })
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
          <h1>Notifications & action centre</h1>
          <p className="text-sm text-muted mt-1">
            Reading a notification does not automatically resolve operational
            action items.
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

      <section className="panel grid gap-3">
        <h2>Notifications</h2>
        {notifications === null ? (
          <p className="text-sm text-muted">Loading notifications…</p>
        ) : notifications.length === 0 ? (
          <p className="text-sm text-muted">No notifications yet.</p>
        ) : (
          notifications.map((n) => (
            <div key={n.id} className="row">
              <div className="flex-1 min-w-44">
                <div className="flex items-center gap-2">
                  <strong>{n.title}</strong>
                  {!n.read_at && <span className="badge">Unread</span>}
                </div>
                <p className="text-sm text-muted mt-0.5">{n.body}</p>
                <small className="text-xs text-muted">
                  {new Date(n.created).toLocaleString("en-IN", {
                    timeZone: school.timezone,
                  })}{" "}
                  ({school.timezone})
                </small>
              </div>
              <div className="flex items-center gap-3 shrink-0">
                {n.route && (
                  <Link href={n.route} className="action">
                    View
                  </Link>
                )}
                {!n.read_at && (
                  <button
                    type="button"
                    disabled={busy}
                    className="action min-h-11 px-2"
                    onClick={() => readOne(n.id)}
                  >
                    Mark read
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
