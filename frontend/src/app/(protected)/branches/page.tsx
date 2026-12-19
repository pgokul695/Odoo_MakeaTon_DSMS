"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { EChart } from "../../../components/reports/EChart";
import { api } from "../../../lib/api";

type Branch = {
  id: string;
  code: string;
  name: string;
  is_primary: boolean;
  address: string | null;
  lat: number | null;
  lon: number | null;
  phone: string | null;
  email: string | null;
  service_areas: string[];
  available_categories: string[];
  active: boolean;
};

type BranchMetric = {
  branch_id: string;
  code: string;
  name: string;
  active: boolean;
  enquiries_count: number;
  converted_enquiries: number;
  conversion_rate_pct: number;
  active_enrollments: number;
  invoiced_paise: number;
  collected_paise: number;
  receivables_paise: number;
  operating_expenses_paise: number;
  profitability_paise: number;
  vehicles_count: number;
  instructors_count: number;
  instructor_utilization_pct: number;
  fleet_utilization_pct: number;
  training_capacity_lessons: number;
  lessons_total: number;
  lessons_completed: number;
  completion_rate_pct: number;
  simulator_sessions: number;
};

type MonthlyGrowthRow = {
  month: string;
  branch_id: string;
  branch_name: string;
  revenue_paise: number;
  expenses_paise: number;
  enquiries_count: number;
  enrollments_count: number;
};

type AnalyticsResponse = {
  consolidated: {
    enquiries_count: number;
    converted_enquiries: number;
    conversion_rate_pct: number;
    active_enrollments: number;
    invoiced_paise: number;
    collected_paise: number;
    receivables_paise: number;
    operating_expenses_paise: number;
    profitability_paise: number;
    completion_rate_pct: number;
  };
  branches: BranchMetric[];
  monthly_growth: MonthlyGrowthRow[];
};

const paise = (v: number) => `₹${(v / 100).toLocaleString("en-IN")}`;

export default function BranchesPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school ?? null;
  const enabled = Boolean(school?.enabled_extensions.includes("multi_branch"));
  const selectedBranchId = workspace?.workspace_preferences.selected_branch_id ?? null;

  const [branches, setBranches] = useState<Branch[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [analytics, setAnalytics] = useState<AnalyticsResponse | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const [showCreate, setShowCreate] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [serviceAreasText, setServiceAreasText] = useState("");

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    setError("");
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: "12",
      });
      if (q.trim()) params.set("q", q.trim());
      if (statusFilter === "active") params.set("active", "true");
      if (statusFilter === "inactive") params.set("active", "false");

      const [bRes, aRes] = await Promise.all([
        api<{ items: Branch[]; total: number }>(
          `/schools/${school.id}/branches?${params.toString()}`,
        ),
        api<AnalyticsResponse>(`/schools/${school.id}/branches/analytics`),
      ]);
      setBranches(bRes.items);
      setTotal(bRes.total);
      setAnalytics(aRes);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [school, enabled, page, q, statusFilter]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  async function createBranch(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches`, {
        code,
        name,
        address: address || null,
        phone: phone || null,
        service_areas: serviceAreasText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setCode("");
      setName("");
      setAddress("");
      setPhone("");
      setServiceAreasText("");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const displayedMetrics = useMemo(() => {
    if (!analytics) return [];
    if (!selectedBranchId) return analytics.branches;
    const filtered = analytics.branches.filter((b) => b.branch_id === selectedBranchId);
    return filtered.length > 0 ? filtered : analytics.branches;
  }, [analytics, selectedBranchId]);

  const revenueChartOption = useMemo(() => {
    const names = displayedMetrics.map((b) => b.name);
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: ["Collected Revenue", "Operating Expenses", "Net Profitability"] },
      xAxis: { type: "category" as const, data: names },
      yAxis: { type: "value" as const, name: "₹" },
      series: [
        {
          name: "Collected Revenue",
          type: "bar" as const,
          data: displayedMetrics.map((b) => Math.round(b.collected_paise / 100)),
        },
        {
          name: "Operating Expenses",
          type: "bar" as const,
          data: displayedMetrics.map((b) => Math.round(b.operating_expenses_paise / 100)),
        },
        {
          name: "Net Profitability",
          type: "bar" as const,
          data: displayedMetrics.map((b) => Math.round(b.profitability_paise / 100)),
        },
      ],
    };
  }, [displayedMetrics]);

  const utilizationChartOption = useMemo(() => {
    const names = displayedMetrics.map((b) => b.name);
    return {
      tooltip: { trigger: "axis" as const },
      legend: {
        data: ["Conversion %", "Instructor Utilization %", "Fleet Utilization %"],
      },
      xAxis: { type: "category" as const, data: names },
      yAxis: { type: "value" as const, max: 100, name: "%" },
      series: [
        {
          name: "Conversion %",
          type: "bar" as const,
          data: displayedMetrics.map((b) => b.conversion_rate_pct),
        },
        {
          name: "Instructor Utilization %",
          type: "bar" as const,
          data: displayedMetrics.map((b) => b.instructor_utilization_pct),
        },
        {
          name: "Fleet Utilization %",
          type: "bar" as const,
          data: displayedMetrics.map((b) => b.fleet_utilization_pct),
        },
      ],
    };
  }, [displayedMetrics]);

  const growthChartOption = useMemo(() => {
    if (!analytics) return null;
    const rows = selectedBranchId
      ? analytics.monthly_growth.filter((r) => r.branch_id === selectedBranchId)
      : analytics.monthly_growth;
    const months = Array.from(new Set(rows.map((r) => r.month))).sort();
    const byBranch = new Map<string, Map<string, number>>();
    for (const r of rows) {
      if (!byBranch.has(r.branch_name)) byBranch.set(r.branch_name, new Map());
      byBranch.get(r.branch_name)!.set(r.month, Math.round(r.revenue_paise / 100));
    }
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: Array.from(byBranch.keys()) },
      xAxis: { type: "category" as const, data: months },
      yAxis: { type: "value" as const, name: "₹" },
      series: Array.from(byBranch.entries()).map(([bName, mMap]) => ({
        name: bName,
        type: "line" as const,
        smooth: true,
        data: months.map((m) => mMap.get(m) ?? 0),
      })),
    };
  }, [analytics, selectedBranchId]);

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Multi-Branch Operations</h1>
        <p className="text-sm text-muted">
          Enable Multi-Branch Operations in Settings → Extensions to manage
          branches, resource transfers, and comparative branch analytics.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Branches &amp; comparative analytics</h1>
          <p className="text-sm text-muted">
            Physical locations, resource allocation, transfers, and branch performance.
          </p>
        </div>
        <button type="button" className="btn-primary text-xs" onClick={() => setShowCreate(true)}>
          Add branch
        </button>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      {analytics ? (
        <section className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Active enrollments</span>
            <strong className="text-xl">{analytics.consolidated.active_enrollments}</strong>
            <span className="text-xs text-muted">
              {analytics.consolidated.converted_enquiries}/{analytics.consolidated.enquiries_count} enquiries ({analytics.consolidated.conversion_rate_pct}%)
            </span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Invoiced</span>
            <strong className="text-xl">{paise(analytics.consolidated.invoiced_paise)}</strong>
            <span className="text-xs text-muted">
              Receivables: {paise(analytics.consolidated.receivables_paise)}
            </span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Collected revenue</span>
            <strong className="text-xl">{paise(analytics.consolidated.collected_paise)}</strong>
            <span className="text-xs text-muted">Across {analytics.branches.length} branches</span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Operating expenses</span>
            <strong className="text-xl">{paise(analytics.consolidated.operating_expenses_paise)}</strong>
            <span className="text-xs text-muted">Fleet &amp; branch costs</span>
          </div>
          <div className="panel grid gap-1">
            <span className="text-xs text-muted">Net branch profitability</span>
            <strong className="text-xl">{paise(analytics.consolidated.profitability_paise)}</strong>
            <span className="text-xs text-muted">
              Lesson completion: {analytics.consolidated.completion_rate_pct}%
            </span>
          </div>
        </section>
      ) : null}

      {analytics && displayedMetrics.length > 0 ? (
        <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="panel grid gap-2">
            <h2 className="text-sm font-semibold">Revenue, expenses &amp; profitability</h2>
            <EChart option={revenueChartOption} height={260} />
          </div>
          <div className="panel grid gap-2">
            <h2 className="text-sm font-semibold">Conversion &amp; resource utilization</h2>
            <EChart option={utilizationChartOption} height={260} />
          </div>
          {growthChartOption ? (
            <div className="panel grid gap-2">
              <h2 className="text-sm font-semibold">6-month revenue growth by branch</h2>
              <EChart option={growthChartOption} height={260} />
            </div>
          ) : null}
        </section>
      ) : null}

      <section className="panel grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">Branch directory ({total})</h2>
          <div className="flex flex-wrap gap-2">
            <input
              type="search"
              placeholder="Search name, code, or address..."
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              className="text-xs min-h-9"
            />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as "all" | "active" | "inactive");
                setPage(1);
              }}
              className="text-xs min-h-9"
            >
              <option value="all">All statuses</option>
              <option value="active">Active only</option>
              <option value="inactive">Inactive only</option>
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {branches.map((b) => {
            const metric = analytics?.branches.find((m) => m.branch_id === b.id);
            return (
              <div key={b.id} className="rounded-xl border border-border p-4 grid gap-2 text-sm bg-[var(--card)]">
                <div className="flex items-center justify-between gap-2">
                  <strong className="truncate">{b.name}</strong>
                  <span className={`badge ${b.active ? "badge-success" : "badge-neutral"}`}>
                    {b.code}
                  </span>
                </div>
                <p className="text-xs text-muted">{b.address || "No address set"}</p>
                <div className="text-xs text-muted flex flex-wrap gap-2">
                  <span>Areas: {b.service_areas.join(", ") || "—"}</span>
                </div>
                {metric ? (
                  <div className="grid grid-cols-2 gap-1.5 text-xs pt-2 border-t border-border">
                    <span>Active learners: <strong>{metric.active_enrollments}</strong></span>
                    <span>Conversion: <strong>{metric.conversion_rate_pct}%</strong></span>
                    <span>Vehicles: <strong>{metric.vehicles_count}</strong></span>
                    <span>Instructors: <strong>{metric.instructors_count}</strong></span>
                    <span>Collected: <strong>{paise(metric.collected_paise)}</strong></span>
                    <span>Capacity: <strong>{metric.training_capacity_lessons}</strong>/mo</span>
                  </div>
                ) : null}
                <div className="pt-2 flex justify-end">
                  <Link href={`/branches/${b.id}`} className="btn-secondary text-xs">
                    Manage branch
                  </Link>
                </div>
              </div>
            );
          })}
          {branches.length === 0 ? (
            <p className="text-sm text-muted col-span-3">
              No branches match your search criteria.
            </p>
          ) : null}
        </div>

        {total > 12 ? (
          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              className="btn-secondary text-xs"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </button>
            <span className="text-xs text-muted">
              Page {page} of {Math.max(1, Math.ceil(total / 12))}
            </span>
            <button
              type="button"
              className="btn-secondary text-xs"
              disabled={page * 12 >= total}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        ) : null}
      </section>

      {analytics ? (
        <section className="panel grid gap-3">
          <h2 className="text-base font-semibold">Comparative branch performance</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-2 pr-3">Branch</th>
                  <th className="py-2 pr-3">Enquiries (Conv)</th>
                  <th className="py-2 pr-3">Active learners</th>
                  <th className="py-2 pr-3">Fleet / Inst</th>
                  <th className="py-2 pr-3">Inst / Fleet Util</th>
                  <th className="py-2 pr-3">Collected</th>
                  <th className="py-2 pr-3">Expenses</th>
                  <th className="py-2 pr-3">Profitability</th>
                </tr>
              </thead>
              <tbody>
                {displayedMetrics.map((r) => (
                  <tr key={r.branch_id} className="border-b border-border">
                    <td className="py-2 pr-3 font-medium">
                      <Link href={`/branches/${r.branch_id}`} className="hover:underline">
                        {r.name}
                      </Link>
                    </td>
                    <td className="py-2 pr-3">
                      {r.enquiries_count} ({r.conversion_rate_pct}%)
                    </td>
                    <td className="py-2 pr-3">{r.active_enrollments}</td>
                    <td className="py-2 pr-3">
                      {r.vehicles_count} veh / {r.instructors_count} inst
                    </td>
                    <td className="py-2 pr-3">
                      {r.instructor_utilization_pct}% / {r.fleet_utilization_pct}%
                    </td>
                    <td className="py-2 pr-3">{paise(r.collected_paise)}</td>
                    <td className="py-2 pr-3">{paise(r.operating_expenses_paise)}</td>
                    <td className="py-2 pr-3 font-semibold">{paise(r.profitability_paise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {showCreate ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form onSubmit={createBranch} className="panel w-full max-w-md grid gap-3">
            <h2 className="text-base font-semibold">Add branch</h2>
            <label className="grid gap-1 text-xs">
              Code
              <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="VYT" required />
            </label>
            <label className="grid gap-1 text-xs">
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Vyttila Branch" required />
            </label>
            <label className="grid gap-1 text-xs">
              Address
              <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Vyttila Hub, Kochi" />
            </label>
            <label className="grid gap-1 text-xs">
              Phone
              <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+914842345678" />
            </label>
            <label className="grid gap-1 text-xs">
              Service areas (comma-separated)
              <input value={serviceAreasText} onChange={(e) => setServiceAreasText(e.target.value)} placeholder="Vyttila, Kadavanthra, Palarivattom" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setShowCreate(false)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                {busy ? "Creating..." : "Create branch"}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
