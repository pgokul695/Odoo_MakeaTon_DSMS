"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { EChart } from "../../../components/reports/EChart";
import { Dialog } from "../../../components/ui/Dialog";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";

type Bay = {
  id: string;
  code: string;
  name: string;
  vehicle_category: string;
  branch_id: string | null;
  status: "ACTIVE" | "MAINTENANCE" | "INACTIVE";
  notes: string | null;
};

type SessionRow = {
  id: string;
  bay_id: string;
  bay_name: string | null;
  bay_code: string | null;
  learner_id: string;
  learner_name: string | null;
  instructor_id: string | null;
  instructor_name: string | null;
  scheduled_start: string;
  scheduled_end: string;
  status: string;
  competency_score: number | null;
  notes: string | null;
};

type SimAnalytics = {
  total_bays: number;
  active_bays: number;
  maintenance_bays: number;
  total_sessions: number;
  scheduled_sessions: number;
  completed_sessions: number;
  cancelled_sessions: number;
  avg_competency_score: number | null;
  bays: Array<{
    bay_id: string;
    code: string;
    name: string;
    status: string;
    completed_sessions: number;
    scheduled_sessions: number;
    cancelled_sessions: number;
    total_sessions: number;
  }>;
};

type LearnerOption = { member_id: string; name: string };
type InstructorOption = { member_id: string; name: string };

export default function SimulatorsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = Boolean(school?.enabled_extensions.includes("simulator"));
  const selectedBranchId = workspace?.workspace_preferences.selected_branch_id ?? null;
  const seqRef = useRef(0);
  const lastBranchRef = useRef<string | null>(selectedBranchId);

  const [bays, setBays] = useState<Bay[]>([]);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [sessionsTotal, setSessionsTotal] = useState(0);
  const [sessionPage, setSessionPage] = useState(1);

  useEffect(() => {
    if (lastBranchRef.current !== selectedBranchId) {
      lastBranchRef.current = selectedBranchId;
      setSessionPage(1);
    }
  }, [selectedBranchId]);
  const [statusFilter, setStatusFilter] = useState("");
  const [analytics, setAnalytics] = useState<SimAnalytics | null>(null);
  const [learners, setLearners] = useState<LearnerOption[]>([]);
  const [instructors, setInstructors] = useState<InstructorOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Add Bay dialog
  const [showBayDlg, setShowBayDlg] = useState(false);
  const [bayCode, setBayCode] = useState("");
  const [bayName, setBayName] = useState("");
  const [bayCat, setBayCat] = useState("car");

  // Book Session dialog
  const [showBookDlg, setShowBookDlg] = useState(false);
  const [bookBayId, setBookBayId] = useState("");
  const [bookLearnerId, setBookLearnerId] = useState("");
  const [bookInstructorId, setBookInstructorId] = useState("");
  const [bookDate, setBookDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
  });
  const [bookStart, setBookStart] = useState("10:00");
  const [bookEnd, setBookEnd] = useState("11:00");
  const [bookNotes, setBookNotes] = useState("");

  // Complete & Assess dialog
  const [assessSession, setAssessSession] = useState<SessionRow | null>(null);
  const [assessScore, setAssessScore] = useState("85");
  const [assessNotes, setAssessNotes] = useState("");

  const load = useCallback(async () => {
    if (!school || !enabled) {
      setLoading(false);
      return;
    }
    const seq = ++seqRef.current;
    setLoading(true);
    setError("");
    try {
      const bq = selectedBranchId ? `?branch_id=${selectedBranchId}` : "";
      const sParams = new URLSearchParams({
        page: String(sessionPage),
        page_size: "20",
      });
      if (statusFilter) sParams.set("status", statusFilter);
      if (selectedBranchId) sParams.set("branch_id", selectedBranchId);

      const [b, s, a, lRes, iRes] = await Promise.all([
        api<{ items: Bay[] }>(`/schools/${school.id}/simulators/bays${bq}`),
        api<{ items: SessionRow[]; total: number }>(
          `/schools/${school.id}/simulators/sessions?${sParams.toString()}`,
        ),
        api<SimAnalytics>(`/schools/${school.id}/simulators/analytics${bq}`),
        api<{ items: LearnerOption[] }>(`/schools/${school.id}/learners/paged?page_size=100`),
        api<{ items: InstructorOption[] }>(`/schools/${school.id}/instructors/paged?page_size=100`),
      ]);
      if (seq !== seqRef.current) return;
      setBays(b.items);
      setSessions(s.items);
      setSessionsTotal(s.total);
      setAnalytics(a);
      setLearners(lRes.items);
      setInstructors(iRes.items);
    } catch (e) {
      if (seq === seqRef.current) setError((e as Error).message);
    } finally {
      if (seq === seqRef.current) setLoading(false);
    }
  }, [school, enabled, selectedBranchId, sessionPage, statusFilter]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  const chartOption = useMemo(() => {
    if (!analytics || analytics.bays.length === 0) return null;
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: ["Completed", "Scheduled", "Cancelled"] },
      xAxis: { type: "category" as const, data: analytics.bays.map((b) => b.code) },
      yAxis: { type: "value" as const },
      series: [
        {
          name: "Completed",
          type: "bar" as const,
          stack: "total",
          data: analytics.bays.map((b) => b.completed_sessions),
        },
        {
          name: "Scheduled",
          type: "bar" as const,
          stack: "total",
          data: analytics.bays.map((b) => b.scheduled_sessions),
        },
        {
          name: "Cancelled",
          type: "bar" as const,
          stack: "total",
          data: analytics.bays.map((b) => b.cancelled_sessions),
        },
      ],
    };
  }, [analytics]);

  async function createBay(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/simulators/bays`, {
        code: bayCode,
        name: bayName,
        vehicle_category: bayCat,
        branch_id: selectedBranchId,
      });
      setBayCode("");
      setBayName("");
      setShowBayDlg(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function setBayStatus(bayId: string, status: "ACTIVE" | "MAINTENANCE" | "INACTIVE") {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/simulators/bays/${bayId}`, { status }, "PATCH");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function bookSession(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/simulators/sessions`, {
        bay_id: bookBayId,
        learner_id: bookLearnerId,
        instructor_id: bookInstructorId || null,
        scheduled_start: `${bookDate}T${bookStart}:00+05:30`,
        scheduled_end: `${bookDate}T${bookEnd}:00+05:30`,
        notes: bookNotes || null,
      });
      setShowBookDlg(false);
      setBookNotes("");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function completeSession(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !assessSession) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/simulators/sessions/${assessSession.id}`,
        {
          status: "COMPLETED",
          competency_score: Number(assessScore),
          notes: assessNotes || null,
        },
        "PATCH",
      );
      setAssessSession(null);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelSession(sessionId: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/simulators/sessions/${sessionId}`,
        { status: "CANCELLED" },
        "PATCH",
      );
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Simulator Management</h1>
        <p className="text-sm text-muted">
          Enable Simulator Management in Settings → Extensions to manage
          simulator bays, session bookings, and competency scores.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Simulator management</h1>
          <p className="text-sm text-muted">
            Simulator bays, availability, bookings, and learner assessments (separate from road-lesson credits).
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary text-xs" onClick={() => setShowBayDlg(true)}>
            Add simulator bay
          </button>
          <button
            type="button"
            className="btn-primary text-xs"
            onClick={() => {
              const firstActive = bays.find((b) => b.status === "ACTIVE");
              if (firstActive && !bookBayId) setBookBayId(firstActive.id);
              if (learners[0] && !bookLearnerId) setBookLearnerId(learners[0].member_id);
              setShowBookDlg(true);
            }}
          >
            Book simulator session
          </button>
        </div>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      {analytics ? (
        <section className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Simulator bays</span>
            <strong className="text-xl">{analytics.active_bays} / {analytics.total_bays} active</strong>
            <span className="text-xs text-muted">{analytics.maintenance_bays} in maintenance</span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Total sessions</span>
            <strong className="text-xl">{analytics.total_sessions}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Upcoming scheduled</span>
            <strong className="text-xl">{analytics.scheduled_sessions}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Completed</span>
            <strong className="text-xl">{analytics.completed_sessions}</strong>
            <span className="text-xs text-muted">{analytics.cancelled_sessions} cancelled/no-show</span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Avg competency score</span>
            <strong className="text-xl">
              {analytics.avg_competency_score !== null ? `${analytics.avg_competency_score}%` : "—"}
            </strong>
          </div>
        </section>
      ) : null}

      {chartOption ? (
        <EChart title="Simulator bay utilization" option={chartOption} height={220} />
      ) : null}

      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {bays.map((b) => (
          <div key={b.id} className="panel grid gap-2 text-sm">
            <div className="flex items-center justify-between gap-2">
              <strong>
                {b.code} · {b.name}
              </strong>
              <StatusBadge status={b.status} />
            </div>
            <div className="text-xs text-muted capitalize">
              Category: {b.vehicle_category.replace("_", " ")}
            </div>
            {b.notes ? <div className="text-xs text-muted">{b.notes}</div> : null}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {b.status !== "ACTIVE" ? (
                <button
                  type="button"
                  className="btn-secondary text-[11px] py-1 px-2"
                  disabled={busy}
                  onClick={() => void setBayStatus(b.id, "ACTIVE")}
                >
                  Mark active
                </button>
              ) : null}
              {b.status !== "MAINTENANCE" ? (
                <button
                  type="button"
                  className="btn-secondary text-[11px] py-1 px-2"
                  disabled={busy}
                  onClick={() => void setBayStatus(b.id, "MAINTENANCE")}
                >
                  Set maintenance
                </button>
              ) : null}
            </div>
          </div>
        ))}
        {!loading && bays.length === 0 ? (
          <div className="panel col-span-3 text-sm text-muted">
            No simulator bays configured yet. Add your first simulator bay to start booking sessions.
          </div>
        ) : null}
      </section>

      <section className="panel grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">Simulator sessions ({sessionsTotal})</h2>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setSessionPage(1);
            }}
            className="text-xs min-h-9"
          >
            <option value="">All statuses</option>
            <option value="SCHEDULED">Scheduled</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
            <option value="NO_SHOW">No show</option>
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted">
                <th className="py-2 pr-2">Bay</th>
                <th className="py-2 pr-2">Learner</th>
                <th className="py-2 pr-2">Instructor</th>
                <th className="py-2 pr-2">Window</th>
                <th className="py-2 pr-2">Status</th>
                <th className="py-2 pr-2">Score</th>
                <th className="py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.id} className="border-b border-border">
                  <td className="py-2 pr-2 font-medium">{s.bay_code ?? s.bay_name}</td>
                  <td className="py-2 pr-2">{s.learner_name ?? s.learner_id}</td>
                  <td className="py-2 pr-2">{s.instructor_name ?? "—"}</td>
                  <td className="py-2 pr-2">
                    {new Date(s.scheduled_start).toLocaleString()}
                  </td>
                  <td className="py-2 pr-2">
                    <StatusBadge status={s.status} />
                  </td>
                  <td className="py-2 pr-2">
                    {s.competency_score !== null ? `${s.competency_score}/100` : "—"}
                  </td>
                  <td className="py-2 flex gap-1.5">
                    {s.status === "SCHEDULED" ? (
                      <>
                        <button
                          type="button"
                          className="btn-primary text-[11px] py-1 px-2"
                          onClick={() => {
                            setAssessSession(s);
                            setAssessScore("85");
                            setAssessNotes(s.notes ?? "");
                          }}
                        >
                          Complete &amp; assess
                        </button>
                        <button
                          type="button"
                          className="btn-secondary text-[11px] py-1 px-2"
                          disabled={busy}
                          onClick={() => void cancelSession(s.id)}
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <span className="text-muted">{s.notes ?? "—"}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {sessionsTotal > 20 ? (
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary text-xs"
              disabled={sessionPage <= 1}
              onClick={() => setSessionPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn-secondary text-xs"
              disabled={sessionPage * 20 >= sessionsTotal}
              onClick={() => setSessionPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        ) : null}
      </section>

      <Dialog open={showBayDlg} onClose={() => setShowBayDlg(false)} title="Add simulator bay">
        <form onSubmit={createBay} className="grid gap-3">
          <label className="grid gap-1 text-xs">
            Bay code
            <input value={bayCode} onChange={(e) => setBayCode(e.target.value)} placeholder="SIM-07" required />
          </label>
          <label className="grid gap-1 text-xs">
            Name
            <input value={bayName} onChange={(e) => setBayName(e.target.value)} placeholder="Car Simulator Bay 7" required />
          </label>
          <label className="grid gap-1 text-xs">
            Vehicle category
            <select value={bayCat} onChange={(e) => setBayCat(e.target.value)}>
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
              <option value="heavy_vehicle">Heavy vehicle</option>
            </select>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setShowBayDlg(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              {busy ? "Saving..." : "Create bay"}
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog open={showBookDlg} onClose={() => setShowBookDlg(false)} title="Book simulator session">
        <form onSubmit={bookSession} className="grid gap-3">
          <label className="grid gap-1 text-xs">
            Simulator bay
            <select value={bookBayId} onChange={(e) => setBookBayId(e.target.value)} required>
              <option value="">Select active bay...</option>
              {bays
                .filter((b) => b.status === "ACTIVE")
                .map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name} ({b.vehicle_category})
                  </option>
                ))}
            </select>
          </label>
          <label className="grid gap-1 text-xs">
            Learner
            <select value={bookLearnerId} onChange={(e) => setBookLearnerId(e.target.value)} required>
              <option value="">Select learner...</option>
              {learners.map((l) => (
                <option key={l.member_id} value={l.member_id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-xs">
            Instructor (optional)
            <select value={bookInstructorId} onChange={(e) => setBookInstructorId(e.target.value)}>
              <option value="">Unassigned</option>
              {instructors.map((i) => (
                <option key={i.member_id} value={i.member_id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label className="grid gap-1 text-xs">
              Date
              <input type="date" value={bookDate} onChange={(e) => setBookDate(e.target.value)} required />
            </label>
            <label className="grid gap-1 text-xs">
              Start
              <input type="time" value={bookStart} onChange={(e) => setBookStart(e.target.value)} required />
            </label>
            <label className="grid gap-1 text-xs">
              End
              <input type="time" value={bookEnd} onChange={(e) => setBookEnd(e.target.value)} required />
            </label>
          </div>
          <label className="grid gap-1 text-xs">
            Notes
            <input value={bookNotes} onChange={(e) => setBookNotes(e.target.value)} placeholder="Clutch & hill-start drill" />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setShowBookDlg(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              Book session
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(assessSession)}
        onClose={() => setAssessSession(null)}
        title={`Complete & assess · ${assessSession?.learner_name ?? ""}`}
      >
        <form onSubmit={completeSession} className="grid gap-3">
          <label className="grid gap-1 text-xs">
            Competency score (0–100)
            <input
              type="number"
              min="0"
              max="100"
              value={assessScore}
              onChange={(e) => setAssessScore(e.target.value)}
              required
            />
          </label>
          <label className="grid gap-1 text-xs">
            Assessment notes
            <input
              value={assessNotes}
              onChange={(e) => setAssessNotes(e.target.value)}
              placeholder="Smooth mirror checks and lane discipline"
            />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setAssessSession(null)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              Save assessment
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
