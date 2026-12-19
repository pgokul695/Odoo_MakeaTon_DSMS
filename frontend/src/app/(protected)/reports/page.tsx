"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

type OverviewData = {
  period: string;
  start_date: string;
  end_date: string;
  customer_acquisition: {
    total_enquiries: number;
    open_enquiries: number;
    converted_enquiries: number;
    enquiry_conversion_rate_pct: number;
    trial_requests: number;
    trial_completed: number;
    trial_conversion_rate_pct: number;
    avg_time_to_enrollment_hours: number | null;
    sources: Record<string, number>;
    referrals: {
      instructor_referrals: number;
      student_parent_referrals: number;
      converted_referrals: number;
    };
  };
  training_operations: {
    confirmed_lessons: number;
    completed_lessons: number;
    cancelled_lessons: number;
    late_cancellations: number;
    no_shows: number;
    trial_lessons: number;
    outstanding_requests: number;
    completion_rate_pct: number;
    purchased_entitlements: number;
    consumed_entitlements: number;
  };
  instructor_performance: Array<{
    instructor_id: string;
    name: string;
    available_hours: number;
    scheduled_hours: number;
    completed_hours: number;
    utilization_pct: number;
    completed_lessons: number;
    assigned_learners: number;
    compensation_payable_paise: number;
  }>;
  fleet_analytics: {
    total_vehicles: number;
    available_vehicles: number;
    restricted_vehicles: number;
    breakdown_count: number;
    maintenance_cost_paise: number;
    fuel_cost_paise: number;
    total_operating_expenses_paise: number;
    cost_per_completed_lesson_paise: number;
    compliance_deadlines_30d: number;
  };
  learning_outcomes: {
    total_enrollments: number;
    completed_enrollments: number;
    course_completion_rate_pct: number;
    readiness_distribution: Record<string, number>;
    mock_tests_taken: number;
    mock_test_pass_rate_pct: number;
    official_first_attempt_count: number;
    official_first_attempt_pass_rate_pct: number | null;
    expiring_learner_licences_30d: number;
  };
  finance: {
    accounting_basis: string;
    invoiced_paise: number;
    collected_paise: number;
    outstanding_receivables_paise: number;
    refunds_paise: number;
    school_service_paise: number;
    government_fees_paise: number;
    cash_awaiting_handover_paise: number;
    operating_expenses_paise: number;
    compensation_payable_paise: number;
    collection_by_method: Record<string, number>;
    collection_by_course: Record<string, number>;
  };
};

type CapacityData = {
  measurement_window_days: number;
  peak_hours: Array<{ hour: number; lessons: number }>;
  demand_by_weekday: Record<string, number>;
  weekly_instructor_shift_hours: number;
  approved_leave_hours_lost_30d: number;
  active_vehicles: number;
  restricted_vehicles: number;
  unserved_booking_requests: number;
  remaining_lesson_obligations: number;
  likely_bottleneck: string;
  methodology: string;
};

type OptComparison = {
  distance_basis: string;
  workload: { vehicles: number; requests: number };
  solvers: Array<{
    algorithm: string;
    served_requests: number;
    unserved_requests: number;
    deadhead_distance_meters: number;
    deadhead_duration_seconds: number;
    solver_time_ms: number;
  }>;
};

function formatInr(paise: number): string {
  return `₹${(paise / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function ReportsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const schoolId = school?.id;

  const [period, setPeriod] = useState<"today" | "week" | "month" | "custom">("month");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [tab, setTab] = useState<"overview" | "capacity" | "optimization">("overview");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [capacity, setCapacity] = useState<CapacityData | null>(null);
  const [optComp, setOptComp] = useState<OptComparison | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!schoolId) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ period });
      if (period === "custom" && startDate) qs.set("start_date", startDate);
      if (period === "custom" && endDate) qs.set("end_date", endDate);
      const [ov, cap] = await Promise.all([
        api<OverviewData>(`/schools/${schoolId}/analytics/overview?${qs.toString()}`),
        api<CapacityData>(`/schools/${schoolId}/analytics/capacity-planning`),
      ]);
      setOverview(ov);
      setCapacity(cap);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, [schoolId, period, startDate, endDate]);

  useEffect(() => {
    let active = true;
    if (!schoolId) return;
    const qs = new URLSearchParams({ period });
    if (period === "custom" && startDate) qs.set("start_date", startDate);
    if (period === "custom" && endDate) qs.set("end_date", endDate);
    Promise.all([
      api<OverviewData>(`/schools/${schoolId}/analytics/overview?${qs.toString()}`),
      api<CapacityData>(`/schools/${schoolId}/analytics/capacity-planning`),
    ])
      .then(([ov, cap]) => {
        if (!active) return;
        setOverview(ov);
        setCapacity(cap);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load analytics");
      });
    return () => {
      active = false;
    };
  }, [schoolId, period, startDate, endDate]);

  async function loadOptimizationComparison() {
    if (!schoolId) return;
    setLoading(true);
    try {
      const res = await api<OptComparison>(`/schools/${schoolId}/analytics/optimization-comparison`);
      setOptComp(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run optimization benchmark");
    } finally {
      setLoading(false);
    }
  }

  if (!school) return null;

  const exportUrl = (scope: "enquiries" | "lessons" | "finance" | "fleet") => {
    const qs = new URLSearchParams({ scope, period });
    if (period === "custom" && startDate) qs.set("start_date", startDate);
    if (period === "custom" && endDate) qs.set("end_date", endDate);
    return `${API_BASE}/schools/${school.id}/analytics/export.csv?${qs.toString()}`;
  };

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-4">
        <div>
          <p className="text-xs uppercase tracking-wider text-muted">{school.name}</p>
          <h1>Business Intelligence &amp; Reports</h1>
          <p className="text-sm text-muted mt-1">
            Authoritative operational, financial, fleet, and learning analytics.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Reporting period"
            value={period}
            onChange={(e) => setPeriod(e.target.value as typeof period)}
            className="rounded-lg border border-border bg-[var(--card)] px-3 min-h-10 text-sm"
          >
            <option value="today">Today</option>
            <option value="week">This week</option>
            <option value="month">This month</option>
            <option value="custom">Custom range</option>
          </select>
          {period === "custom" && (
            <>
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="rounded-lg border border-border bg-[var(--card)] px-2.5 min-h-10 text-sm"
              />
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="rounded-lg border border-border bg-[var(--card)] px-2.5 min-h-10 text-sm"
              />
            </>
          )}
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-border bg-[var(--card)] px-3 min-h-10 text-sm font-medium hover:border-[var(--border-accent)]"
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : ""} aria-hidden />
            Refresh
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          {(
            [
              ["overview", "Operational & Financial BI"],
              ["capacity", "Demand & Capacity Planning"],
              ["optimization", "Optimization Benchmark"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => {
                setTab(id);
                if (id === "optimization" && !optComp) {
                  loadOptimizationComparison();
                }
              }}
              className={`rounded-full px-4 min-h-9 text-xs font-semibold border transition-colors ${
                tab === id
                  ? "bg-primary text-primary-foreground border-transparent"
                  : "bg-[var(--card)] text-muted border-border hover:text-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted">Export CSV:</span>
          {(["enquiries", "lessons", "finance", "fleet"] as const).map((sc) => (
            <a
              key={sc}
              href={exportUrl(sc)}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-[var(--card)] px-2.5 py-1.5 font-medium hover:border-[var(--border-accent)] capitalize"
            >
              <Download size={13} aria-hidden />
              {sc}
            </a>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-danger/40 bg-danger/10 p-4 text-sm text-danger">
          {error}
        </div>
      )}

      {tab === "overview" && overview && (
        <div className="grid gap-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="rounded-xl border border-border bg-[var(--card)] p-4">
              <p className="text-xs text-muted">Amount Invoiced ({overview.start_date} to {overview.end_date})</p>
              <p className="text-2xl font-bold mt-1">{formatInr(overview.finance.invoiced_paise)}</p>
              <Link href="/finance" className="text-xs text-primary hover:underline mt-2 inline-block">
                View invoices →
              </Link>
            </div>
            <div className="rounded-xl border border-border bg-[var(--card)] p-4">
              <p className="text-xs text-muted">Payments Collected</p>
              <p className="text-2xl font-bold mt-1">{formatInr(overview.finance.collected_paise)}</p>
              <p className="text-xs text-muted mt-2">
                Receivables: {formatInr(overview.finance.outstanding_receivables_paise)}
              </p>
            </div>
            <div className="rounded-xl border border-border bg-[var(--card)] p-4">
              <p className="text-xs text-muted">Completed Lessons</p>
              <p className="text-2xl font-bold mt-1">{overview.training_operations.completed_lessons}</p>
              <Link href="/schedule" className="text-xs text-primary hover:underline mt-2 inline-block">
                Completion rate: {overview.training_operations.completion_rate_pct}% →
              </Link>
            </div>
            <div className="rounded-xl border border-border bg-[var(--card)] p-4">
              <p className="text-xs text-muted">Enquiry Conversion</p>
              <p className="text-2xl font-bold mt-1">{overview.customer_acquisition.enquiry_conversion_rate_pct}%</p>
              <Link href="/enquiries" className="text-xs text-primary hover:underline mt-2 inline-block">
                {overview.customer_acquisition.open_enquiries} open enquiries →
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="rounded-xl border border-border bg-[var(--card)] p-5 grid gap-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold">Finance &amp; Cash Custody</h2>
                <span className="text-xs text-muted">Basis: {overview.finance.accounting_basis}</span>
              </div>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-muted">School Service Charges</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.school_service_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Government Fees</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.government_fees_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Cash Awaiting Handover</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.cash_awaiting_handover_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Refunds Processed</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.refunds_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Fleet Operating Expenses</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.operating_expenses_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Instructor Compensation Payable</dt>
                  <dd className="font-semibold">{formatInr(overview.finance.compensation_payable_paise)}</dd>
                </div>
              </dl>
            </section>

            <section className="rounded-xl border border-border bg-[var(--card)] p-5 grid gap-3">
              <h2 className="text-base font-semibold">Fleet, Learning &amp; Licences</h2>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-muted">Available / Restricted Vehicles</dt>
                  <dd className="font-semibold">
                    {overview.fleet_analytics.available_vehicles} / {overview.fleet_analytics.restricted_vehicles}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">Breakdowns in Period</dt>
                  <dd className="font-semibold">{overview.fleet_analytics.breakdown_count}</dd>
                </div>
                <div>
                  <dt className="text-muted">Cost / Completed Lesson</dt>
                  <dd className="font-semibold">{formatInr(overview.fleet_analytics.cost_per_completed_lesson_paise)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Compliance Deadlines (30d)</dt>
                  <dd className="font-semibold">{overview.fleet_analytics.compliance_deadlines_30d}</dd>
                </div>
                <div>
                  <dt className="text-muted">Official 1st-Attempt Pass Rate</dt>
                  <dd className="font-semibold">
                    {overview.learning_outcomes.official_first_attempt_pass_rate_pct !== null
                      ? `${overview.learning_outcomes.official_first_attempt_pass_rate_pct}% (${overview.learning_outcomes.official_first_attempt_count})`
                      : "No official attempts"}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">Expiring Learner Licences (30d)</dt>
                  <dd className="font-semibold">{overview.learning_outcomes.expiring_learner_licences_30d}</dd>
                </div>
              </dl>
            </section>
          </div>

          <section className="rounded-xl border border-border bg-[var(--card)] p-5">
            <h2 className="text-base font-semibold mb-3">Instructor Utilization &amp; Workload</h2>
            <p className="text-xs text-muted mb-3">
              Utilization measures scheduled/completed teaching hours relative to shift availability, not teaching quality.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-sm text-left">
                <thead className="border-b border-border text-xs uppercase text-muted">
                  <tr>
                    <th className="py-2 pr-4">Instructor</th>
                    <th className="py-2 pr-4">Avail Hours</th>
                    <th className="py-2 pr-4">Completed Hours</th>
                    <th className="py-2 pr-4">Utilization</th>
                    <th className="py-2 pr-4">Completed Lessons</th>
                    <th className="py-2 pr-4">Learners</th>
                    <th className="py-2">Earnings</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {overview.instructor_performance.map((row) => (
                    <tr key={row.instructor_id}>
                      <td className="py-2 pr-4 font-medium">{row.name}</td>
                      <td className="py-2 pr-4">{row.available_hours}h</td>
                      <td className="py-2 pr-4">{row.completed_hours}h</td>
                      <td className="py-2 pr-4">{row.utilization_pct}%</td>
                      <td className="py-2 pr-4">{row.completed_lessons}</td>
                      <td className="py-2 pr-4">{row.assigned_learners}</td>
                      <td className="py-2">{formatInr(row.compensation_payable_paise)}</td>
                    </tr>
                  ))}
                  {overview.instructor_performance.length === 0 && (
                    <tr>
                      <td colSpan={7} className="py-4 text-center text-muted">
                        No instructor records found.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {tab === "capacity" && capacity && (
        <div className="grid gap-6">
          <div className="rounded-xl border border-border bg-[var(--card)] p-5 grid gap-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">30-Day Capacity &amp; Bottleneck Profile</h2>
              <span className="rounded-full bg-primary/15 text-primary px-3 py-1 text-xs font-semibold">
                Bottleneck: {capacity.likely_bottleneck.replace(/_/g, " ")}
              </span>
            </div>
            <p className="text-xs text-muted">{capacity.methodology}</p>
            <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 text-sm">
              <div>
                <dt className="text-muted">Weekly Shift Hours</dt>
                <dd className="text-lg font-bold">{capacity.weekly_instructor_shift_hours}h</dd>
              </div>
              <div>
                <dt className="text-muted">Leave Hours Lost</dt>
                <dd className="text-lg font-bold">{capacity.approved_leave_hours_lost_30d}h</dd>
              </div>
              <div>
                <dt className="text-muted">Active Vehicles</dt>
                <dd className="text-lg font-bold">{capacity.active_vehicles}</dd>
              </div>
              <div>
                <dt className="text-muted">Restricted Vehicles</dt>
                <dd className="text-lg font-bold">{capacity.restricted_vehicles}</dd>
              </div>
              <div>
                <dt className="text-muted">Unserved Requests</dt>
                <dd className="text-lg font-bold">{capacity.unserved_booking_requests}</dd>
              </div>
              <div>
                <dt className="text-muted">Remaining Credits</dt>
                <dd className="text-lg font-bold">{capacity.remaining_lesson_obligations}</dd>
              </div>
            </dl>
          </div>
        </div>
      )}

      {tab === "optimization" && (
        <div className="rounded-xl border border-border bg-[var(--card)] p-5 grid gap-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold">Solver Comparison (Estimated Routing Matrix)</h2>
              <p className="text-xs text-muted">
                Equivalent 6-vehicle, 18-request workload comparing Naive, Greedy Insertion, and OR-Tools GLS.
              </p>
            </div>
            <button
              type="button"
              onClick={loadOptimizationComparison}
              disabled={loading}
              className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:border-[var(--border-accent)]"
            >
              Re-run benchmark
            </button>
          </div>
          {optComp && (
            <div className="overflow-x-auto">
              <table className="w-full text-sm text-left">
                <thead className="border-b border-border text-xs uppercase text-muted">
                  <tr>
                    <th className="py-2 pr-4">Algorithm</th>
                    <th className="py-2 pr-4">Served</th>
                    <th className="py-2 pr-4">Unserved</th>
                    <th className="py-2 pr-4">Est. Deadhead Dist</th>
                    <th className="py-2 pr-4">Est. Deadhead Time</th>
                    <th className="py-2">Solver Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {optComp.solvers.map((s) => (
                    <tr key={s.algorithm}>
                      <td className="py-2 pr-4 font-medium uppercase">{s.algorithm}</td>
                      <td className="py-2 pr-4">{s.served_requests}</td>
                      <td className="py-2 pr-4">{s.unserved_requests}</td>
                      <td className="py-2 pr-4">{(s.deadhead_distance_meters / 1000).toFixed(2)} km</td>
                      <td className="py-2 pr-4">{Math.round(s.deadhead_duration_seconds / 60)} min</td>
                      <td className="py-2">{s.solver_time_ms.toFixed(1)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
