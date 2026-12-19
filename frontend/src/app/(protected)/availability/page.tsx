"use client";
import { useCallback, useEffect, useState } from "react";
import { CalendarClock, Check, Plus, X } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

type InstructorItem = {
  id: string;
  name: string;
  engagement_status: string;
  gender: string | null;
  licence_review_status: string;
  vehicle_categories: string[];
};

type AvailabilityData = {
  qualifications: Array<{
    id: string;
    qualification_code: string;
    vehicle_category: string;
    valid_upto: string | null;
    review_status: string;
  }>;
  shifts: Array<{
    id: string;
    day_of_week: number;
    start_time: string;
    end_time: string;
    shift_label: string | null;
  }>;
  exceptions: Array<{
    id: string;
    kind: string;
    start_at: string;
    end_at: string;
    reason: string | null;
    approval_status: string;
  }>;
};

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function AvailabilityPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const canManage = school?.permissions.includes("availability.manage");

  const [instructors, setInstructors] = useState<InstructorItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [avail, setAvail] = useState<AvailabilityData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadInstructors = useCallback(async () => {
    if (!school) return;
    try {
      const list = await api<InstructorItem[]>(`/schools/${school.id}/instructors`);
      setInstructors(list);
      if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].id);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, selectedId]);

  const loadAvailability = useCallback(async () => {
    if (!school || !selectedId) return;
    setError("");
    try {
      const res = await api<AvailabilityData>(
        `/schools/${school.id}/instructors/${selectedId}/availability`,
      );
      setAvail(res);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, selectedId]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadInstructors();
    }, 0);
    return () => clearTimeout(t);
  }, [loadInstructors]);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadAvailability();
    }, 0);
    return () => clearTimeout(t);
  }, [loadAvailability]);

  async function addShift(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !selectedId || !avail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const nextShifts = [
      ...avail.shifts.map((s) => ({
        day_of_week: s.day_of_week,
        start_time: s.start_time,
        end_time: s.end_time,
        shift_label: s.shift_label,
      })),
      {
        day_of_week: Number(fd.get("day_of_week") || 0),
        start_time: String(fd.get("start_time") || "06:00"),
        end_time: String(fd.get("end_time") || "10:00"),
        shift_label: String(fd.get("shift_label") || "") || null,
      },
    ];
    try {
      await api(`/schools/${school.id}/instructors/${selectedId}/shifts`, { shifts: nextShifts }, "PUT");
      await loadAvailability();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function removeShift(shiftId: string) {
    if (!school || !selectedId || !avail) return;
    setBusy(true);
    const nextShifts = avail.shifts
      .filter((s) => s.id !== shiftId)
      .map((s) => ({
        day_of_week: s.day_of_week,
        start_time: s.start_time,
        end_time: s.end_time,
        shift_label: s.shift_label,
      }));
    try {
      await api(`/schools/${school.id}/instructors/${selectedId}/shifts`, { shifts: nextShifts }, "PUT");
      await loadAvailability();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reportLeave(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !selectedId) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const d = String(fd.get("date") || "");
    try {
      await api(`/schools/${school.id}/instructors/${selectedId}/exceptions`, {
        kind: String(fd.get("kind") || "planned_leave"),
        start_at: `${d}T00:00:00Z`,
        end_at: `${d}T23:59:59Z`,
        reason: String(fd.get("reason") || "") || null,
      });
      await loadAvailability();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reviewException(exId: string, approvalStatus: "APPROVED" | "REJECTED") {
    if (!school) return;
    setBusy(true);
    try {
      await api(`/schools/${school.id}/instructors/exceptions/${exId}/review`, {
        approval_status: approvalStatus,
      });
      await loadAvailability();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <CalendarClock size={22} /> Instructor availability
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Recurring shifts, qualifications, and leave exceptions in {school.timezone}.
          </p>
        </div>
        <select
          value={selectedId}
          onChange={(e) => setSelectedId(e.target.value)}
          className="w-auto min-w-[220px]"
          aria-label="Select instructor"
        >
          {instructors.map((inst) => (
            <option key={inst.id} value={inst.id}>
              {inst.name} ({inst.engagement_status})
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {avail && (
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="panel grid gap-3 content-start">
            <h2 className="text-base font-semibold">Recurring weekly shifts</h2>
            <div className="grid gap-1.5">
              {avail.shifts.map((s) => (
                <div key={s.id} className="flex items-center justify-between text-sm py-1.5 border-b border-[var(--border)] last:border-0">
                  <div>
                    <span className="font-medium">{DAYS[s.day_of_week]}</span> · {s.start_time}–{s.end_time}
                    {s.shift_label && <span className="text-xs text-muted"> ({s.shift_label})</span>}
                  </div>
                  {canManage && (
                    <button type="button" className="btn-secondary text-xs px-2 py-0.5" onClick={() => void removeShift(s.id)}>
                      Remove
                    </button>
                  )}
                </div>
              ))}
              {avail.shifts.length === 0 && <p className="text-xs text-muted">No shifts configured.</p>}
            </div>

            {canManage && (
              <form onSubmit={addShift} className="grid grid-cols-4 gap-2 pt-2 border-t border-[var(--border)]">
                <select name="day_of_week" defaultValue="0">
                  {DAYS.map((d, i) => (
                    <option key={d} value={i}>{d}</option>
                  ))}
                </select>
                <input name="start_time" type="time" defaultValue="06:00" required />
                <input name="end_time" type="time" defaultValue="10:00" required />
                <button type="submit" className="btn-primary text-xs inline-flex items-center justify-center gap-1" disabled={busy}>
                  <Plus size={14} /> Add
                </button>
              </form>
            )}
          </section>

          <section className="panel grid gap-3 content-start">
            <h2 className="text-base font-semibold">Leave & exceptions</h2>
            <div className="grid gap-2">
              {avail.exceptions.map((ex) => (
                <div key={ex.id} className="flex items-center justify-between gap-2 text-xs p-2.5 rounded border border-[var(--border)]">
                  <div>
                    <div className="font-medium">
                      {ex.kind.replaceAll("_", " ")} · <span className="badge">{ex.approval_status}</span>
                    </div>
                    <div className="text-muted mt-0.5">
                      {ex.start_at.slice(0, 10)} {ex.reason ? `· ${ex.reason}` : ""}
                    </div>
                  </div>
                  {canManage && ex.approval_status === "PENDING" && (
                    <div className="flex gap-1">
                      <button type="button" className="btn-secondary p-1" title="Approve" onClick={() => void reviewException(ex.id, "APPROVED")}>
                        <Check size={14} />
                      </button>
                      <button type="button" className="btn-secondary p-1" title="Reject" onClick={() => void reviewException(ex.id, "REJECTED")}>
                        <X size={14} />
                      </button>
                    </div>
                  )}
                </div>
              ))}
              {avail.exceptions.length === 0 && <p className="text-xs text-muted">No leave or exceptions recorded.</p>}
            </div>

            <form onSubmit={reportLeave} className="grid gap-2 pt-2 border-t border-[var(--border)]">
              <div className="grid grid-cols-2 gap-2">
                <select name="kind" defaultValue="planned_leave">
                  <option value="planned_leave">Planned leave</option>
                  <option value="sick_leave">Sick leave</option>
                  <option value="emergency_absence">Emergency absence</option>
                  <option value="custom_available">Custom availability</option>
                </select>
                <input name="date" type="date" required />
              </div>
              <input name="reason" placeholder="Reason..." />
              <button type="submit" className="btn-secondary text-xs w-fit" disabled={busy}>
                Submit exception
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
