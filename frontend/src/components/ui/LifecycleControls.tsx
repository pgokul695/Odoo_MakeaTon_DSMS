"use client";

import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Dialog } from "./Dialog";
import { StatusBadge } from "./StatusBadge";

export type AuditRow = {
  id: string;
  action: string;
  actor_id: string | null;
  data: Record<string, unknown>;
  created: string;
};

export function LifecycleAuditList({
  schoolId,
  entityId,
  refreshKey,
}: {
  schoolId: string;
  entityId: string;
  refreshKey?: number;
}) {
  const [items, setItems] = useState<AuditRow[]>([]);

  useEffect(() => {
    let active = true;
    api<{ items: AuditRow[] }>(`/schools/${schoolId}/lifecycle/audit/${entityId}`)
      .then((res) => {
        if (active) setItems(res.items);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [schoolId, entityId, refreshKey]);

  if (items.length === 0) {
    return <p className="text-xs text-muted">No lifecycle transitions recorded yet.</p>;
  }

  return (
    <div className="grid gap-1.5 text-xs">
      {items.map((a) => (
        <div key={a.id} className="border-b border-border pb-1.5 flex flex-wrap justify-between gap-2">
          <div>
            <strong>{a.action}</strong>
            {a.data?.from_status || a.data?.to_status ? (
              <span className="text-muted">
                {" "}
                · {String(a.data.from_status ?? "")} → {String(a.data.to_status ?? "")}
              </span>
            ) : null}
            {a.data?.reason ? (
              <div className="text-muted">Reason: {String(a.data.reason)}</div>
            ) : null}
          </div>
          <span className="text-muted">{new Date(a.created).toLocaleString()}</span>
        </div>
      ))}
    </div>
  );
}

type ImpactSummary = {
  can_delete: boolean;
  blockers: string[];
  upcoming_lessons?: number;
  historical_lessons?: number;
  assigned_learners?: number;
  assigned_vehicles?: number;
  active_enrollments?: number;
  outstanding_paise?: number;
  active_work_orders?: number;
  active_restrictions?: number;
};

export function LifecycleDialog({
  open,
  onClose,
  title,
  targetStatus,
  isDelete = false,
  impact,
  showLessonResolution = false,
  replacementOptions = [],
  replacementLabel = "Reassign to",
  showRevokeMembership = false,
  showDisposalFields = false,
  onSubmit,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  targetStatus: string;
  isDelete?: boolean;
  impact: ImpactSummary | null;
  showLessonResolution?: boolean;
  replacementOptions?: Array<{ id: string; label: string }>;
  replacementLabel?: string;
  showRevokeMembership?: boolean;
  showDisposalFields?: boolean;
  onSubmit: (payload: {
    reason: string;
    notes: string;
    lesson_action: "none" | "cancel" | "reassign";
    reassign_to_id: string;
    revoke_membership: boolean;
    disposal_date: string;
    disposal_notes: string;
  }) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  const [lessonAction, setLessonAction] = useState<"none" | "cancel" | "reassign">("none");
  const [reassignToId, setReassignToId] = useState("");
  const [revokeMembership, setRevokeMembership] = useState(false);
  const [disposalDate, setDisposalDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [disposalNotes, setDisposalNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onSubmit({
        reason,
        notes,
        lesson_action: lessonAction,
        reassign_to_id: reassignToId,
        revoke_membership: revokeMembership,
        disposal_date: disposalDate,
        disposal_notes: disposalNotes,
      });
      setReason("");
      setNotes("");
      onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title={title}>
      <form onSubmit={handleSubmit} className="grid gap-3 text-xs">
        {error ? <p role="alert">{error}</p> : null}

        {impact ? (
          <div className="rounded-lg border border-border p-3 bg-[var(--card)] grid gap-1.5">
            <div className="flex items-center justify-between">
              <strong>Impact summary</strong>
              <StatusBadge status={isDelete ? (impact.can_delete ? "ELIGIBLE" : "BLOCKED") : targetStatus} />
            </div>
            {typeof impact.upcoming_lessons === "number" ? (
              <div>Upcoming confirmed lessons: <strong>{impact.upcoming_lessons}</strong></div>
            ) : null}
            {typeof impact.historical_lessons === "number" ? (
              <div>Historical lessons (preserved): <strong>{impact.historical_lessons}</strong></div>
            ) : null}
            {typeof impact.active_enrollments === "number" ? (
              <div>Active enrollments: <strong>{impact.active_enrollments}</strong></div>
            ) : null}
            {typeof impact.outstanding_paise === "number" && impact.outstanding_paise > 0 ? (
              <div>Outstanding invoices (preserved): <strong>₹{(impact.outstanding_paise / 100).toLocaleString("en-IN")}</strong></div>
            ) : null}
            {typeof impact.active_restrictions === "number" && impact.active_restrictions > 0 ? (
              <div className="text-amber-500">Active safety restrictions: <strong>{impact.active_restrictions}</strong></div>
            ) : null}
            {isDelete && !impact.can_delete ? (
              <div className="text-rose-400">
                Permanent deletion blocked: {impact.blockers.join(", ")}.
              </div>
            ) : null}
          </div>
        ) : null}

        {showLessonResolution && (impact?.upcoming_lessons ?? 0) > 0 ? (
          <div className="grid gap-2 rounded-lg border border-border p-3">
            <strong>Resolve {impact?.upcoming_lessons} upcoming lesson(s)</strong>
            <select
              value={lessonAction}
              onChange={(e) => setLessonAction(e.target.value as typeof lessonAction)}
              required
            >
              <option value="none">Select how to handle upcoming lessons...</option>
              <option value="cancel">Cancel upcoming lessons &amp; restore entitlements</option>
              {replacementOptions.length > 0 ? (
                <option value="reassign">Reassign upcoming lessons to another active resource</option>
              ) : null}
            </select>
            {lessonAction === "reassign" ? (
              <select value={reassignToId} onChange={(e) => setReassignToId(e.target.value)} required>
                <option value="">{replacementLabel}...</option>
                {replacementOptions.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            ) : null}
          </div>
        ) : null}

        {!isDelete ? (
          <>
            <label className="grid gap-1">
              Reason (required)
              <input
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                minLength={3}
                required
                placeholder="Documented reason for status change..."
              />
            </label>
            <label className="grid gap-1">
              Notes (optional)
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Additional operational notes..."
              />
            </label>
          </>
        ) : null}

        {showDisposalFields && targetStatus === "disposed" ? (
          <div className="grid grid-cols-2 gap-2">
            <label className="grid gap-1">
              Disposal / sale date
              <input type="date" value={disposalDate} onChange={(e) => setDisposalDate(e.target.value)} />
            </label>
            <label className="grid gap-1">
              Disposal notes
              <input value={disposalNotes} onChange={(e) => setDisposalNotes(e.target.value)} placeholder="Buyer / auction ref" />
            </label>
          </div>
        ) : null}

        {showRevokeMembership ? (
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={revokeMembership}
              onChange={(e) => setRevokeMembership(e.target.checked)}
            />
            Also revoke/suspend school login access (other schools remain unaffected)
          </label>
        ) : null}

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary text-xs" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className={isDelete ? "btn-secondary text-xs text-rose-400" : "btn-primary text-xs"}
            disabled={busy || (isDelete && !impact?.can_delete)}
          >
            {busy ? "Processing..." : isDelete ? "Delete permanently" : "Confirm"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
