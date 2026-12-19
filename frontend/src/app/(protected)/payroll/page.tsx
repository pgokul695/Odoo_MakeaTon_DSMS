"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { EChart } from "../../../components/reports/EChart";
import { api } from "../../../lib/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

type Overview = {
  active_staff_count: number;
  monthly_obligation_paise: number;
  pending_approvals_count: number;
  total_paid_paise: number;
  outstanding_salary_paise: number;
  monthly_history: Array<{
    period: string;
    period_start: string;
    status: string;
    total_gross_paise: number;
  }>;
};

type StaffProfileRow = {
  id: string | null;
  member_id: string;
  staff_name: string;
  staff_email: string;
  roles: string[];
  branch_id: string | null;
  employment_type: "full_time" | "part_time" | "contract";
  compensation_mode: "fixed" | "hourly" | "per_lesson" | "hybrid";
  base_salary_paise: number;
  hourly_rate_paise: number;
  per_lesson_bonus_paise: number;
  effective_from: string | null;
  active: boolean;
  recent_30d_lessons: number;
  recent_30d_hours: number;
};

type PayrollLineItem = {
  id: string;
  member_id: string;
  staff_name: string | null;
  attendance_days: number;
  teaching_hours: number;
  completed_lessons_count: number;
  base_paise: number;
  hourly_earnings_paise: number;
  lesson_earnings_paise: number;
  adjustment_paise: number;
  adjustment_reason: string | null;
  deductions_paise: number;
  net_paise: number;
  payslip_number: string | null;
  status: string;
};

type PayrollRun = {
  id: string;
  period_start: string;
  period_end: string;
  status: "DRAFT" | "REVIEW" | "APPROVED" | "PAID";
  total_gross_paise: number;
  approved_at: string | null;
  payment_reference: string | null;
  payment_method: string | null;
  paid_at: string | null;
  line_items: PayrollLineItem[];
};

type PreviewResult = {
  total_gross_paise: number;
  items: Array<{
    member_id: string;
    staff_name: string | null;
    compensation_mode: string;
    attendance_days: number;
    teaching_hours: number;
    completed_lessons_count: number;
    base_paise: number;
    hourly_earnings_paise: number;
    lesson_earnings_paise: number;
    net_paise: number;
  }>;
};

type PayslipDetail = {
  payslip_number: string;
  period_start: string;
  period_end: string;
  run_status: string;
  payment_reference: string | null;
  staff_name: string;
  staff_email: string;
  attendance_days: number;
  teaching_hours: number;
  completed_lessons_count: number;
  base_paise: number;
  hourly_earnings_paise: number;
  lesson_earnings_paise: number;
  adjustment_paise: number;
  adjustment_reason: string | null;
  deductions_paise: number;
  net_paise: number;
};

const inr = (p: number) => `₹${(p / 100).toLocaleString("en-IN")}`;

export default function PayrollPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school ?? null;
  const enabled = Boolean(school?.enabled_extensions.includes("payroll"));
  const selectedBranchId = workspace?.workspace_preferences.selected_branch_id ?? null;
  const seqRef = useRef(0);
  const lastBranchRef = useRef<string | null>(selectedBranchId);

  const [tab, setTab] = useState<"runs" | "staff">("runs");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [profiles, setProfiles] = useState<StaffProfileRow[]>([]);
  const [profilesTotal, setProfilesTotal] = useState(0);
  const [profileQ, setProfileQ] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [profilePage, setProfilePage] = useState(1);

  useEffect(() => {
    if (lastBranchRef.current !== selectedBranchId) {
      lastBranchRef.current = selectedBranchId;
      setProfilePage(1);
    }
  }, [selectedBranchId]);
  const [runs, setRuns] = useState<PayrollRun[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Configure profile modal
  const [editStaff, setEditStaff] = useState<StaffProfileRow | null>(null);
  const [empType, setEmpType] = useState<"full_time" | "part_time" | "contract">("full_time");
  const [compMode, setCompMode] = useState<"fixed" | "hourly" | "per_lesson" | "hybrid">("fixed");
  const [baseInr, setBaseInr] = useState("25000");
  const [hourlyInr, setHourlyInr] = useState("0");
  const [lessonInr, setLessonInr] = useState("0");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [profileActive, setProfileActive] = useState(true);

  // Generate payroll modal
  const [showGenerate, setShowGenerate] = useState(false);
  const [periodStart, setPeriodStart] = useState(() => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
  });
  const [periodEnd, setPeriodEnd] = useState(() => {
    const d = new Date();
    return d.toISOString().slice(0, 10);
  });
  const [preview, setPreview] = useState<PreviewResult | null>(null);

  // Adjust line modal
  const [adjustCtx, setAdjustCtx] = useState<{ runId: string; item: PayrollLineItem } | null>(null);
  const [adjInr, setAdjInr] = useState("0");
  const [dedInr, setDedInr] = useState("0");
  const [adjReason, setAdjReason] = useState("");

  // Record payment modal
  const [payRunId, setPayRunId] = useState<string | null>(null);
  const [payRef, setPayRef] = useState("NEFT-PAYROLL-2026");
  const [payMethod, setPayMethod] = useState<"bank_transfer" | "upi" | "cash" | "cheque">("bank_transfer");

  // Payslip modal
  const [payslip, setPayslip] = useState<PayslipDetail | null>(null);

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    const seq = ++seqRef.current;
    setError("");
    try {
      const pParams = new URLSearchParams({
        page: String(profilePage),
        page_size: "15",
      });
      if (profileQ.trim()) pParams.set("q", profileQ.trim());
      if (modeFilter) pParams.set("compensation_mode", modeFilter);

      const [ovRes, pRes, rRes] = await Promise.all([
        api<Overview>(`/schools/${school.id}/payroll/overview`),
        api<{ items: StaffProfileRow[]; total: number }>(
          `/schools/${school.id}/payroll/profiles?${pParams.toString()}`,
        ),
        api<{ items: PayrollRun[] }>(`/schools/${school.id}/payroll/runs`),
      ]);
      if (seq !== seqRef.current) return;
      setOverview(ovRes);
      setProfiles(pRes.items);
      setProfilesTotal(pRes.total);
      setRuns(rRes.items);
    } catch (e) {
      if (seq === seqRef.current) setError((e as Error).message);
    }
  }, [school, enabled, profilePage, profileQ, modeFilter]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  const chartOption = useMemo(() => {
    if (!overview || overview.monthly_history.length === 0) return null;
    return {
      tooltip: { trigger: "axis" as const },
      xAxis: {
        type: "category" as const,
        data: overview.monthly_history.map((h) => h.period_start.slice(0, 7)),
      },
      yAxis: { type: "value" as const, name: "₹" },
      series: [
        {
          name: "Gross Payroll",
          type: "bar" as const,
          data: overview.monthly_history.map((h) => Math.round(h.total_gross_paise / 100)),
        },
      ],
    };
  }, [overview]);

  function openConfigure(row: StaffProfileRow) {
    setEditStaff(row);
    setEmpType(row.employment_type);
    setCompMode(row.compensation_mode);
    setBaseInr(String(Math.round(row.base_salary_paise / 100)));
    setHourlyInr(String(Math.round(row.hourly_rate_paise / 100)));
    setLessonInr(String(Math.round(row.per_lesson_bonus_paise / 100)));
    setEffectiveFrom(row.effective_from ?? new Date().toISOString().slice(0, 10));
    setProfileActive(row.active || true);
  }

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !editStaff) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/payroll/profiles/${editStaff.member_id}`,
        {
          branch_id: editStaff.branch_id,
          employment_type: empType,
          compensation_mode: compMode,
          base_salary_paise: Math.max(0, Math.round(Number(baseInr || 0) * 100)),
          hourly_rate_paise: Math.max(0, Math.round(Number(hourlyInr || 0) * 100)),
          per_lesson_bonus_paise: Math.max(0, Math.round(Number(lessonInr || 0) * 100)),
          effective_from: effectiveFrom || null,
          active: profileActive,
        },
        "PUT",
      );
      setEditStaff(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function previewPayroll() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<PreviewResult>(`/schools/${school.id}/payroll/runs/preview`, {
        period_start: periodStart,
        period_end: periodEnd,
      });
      setPreview(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function generatePayroll() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/payroll/runs`, {
        period_start: periodStart,
        period_end: periodEnd,
      });
      setShowGenerate(false);
      setPreview(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runAction(path: string, body: Record<string, unknown> = {}) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}${path}`, body);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitAdjustment(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !adjustCtx) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/payroll/runs/${adjustCtx.runId}/items/${adjustCtx.item.id}/adjust`,
        {
          adjustment_paise: Math.round(Number(adjInr || 0) * 100),
          deductions_paise: Math.max(0, Math.round(Number(dedInr || 0) * 100)),
          adjustment_reason: adjReason,
        },
      );
      setAdjustCtx(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitPayment(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !payRunId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/payroll/runs/${payRunId}/mark-paid`, {
        payment_reference: payRef,
        payment_method: payMethod,
      });
      setPayRunId(null);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openPayslip(runId: string, itemId: string) {
    if (!school) return;
    try {
      const res = await api<PayslipDetail>(
        `/schools/${school.id}/payroll/runs/${runId}/items/${itemId}/payslip`,
      );
      setPayslip(res);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Staff Management &amp; Payroll</h1>
        <p className="text-sm text-muted">
          Enable the Staff Management &amp; Payroll extension in Settings → Extensions.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Staff management &amp; payroll</h1>
          <p className="text-sm text-muted">
            Compensation profiles, teaching hours, payroll approvals, payslips, and payouts.
          </p>
        </div>
        <button
          type="button"
          className="btn-primary text-xs"
          onClick={() => {
            setPreview(null);
            setShowGenerate(true);
          }}
        >
          Generate payroll
        </button>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      {overview ? (
        <section className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Active staff</span>
            <strong className="text-xl">{overview.active_staff_count}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Latest period obligation</span>
            <strong className="text-xl">{inr(overview.monthly_obligation_paise)}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Pending approvals</span>
            <strong className="text-xl">{overview.pending_approvals_count}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Total paid</span>
            <strong className="text-xl">{inr(overview.total_paid_paise)}</strong>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Outstanding salary payable</span>
            <strong className="text-xl">{inr(overview.outstanding_salary_paise)}</strong>
          </div>
        </section>
      ) : null}

      {chartOption ? (
        <EChart title="Payroll history" option={chartOption} height={220} />
      ) : null}

      <div className="flex gap-2">
        <button
          type="button"
          className={`tab ${tab === "runs" ? "tab-active" : ""}`}
          onClick={() => setTab("runs")}
        >
          Payroll runs ({runs.length})
        </button>
        <button
          type="button"
          className={`tab ${tab === "staff" ? "tab-active" : ""}`}
          onClick={() => setTab("staff")}
        >
          Staff compensation ({profilesTotal})
        </button>
      </div>

      {tab === "runs" ? (
        <section className="grid gap-4">
          {runs.length === 0 ? (
            <div className="panel grid gap-2">
              <p className="text-sm text-muted">No payroll runs yet. Configure staff compensation profiles and click Generate payroll.</p>
            </div>
          ) : (
            runs.map((run) => (
              <div key={run.id} className="panel grid gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <strong>
                      {run.period_start} → {run.period_end}
                    </strong>
                    <span
                      className={`badge ${
                        run.status === "PAID"
                          ? "badge-success"
                          : run.status === "APPROVED"
                            ? "badge-warning"
                            : "badge-neutral"
                      }`}
                    >
                      {run.status}
                    </span>
                    <span className="text-sm font-semibold">{inr(run.total_gross_paise)}</span>
                    {run.payment_reference ? (
                      <span className="text-xs text-muted">Ref: {run.payment_reference}</span>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <a
                      href={`${API_BASE}/schools/${school.id}/payroll/runs/${run.id}/export.csv`}
                      className="btn-secondary text-xs"
                    >
                      Export CSV
                    </a>
                    {run.status === "DRAFT" ? (
                      <button
                        type="button"
                        className="btn-secondary text-xs"
                        disabled={busy}
                        onClick={() => void runAction(`/payroll/runs/${run.id}/submit-review`)}
                      >
                        Submit for review
                      </button>
                    ) : null}
                    {run.status === "DRAFT" || run.status === "REVIEW" ? (
                      <button
                        type="button"
                        className="btn-primary text-xs"
                        disabled={busy}
                        onClick={() => void runAction(`/payroll/runs/${run.id}/approve`)}
                      >
                        Approve payroll
                      </button>
                    ) : null}
                    {run.status === "APPROVED" ? (
                      <button
                        type="button"
                        className="btn-primary text-xs"
                        disabled={busy}
                        onClick={() => setPayRunId(run.id)}
                      >
                        Record payment
                      </button>
                    ) : null}
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-border text-left text-muted">
                        <th className="py-1.5 pr-2">Staff</th>
                        <th className="py-1.5 pr-2">Att / Hrs / Lsns</th>
                        <th className="py-1.5 pr-2">Base</th>
                        <th className="py-1.5 pr-2">Hourly</th>
                        <th className="py-1.5 pr-2">Lessons</th>
                        <th className="py-1.5 pr-2">Adj / Ded</th>
                        <th className="py-1.5 pr-2">Net</th>
                        <th className="py-1.5">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {run.line_items.map((li) => (
                        <tr key={li.id} className="border-b border-border">
                          <td className="py-1.5 pr-2 font-medium">{li.staff_name ?? li.member_id}</td>
                          <td className="py-1.5 pr-2 text-muted">
                            {li.attendance_days}d · {li.teaching_hours}h · {li.completed_lessons_count}
                          </td>
                          <td className="py-1.5 pr-2">{inr(li.base_paise)}</td>
                          <td className="py-1.5 pr-2">{inr(li.hourly_earnings_paise)}</td>
                          <td className="py-1.5 pr-2">{inr(li.lesson_earnings_paise)}</td>
                          <td className="py-1.5 pr-2">
                            {li.adjustment_paise || li.deductions_paise
                              ? `${inr(li.adjustment_paise)} / -${inr(li.deductions_paise)}`
                              : "—"}
                          </td>
                          <td className="py-1.5 pr-2 font-semibold">{inr(li.net_paise)}</td>
                          <td className="py-1.5 flex gap-1.5">
                            <button
                              type="button"
                              className="btn-secondary text-[11px] py-1 px-2"
                              onClick={() => void openPayslip(run.id, li.id)}
                            >
                              Payslip
                            </button>
                            {run.status === "DRAFT" || run.status === "REVIEW" ? (
                              <button
                                type="button"
                                className="btn-secondary text-[11px] py-1 px-2"
                                onClick={() => {
                                  setAdjustCtx({ runId: run.id, item: li });
                                  setAdjInr(String(Math.round(li.adjustment_paise / 100)));
                                  setDedInr(String(Math.round(li.deductions_paise / 100)));
                                  setAdjReason(li.adjustment_reason ?? "");
                                }}
                              >
                                Adjust
                              </button>
                            ) : null}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))
          )}
        </section>
      ) : (
        <section className="panel grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Staff compensation profiles</h2>
            <div className="flex flex-wrap gap-2">
              <input
                type="search"
                placeholder="Search staff name or email..."
                value={profileQ}
                onChange={(e) => {
                  setProfileQ(e.target.value);
                  setProfilePage(1);
                }}
                className="text-xs min-h-9"
              />
              <select
                value={modeFilter}
                onChange={(e) => {
                  setModeFilter(e.target.value);
                  setProfilePage(1);
                }}
                className="text-xs min-h-9"
              >
                <option value="">All modes</option>
                <option value="fixed">Fixed salary</option>
                <option value="hourly">Hourly</option>
                <option value="per_lesson">Per lesson</option>
                <option value="hybrid">Hybrid</option>
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-2 pr-2">Staff</th>
                  <th className="py-2 pr-2">Roles</th>
                  <th className="py-2 pr-2">Mode</th>
                  <th className="py-2 pr-2">Base</th>
                  <th className="py-2 pr-2">Hourly</th>
                  <th className="py-2 pr-2">Per lesson</th>
                  <th className="py-2 pr-2">30d Teaching</th>
                  <th className="py-2 pr-2">Effective</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody>
                {profiles.map((p) => (
                  <tr key={p.member_id} className="border-b border-border">
                    <td className="py-2 pr-2">
                      <div className="font-medium">{p.staff_name}</div>
                      <div className="text-muted">{p.staff_email}</div>
                    </td>
                    <td className="py-2 pr-2 capitalize">{p.roles.join(", ")}</td>
                    <td className="py-2 pr-2 capitalize">{p.compensation_mode.replace("_", " ")}</td>
                    <td className="py-2 pr-2">{inr(p.base_salary_paise)}</td>
                    <td className="py-2 pr-2">{inr(p.hourly_rate_paise)}/hr</td>
                    <td className="py-2 pr-2">{inr(p.per_lesson_bonus_paise)}/lsn</td>
                    <td className="py-2 pr-2">
                      {p.recent_30d_lessons} lsns ({p.recent_30d_hours}h)
                    </td>
                    <td className="py-2 pr-2">{p.effective_from ?? "—"}</td>
                    <td className="py-2">
                      <button
                        type="button"
                        className="btn-secondary text-[11px] py-1 px-2"
                        onClick={() => openConfigure(p)}
                      >
                        Configure
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {profilesTotal > 15 ? (
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={profilePage <= 1}
                onClick={() => setProfilePage((x) => Math.max(1, x - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={profilePage * 15 >= profilesTotal}
                onClick={() => setProfilePage((x) => x + 1)}
              >
                Next
              </button>
            </div>
          ) : null}
        </section>
      )}

      {editStaff ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form onSubmit={saveProfile} className="panel w-full max-w-md grid gap-3">
            <h2 className="text-base font-semibold">Configure compensation · {editStaff.staff_name}</h2>
            <div className="grid grid-cols-2 gap-2">
              <label className="grid gap-1 text-xs">
                Employment type
                <select value={empType} onChange={(e) => setEmpType(e.target.value as typeof empType)}>
                  <option value="full_time">Full time</option>
                  <option value="part_time">Part time</option>
                  <option value="contract">Contract</option>
                </select>
              </label>
              <label className="grid gap-1 text-xs">
                Compensation mode
                <select value={compMode} onChange={(e) => setCompMode(e.target.value as typeof compMode)}>
                  <option value="fixed">Fixed salary</option>
                  <option value="hourly">Hourly</option>
                  <option value="per_lesson">Per lesson</option>
                  <option value="hybrid">Hybrid</option>
                </select>
              </label>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <label className="grid gap-1 text-xs">
                Base (₹)
                <input type="number" min="0" value={baseInr} onChange={(e) => setBaseInr(e.target.value)} />
              </label>
              <label className="grid gap-1 text-xs">
                Hourly (₹)
                <input type="number" min="0" value={hourlyInr} onChange={(e) => setHourlyInr(e.target.value)} />
              </label>
              <label className="grid gap-1 text-xs">
                Per lesson (₹)
                <input type="number" min="0" value={lessonInr} onChange={(e) => setLessonInr(e.target.value)} />
              </label>
            </div>
            <label className="grid gap-1 text-xs">
              Effective from
              <input type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} />
            </label>
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={profileActive} onChange={(e) => setProfileActive(e.target.checked)} />
              Include in active payroll runs
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setEditStaff(null)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                Save profile
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {showGenerate ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="panel w-full max-w-2xl grid gap-3 max-h-[85vh] overflow-y-auto">
            <h2 className="text-base font-semibold">Generate payroll run</h2>
            <div className="grid grid-cols-2 gap-3">
              <label className="grid gap-1 text-xs">
                Period start
                <input type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} />
              </label>
              <label className="grid gap-1 text-xs">
                Period end
                <input type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} />
              </label>
            </div>
            <div className="flex gap-2">
              <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void previewPayroll()}>
                Preview calculations
              </button>
            </div>
            {preview ? (
              <div className="grid gap-2 border-t border-border pt-2">
                <div className="text-xs font-semibold">
                  Estimated gross: {inr(preview.total_gross_paise)} across {preview.items.length} staff
                </div>
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted">
                      <th className="py-1">Staff</th>
                      <th className="py-1">Mode</th>
                      <th className="py-1">Hrs / Lsns</th>
                      <th className="py-1">Net</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.items.map((it) => (
                      <tr key={it.member_id} className="border-b border-border">
                        <td className="py-1">{it.staff_name}</td>
                        <td className="py-1 capitalize">{it.compensation_mode}</td>
                        <td className="py-1">{it.teaching_hours}h / {it.completed_lessons_count}</td>
                        <td className="py-1 font-medium">{inr(it.net_paise)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setShowGenerate(false)}>
                Cancel
              </button>
              <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void generatePayroll()}>
                Create draft payroll
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {adjustCtx ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form onSubmit={submitAdjustment} className="panel w-full max-w-md grid gap-3">
            <h2 className="text-base font-semibold">Adjust pay · {adjustCtx.item.staff_name}</h2>
            <div className="grid grid-cols-2 gap-2">
              <label className="grid gap-1 text-xs">
                Adjustment / Bonus (₹)
                <input type="number" value={adjInr} onChange={(e) => setAdjInr(e.target.value)} />
              </label>
              <label className="grid gap-1 text-xs">
                Deduction (₹)
                <input type="number" min="0" value={dedInr} onChange={(e) => setDedInr(e.target.value)} />
              </label>
            </div>
            <label className="grid gap-1 text-xs">
              Documented reason
              <input value={adjReason} onChange={(e) => setAdjReason(e.target.value)} required placeholder="Overtime weekend shift" />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setAdjustCtx(null)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                Save adjustment
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {payRunId ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form onSubmit={submitPayment} className="panel w-full max-w-md grid gap-3">
            <h2 className="text-base font-semibold">Record payroll disbursement</h2>
            <label className="grid gap-1 text-xs">
              Payment method
              <select value={payMethod} onChange={(e) => setPayMethod(e.target.value as typeof payMethod)}>
                <option value="bank_transfer">Bank transfer (NEFT/IMPS)</option>
                <option value="upi">UPI</option>
                <option value="cash">Cash</option>
                <option value="cheque">Cheque</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs">
              Payment reference
              <input value={payRef} onChange={(e) => setPayRef(e.target.value)} required />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setPayRunId(null)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                Confirm payment
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {payslip ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="panel w-full max-w-md grid gap-3 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Payslip · {payslip.payslip_number}</h2>
              <span className="badge badge-neutral">{payslip.run_status}</span>
            </div>
            <div>
              <strong>{payslip.staff_name}</strong> ({payslip.staff_email})
              <div className="text-muted">Period: {payslip.period_start} → {payslip.period_end}</div>
            </div>
            <div className="border-t border-b border-border py-2 grid gap-1">
              <div className="flex justify-between"><span>Base pay</span><span>{inr(payslip.base_paise)}</span></div>
              <div className="flex justify-between"><span>Hourly ({payslip.teaching_hours}h)</span><span>{inr(payslip.hourly_earnings_paise)}</span></div>
              <div className="flex justify-between"><span>Lesson earnings ({payslip.completed_lessons_count} lessons)</span><span>{inr(payslip.lesson_earnings_paise)}</span></div>
              <div className="flex justify-between"><span>Adjustments</span><span>{inr(payslip.adjustment_paise)}</span></div>
              <div className="flex justify-between"><span>Deductions</span><span>-{inr(payslip.deductions_paise)}</span></div>
              <div className="flex justify-between font-semibold text-sm pt-1 border-t border-border">
                <span>Net pay</span><span>{inr(payslip.net_paise)}</span>
              </div>
            </div>
            {payslip.adjustment_reason ? <div className="text-muted">Note: {payslip.adjustment_reason}</div> : null}
            {payslip.payment_reference ? <div className="text-muted">Payment ref: {payslip.payment_reference}</div> : null}
            <div className="flex justify-end">
              <button type="button" className="btn-primary text-xs" onClick={() => setPayslip(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
