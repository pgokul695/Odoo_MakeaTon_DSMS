"use client";
import { useCallback, useEffect, useState } from "react";
import { CalendarClock, Check, Copy, Plus, X } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { SearchableSelect } from "../../../components/ui/SearchableSelect";
import { StatusBadge } from "../../../components/ui/StatusBadge";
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

  async function copyMondayToWeekdays() {
    if (!school || !selectedId || !avail) return;
    const monShifts = avail.shifts.filter((s) => s.day_of_week === 0);
    if (monShifts.length === 0) return;
    setBusy(true);
    setError("");
    try {
      const weekendOrMon = avail.shifts.filter((s) => s.day_of_week === 0 || s.day_of_week >= 5);
      const copied = [];
      for (const dow of [1, 2, 3, 4]) {
        for (const ms of monShifts) {
          copied.push({
            day_of_week: dow,
            start_time: ms.start_time,
            end_time: ms.end_time,
            shift_label: ms.shift_label,
          });
        }
      }
      const nextShifts = [
        ...weekendOrMon.map((s) => ({
          day_of_week: s.day_of_week,
          start_time: s.start_time,
          end_time: s.end_time,
          shift_label: s.shift_label,
        })),
        ...copied,
      ];
      await api(`/schools/${school.id}/instructors/${selectedId}/shifts`, { shifts: nextShifts });
      await loadAvailability();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function applyPresetToWeekdays(start: string, end: string, label: string) {
    if (!school || !selectedId || !avail) return;
    setBusy(true);
    setError("");
    try {
      const existing = avail.shifts.map((s) => ({
        day_of_week: s.day_of_week,
        start_time: s.start_time,
        end_time: s.end_time,
        shift_label: s.shift_label,
      }));
      for (const dow of [0, 1, 2, 3, 4, 5]) {
        existing.push({
          day_of_week: dow,
          start_time: start,
          end_time: end,
          shift_label: label,
        });
      }
      await api(`/schools/${school.id}/instructors/${selectedId}/shifts`, { shifts: existing });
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
        <div className="min-w-[260px]">
          <SearchableSelect
            label="Instructor"
            options={instructors.map((inst) => ({
              id: inst.id,
              label: inst.name,
              subtitle: `${inst.engagement_status} · ${inst.vehicle_categories.join(", ") || "All categories"}`,
            }))}
            value={selectedId}
            onChange={setSelectedId}
            placeholder="Select instructor…"
            searchPlaceholder="Search instructor…"
          />
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {avail && (
        <div className="grid gap-5">
          <section className="panel grid gap-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">Weekly schedule</h2>
              {canManage && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    className="btn-secondary text-xs"
                    onClick={() => void applyPresetToWeekdays("06:00", "10:00", "Morning")}
                  >
                    + Morning (Mon–Sat)
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    className="btn-secondary text-xs"
                    onClick={() => void applyPresetToWeekdays("16:00", "20:00", "Evening")}
                  >
                    + Evening (Mon–Sat)
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    className="btn-quiet text-xs"
                    onClick={() => void copyMondayToWeekdays()}
                  >
                    <Copy size={13} /> Copy Mon to Tue–Fri
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2.5">
              {DAYS.map((dayName, idx) => {
                const dayShifts = avail.shifts.filter((s) => s.day_of_week === idx);
                return (
                  <div
                    key={dayName}
                    className="rounded-xl border border-border bg-[var(--card-elevated)] p-3 grid gap-2 content-start min-h-28"
                  >
                    <div className="flex items-center justify-between border-b border-border pb-1.5">
                      <span className="text-xs font-bold uppercase tracking-wider">{dayName}</span>
                      {dayShifts.length === 0 && (
                        <StatusBadge status="INACTIVE" label="Off" />
                      )}
                    </div>
                    {dayShifts.map((s) => (
                      <div
                        key={s.id}
                        className="rounded-lg border border-border bg-[var(--card)] p-2 text-xs grid gap-1"
                      >
                        <div className="font-semibold">
                          {s.start_time}–{s.end_time}
                        </div>
                        {s.shift_label && (
                          <div className="text-muted truncate">{s.shift_label}</div>
                        )}
                        {canManage && (
                          <button
                            type="button"
                            className="text-left text-[11px] text-danger hover:underline"
                            onClick={() => void removeShift(s.id)}
                          >
                            Remove
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                );
              })}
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
