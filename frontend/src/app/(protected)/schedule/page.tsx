"use client";
import { useCallback, useEffect, useState } from "react";
import { CalendarCheck, ChevronLeft, ChevronRight, Play, Plus, RefreshCw, Sparkles, XCircle } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Dialog } from "../../../components/ui/Dialog";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type LessonItem = {
  id: string;
  lesson_code: string;
  activity_type: string;
  booking_source: string;
  status: string;
  planned_start_at: string;
  planned_end_at: string;
  learner_id: string;
  learner_name: string | null;
  instructor_id: string | null;
  instructor_name: string | null;
  vehicle_id: string | null;
  vehicle_label: string | null;
  pickup_label: string | null;
  cancellation_hours_snapshot: number;
  locked: boolean;
};

type SlotOption = {
  start_at: string;
  end_at: string;
  instructor_id: string | null;
  vehicle_id: string | null;
  pickup_feasible: boolean;
};

type RecoveryCase = {
  id: string;
  trigger_type: string;
  trigger_resource_type: string;
  affected_lesson_id: string;
  status: string;
  proposed_start_at: string | null;
  resolution_note: string | null;
};

type ProposalItem = {
  id: string;
  target_date: string;
  status: string;
  proposed_summary: {
    served_count?: number;
    deadhead_km?: number;
    idle_minutes?: number;
    solver_ms?: number;
  };
  changes: Array<{
    lesson_code: string;
    old_start_at: string;
    new_start_at: string;
  }>;
};

export default function SchedulePage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const roles = new Set(school?.roles ?? []);
  const perms = new Set(school?.permissions ?? []);
  const isStaff = roles.has("owner") || roles.has("admin") || roles.has("office");
  const isInstructor = roles.has("instructor") && !isStaff;

  const [tab, setTab] = useState<"calendar" | "agenda" | "recovery" | "analytics">("calendar");
  const agendaTable = useServerTable<LessonItem>({
    endpoint: school ? `/schools/${school.id}/lessons/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "planned_start_at",
    defaultSortDir: "desc",
    initialFilters: { status: "all", activity_type: "all" },
    enabled: tab === "agenda",
  });
  const [targetDate, setTargetDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [dateFilterMode, setDateFilterMode] = useState<"day" | "all">("all");
  const [lessons, setLessons] = useState<LessonItem[]>([]);
  const [recoveryCases, setRecoveryCases] = useState<RecoveryCase[]>([]);
  const [proposals, setProposals] = useState<ProposalItem[]>([]);
  const [analytics, setAnalytics] = useState<Record<string, number> | null>(null);

  const [learners, setLearners] = useState<Array<{ id: string; name: string; gender?: string }>>([]);
  const [selectedLearnerId, setSelectedLearnerId] = useState<string>("");
  const [enrollments, setEnrollments] = useState<Array<{ id: string; enrollment_code: string; course_name: string; status: string }>>([]);
  const [selectedEnrollmentId, setSelectedEnrollmentId] = useState<string>("");

  const [showBook, setShowBook] = useState(false);
  const [womanOnlyFilter, setWomanOnlyFilter] = useState(false);
  const [acceptException, setAcceptException] = useState(false);
  const [slots, setSlots] = useState<SlotOption[]>([]);
  const [cancelTarget, setCancelTarget] = useState<{ lesson: LessonItem; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const lRes = await api<{ items: LessonItem[] }>(`/schools/${school.id}/lessons`);
      setLessons(lRes.items);
      if (isStaff) {
        const [rc, pr, an, lr] = await Promise.all([
          api<{ items: RecoveryCase[] }>(`/schools/${school.id}/scheduling/recovery-cases`),
          api<{ items: ProposalItem[] }>(`/schools/${school.id}/scheduling/proposals`),
          api<Record<string, number>>(`/schools/${school.id}/scheduling/analytics`),
          api<{ items: Array<{ id: string; name: string }> }>(`/schools/${school.id}/learners/paged?page=1&page_size=50`),
        ]);
        setRecoveryCases(rc.items);
        setProposals(pr.items);
        setAnalytics(an);
        setLearners(lr.items);
        if (lr.items.length > 0 && !selectedLearnerId) setSelectedLearnerId(lr.items[0].id);
      } else if (roles.has("student") || roles.has("parent")) {
        const lr = await api<{ items: Array<{ id: string; name: string }> }>(`/schools/${school.id}/learners/paged?page=1&page_size=50`);
        setLearners(lr.items);
        if (lr.items.length > 0 && !selectedLearnerId) setSelectedLearnerId(lr.items[0].id);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, isStaff]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  useEffect(() => {
    if (!school || !selectedLearnerId) return;
    let alive = true;
    api<{ items: Array<{ id: string; enrollment_code: string; course_name: string; status: string }> }>(
      `/schools/${school.id}/enrollments?learner_id=${selectedLearnerId}`,
    )
      .then((res) => {
        if (!alive) return;
        const active = res.items.filter((e) => e.status === "ACTIVE");
        setEnrollments(active);
        setSelectedEnrollmentId(active[0]?.id ?? "");
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [school, selectedLearnerId]);

  if (!school) return null;

  async function findSlots() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const qs = new URLSearchParams({
        target_date: targetDate,
        activity_type: "practical_driving",
        duration_minutes: "45",
      });
      if (selectedLearnerId) qs.set("learner_id", selectedLearnerId);
      if (selectedEnrollmentId) qs.set("enrollment_id", selectedEnrollmentId);
      if (womanOnlyFilter) qs.set("woman_only", "true");
      const res = await api<{ slots: SlotOption[] }>(
        `/schools/${school.id}/scheduling/availability?${qs.toString()}`,
      );
      setSlots(res.slots);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmSlot(slot: SlotOption) {
    if (!school || !selectedLearnerId) return;
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await api(`/schools/${school.id}/lessons`, {
        learner_id: selectedLearnerId,
        enrollment_id: selectedEnrollmentId || null,
        activity_type: "practical_driving",
        planned_start_at: slot.start_at,
        duration_minutes: 45,
        instructor_id: slot.instructor_id,
        vehicle_id: slot.vehicle_id,
        accept_preference_exception: acceptException,
      });
      setShowBook(false);
      setFeedback("Lesson booked and resources reserved.");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openCancel(lesson: LessonItem) {
    if (!school) return;
    try {
      const prev = await api<{ message: string }>(
        `/schools/${school.id}/lessons/${lesson.id}/cancel-preview`,
      );
      setCancelTarget({ lesson, message: prev.message });
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function confirmCancel() {
    if (!school || !cancelTarget) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/lessons/${cancelTarget.lesson.id}/cancel`, {
        cancelled_by_category: isStaff ? "school" : "learner",
        reason: isStaff ? "Cancelled by school staff" : "Cancelled by learner",
      });
      setCancelTarget(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function execAction(lessonId: string, action: "start" | "complete" | "no-show" | "delay") {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/lessons/${lessonId}/${action}`,
        action === "start" ? {} : { notes: `Recorded via ${action}`, delay_minutes: action === "delay" ? 15 : undefined },
      );
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function processRecovery() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ recovered: number; proposals: number; escalated: number }>(
        `/schools/${school.id}/scheduling/recovery-cases/process`,
        {},
      );
      setFeedback(`Recovery processed: ${res.recovered} recovered, ${res.proposals} proposed, ${res.escalated} escalated.`);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function generateProposal() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/scheduling/proposals`, {
        target_date: targetDate,
        time_limit_ms: 1500,
      });
      setTab("recovery");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function applyProposal(proposalId: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/scheduling/proposals/${proposalId}/apply`, {});
      setFeedback("Optimization proposal applied atomically.");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <CalendarCheck size={22} /> Schedule
          </h1>
          <p className="text-sm text-muted mt-0.5">
            {isInstructor
              ? "Your assigned daily lessons and pick-up details."
              : isStaff
                ? "Manage lesson bookings, daily schedule, and recovery."
                : "Book available lesson slots and manage upcoming sessions."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isStaff && perms.has("scheduling.optimize") && (
            <button type="button" className="btn-secondary inline-flex items-center gap-1.5" disabled={busy} onClick={() => void generateProposal()}>
              <Sparkles size={15} /> Optimize day
            </button>
          )}
          {(perms.has("scheduling.book.staff") || perms.has("scheduling.book.self")) && (
            <button
              type="button"
              className="btn-primary inline-flex items-center gap-1.5"
              onClick={() => {
                setShowBook(true);
                void findSlots();
              }}
            >
              <Plus size={15} /> Book lesson
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}
      {feedback && <div className="panel text-sm border-[var(--primary)]/40">{feedback}</div>}

      {isStaff && (
        <div className="flex gap-2 border-b border-[var(--border)] pb-2">
          <button type="button" className={tab === "calendar" ? "tab tab-active" : "tab"} onClick={() => setTab("calendar")}>
            Calendar ({lessons.length})
          </button>
          <button type="button" className={tab === "agenda" ? "tab tab-active" : "tab"} onClick={() => setTab("agenda")}>
            Agenda ({agendaTable.total})
          </button>
          <button type="button" className={tab === "recovery" ? "tab tab-active" : "tab"} onClick={() => setTab("recovery")}>
            Recovery &amp; Proposals ({recoveryCases.length})
          </button>
          <button type="button" className={tab === "analytics" ? "tab tab-active" : "tab"} onClick={() => setTab("analytics")}>
            Analytics
          </button>
        </div>
      )}

      {tab === "agenda" && (
        <DataTable
          rows={agendaTable.rows}
          rowKey={(r) => r.id}
          total={agendaTable.total}
          page={agendaTable.page}
          pageSize={agendaTable.pageSize}
          onPageChange={agendaTable.setPage}
          onPageSizeChange={agendaTable.setPageSize}
          search={agendaTable.searchInput}
          onSearchChange={agendaTable.setSearchInput}
          searchPlaceholder="Search lesson code…"
          sortBy={agendaTable.sortBy}
          sortDir={agendaTable.sortDir}
          onSort={agendaTable.toggleSort}
          loading={agendaTable.loading}
          error={agendaTable.error}
          onRetry={agendaTable.refresh}
          onRefresh={agendaTable.refresh}
          filters={
            <select
              aria-label="Lesson status"
              value={agendaTable.filters.status ?? "all"}
              onChange={(e) => agendaTable.setFilter("status", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All statuses</option>
              <option value="CONFIRMED">Confirmed</option>
              <option value="IN_PROGRESS">In progress</option>
              <option value="COMPLETED">Completed</option>
              <option value="CANCELLED">Cancelled</option>
              <option value="DISRUPTED">Disrupted</option>
            </select>
          }
          columns={[
            {
              key: "code",
              header: "Lesson",
              sortKey: "lesson_code",
              hideable: false,
              cell: (r) => (
                <div>
                  <div className="font-medium">{r.lesson_code}</div>
                  <div className="text-xs text-muted">{r.activity_type.replaceAll("_", " ")}</div>
                </div>
              ),
            },
            {
              key: "time",
              header: "Scheduled time",
              sortKey: "planned_start_at",
              cell: (r) => (
                <span className="text-xs">
                  {new Date(r.planned_start_at).toLocaleString()}
                </span>
              ),
            },
            {
              key: "learner",
              header: "Learner",
              cell: (r) => r.learner_name || r.learner_id,
            },
            {
              key: "instructor",
              header: "Instructor",
              cell: (r) => r.instructor_name || "Unassigned",
            },
            {
              key: "vehicle",
              header: "Vehicle",
              cell: (r) => r.vehicle_label || "N/A",
            },
            {
              key: "status",
              header: "Status",
              sortKey: "status",
              cell: (r) => <StatusBadge status={r.status} />,
            },
          ]}
        />
      )}

      {tab === "calendar" && (
        <div className="grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-[var(--card)] px-3.5 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className={dateFilterMode === "all" ? "tab tab-active" : "tab"}
                onClick={() => setDateFilterMode("all")}
              >
                All upcoming ({lessons.length})
              </button>
              <button
                type="button"
                className={dateFilterMode === "day" ? "tab tab-active" : "tab"}
                onClick={() => setDateFilterMode("day")}
              >
                By date
              </button>
              {dateFilterMode === "day" && (
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label="Previous day"
                    className="btn-quiet"
                    onClick={() => {
                      const d = new Date(targetDate + "T00:00:00Z");
                      d.setUTCDate(d.getUTCDate() - 1);
                      setTargetDate(d.toISOString().slice(0, 10));
                    }}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <input
                    type="date"
                    value={targetDate}
                    onChange={(e) => setTargetDate(e.target.value)}
                    className="min-h-9 py-1 px-2.5 text-sm w-auto"
                  />
                  <button
                    type="button"
                    aria-label="Next day"
                    className="btn-quiet"
                    onClick={() => {
                      const d = new Date(targetDate + "T00:00:00Z");
                      d.setUTCDate(d.getUTCDate() + 1);
                      setTargetDate(d.toISOString().slice(0, 10));
                    }}
                  >
                    <ChevronRight size={16} />
                  </button>
                  <button
                    type="button"
                    className="btn-quiet text-xs"
                    onClick={() => setTargetDate(new Date().toISOString().slice(0, 10))}
                  >
                    Today
                  </button>
                </div>
              )}
            </div>
          </div>

          {lessons
            .filter((l) =>
              dateFilterMode === "all"
                ? true
                : l.planned_start_at.slice(0, 10) === targetDate,
            )
            .map((l) => (
            <div key={l.id} className="panel flex flex-wrap items-center justify-between gap-3">
              <div className="grid gap-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{l.lesson_code}</span>
                  <StatusBadge status={l.status} />
                  <span className="text-xs text-muted">{l.activity_type.replaceAll("_", " ")}</span>
                </div>
                <div className="text-sm">
                  {new Date(l.planned_start_at).toLocaleString()} – {new Date(l.planned_end_at).toLocaleTimeString()}
                </div>
                <div className="text-xs text-muted">
                  Learner: {l.learner_name || l.learner_id} · Instructor: {l.instructor_name || "Unassigned"} · Vehicle: {l.vehicle_label || "N/A"}
                  {l.pickup_label ? ` · Pickup: ${l.pickup_label}` : ""}
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {perms.has("scheduling.execute") && ["CONFIRMED", "CHECK_IN_PENDING"].includes(l.status) && (
                  <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1" disabled={busy} onClick={() => void execAction(l.id, "start")}>
                    <Play size={13} /> Start
                  </button>
                )}
                {perms.has("scheduling.execute") && ["IN_PROGRESS", "CONFIRMED"].includes(l.status) && (
                  <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void execAction(l.id, "complete")}>
                    Complete
                  </button>
                )}
                {perms.has("scheduling.execute") && l.status === "IN_PROGRESS" && (
                  <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void execAction(l.id, "delay")}>
                    +15m Delay
                  </button>
                )}
                {["REQUESTED", "CONFIRMED", "DISRUPTED", "RESCHEDULING_REQUIRED"].includes(l.status) && (
                  <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1" disabled={busy} onClick={() => void openCancel(l)}>
                    <XCircle size={13} /> Cancel
                  </button>
                )}
              </div>
            </div>
          ))}
          {lessons.length === 0 && (
            <div className="panel text-sm text-muted">No scheduled lessons found.</div>
          )}
        </div>
      )}

      {tab === "recovery" && isStaff && (
        <div className="grid gap-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Operational Recovery Cases</h2>
            <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1" disabled={busy} onClick={() => void processRecovery()}>
              <RefreshCw size={13} /> Process pending
            </button>
          </div>
          {recoveryCases.map((rc) => (
            <div key={rc.id} className="panel flex flex-wrap items-center justify-between gap-2 text-sm">
              <div>
                <div className="font-medium">
                  {rc.trigger_type.replaceAll("_", " ")} · <span className="badge">{rc.status}</span>
                </div>
                <div className="text-xs text-muted mt-0.5">{rc.resolution_note}</div>
              </div>
              {rc.status === "PROPOSAL_READY" && (
                <button
                  type="button"
                  className="btn-primary text-xs"
                  disabled={busy}
                  onClick={() => void api(`/schools/${school.id}/scheduling/recovery-cases/${rc.id}/approve`, {}).then(() => load())}
                >
                  Approve proposed time
                </button>
              )}
            </div>
          ))}

          <h2 className="text-base font-semibold pt-2">Optimization Proposals</h2>
          {proposals.map((p) => (
            <div key={p.id} className="panel flex flex-wrap items-center justify-between gap-2 text-sm">
              <div>
                <div className="font-medium">
                  {p.target_date} · <span className="badge">{p.status}</span>
                </div>
                <div className="text-xs text-muted mt-0.5">
                  Changes: {p.changes.length} · Deadhead: {p.proposed_summary.deadhead_km ?? 0} km · Solver: {p.proposed_summary.solver_ms ?? 0} ms
                </div>
              </div>
              {p.status === "DRAFT" && (
                <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void applyProposal(p.id)}>
                  Apply proposal
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === "analytics" && analytics && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="panel py-3">
            <div className="text-xs text-muted">Total lessons</div>
            <div className="text-xl font-semibold">{analytics.total_lessons}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Completed</div>
            <div className="text-xl font-semibold">{analytics.completed_lessons}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Instructor utilization</div>
            <div className="text-xl font-semibold">{analytics.instructor_utilization_pct}%</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Recovery rate</div>
            <div className="text-xl font-semibold">{analytics.recovery_rate_pct}%</div>
          </div>
        </div>
      )}

      <Drawer open={showBook} onClose={() => setShowBook(false)} title="Book lesson">
        <div className="grid gap-3">
          {learners.length > 0 && (
            <label className="grid gap-1 text-sm">
              <span>Learner</span>
              <select value={selectedLearnerId} onChange={(e) => setSelectedLearnerId(e.target.value)}>
                {learners.map((lr) => (
                  <option key={lr.id} value={lr.id}>{lr.name}</option>
                ))}
              </select>
            </label>
          )}
          {enrollments.length > 0 && (
            <label className="grid gap-1 text-sm">
              <span>Active enrollment</span>
              <select value={selectedEnrollmentId} onChange={(e) => setSelectedEnrollmentId(e.target.value)}>
                {enrollments.map((en) => (
                  <option key={en.id} value={en.id}>
                    {en.enrollment_code} · {en.course_name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="flex flex-wrap gap-3 text-xs">
            {learners.find((lr) => lr.id === selectedLearnerId)?.gender === "woman" && (
              <label className="inline-flex items-center gap-2 font-normal">
                <input
                  type="checkbox"
                  checked={womanOnlyFilter}
                  onChange={(e) => setWomanOnlyFilter(e.target.checked)}
                />
                <span>Woman instructor only</span>
              </label>
            )}
            <label className="inline-flex items-center gap-2 font-normal">
              <input
                type="checkbox"
                checked={acceptException}
                onChange={(e) => setAcceptException(e.target.checked)}
              />
              <span>Allow alternative if flexible preference unavailable</span>
            </label>
          </div>
          <div className="flex gap-2 items-end">
            <label className="grid gap-1 text-sm flex-1">
              <span>Date</span>
              <input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </label>
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void findSlots()}>
              Check slots
            </button>
          </div>
          <div className="grid gap-2 max-h-72 overflow-y-auto pt-2">
            {slots.map((s) => (
              <div key={s.start_at} className="flex items-center justify-between text-xs p-2.5 rounded border border-[var(--border)]">
                <span>
                  {new Date(s.start_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} –{" "}
                  {new Date(s.end_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </span>
                <button type="button" className="btn-primary text-xs px-2.5 py-1" disabled={busy} onClick={() => void confirmSlot(s)}>
                  Book
                </button>
              </div>
            ))}
            {slots.length === 0 && <p className="text-xs text-muted">No available slots found for this date.</p>}
          </div>
        </div>
      </Drawer>

      <Dialog
        open={Boolean(cancelTarget)}
        onClose={() => setCancelTarget(null)}
        title="Confirm lesson cancellation"
        description={cancelTarget?.message}
      >
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary text-xs" onClick={() => setCancelTarget(null)}>
            Keep lesson
          </button>
          <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void confirmCancel()}>
            Confirm cancel
          </button>
        </div>
      </Dialog>
    </div>
  );
}
