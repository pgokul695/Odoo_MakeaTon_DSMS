"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { EChart } from "../../../../components/reports/EChart";
import {
  ReportMeta,
  ReportsShell,
  useReportFilters,
} from "../../../../components/reports/ReportsShell";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type RoutingPayload = {
  meta: ReportMeta;
  summary: {
    total_proposals: number;
    comparable_proposals: number;
    baseline_empty_km: number;
    optimized_empty_km: number;
    empty_km_saved: number;
    empty_km_reduction_pct: number | null;
    estimated_fuel_savings_inr: number;
  };
  runs: Array<{
    id: string;
    target_date: string;
    status: string;
    baseline_empty_km: number;
    optimized_empty_km: number;
    saved_km: number;
    baseline_empty_minutes: number;
    optimized_empty_minutes: number;
    baseline_served: number;
    optimized_served: number;
    equivalent_workload: boolean;
  }>;
};

export default function RoutingReportPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<RoutingPayload | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    const t = setTimeout(() => {
      setLoading(true);
      setError("");
      api<RoutingPayload>(`/schools/${school.id}/reports/routing?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  const comparable = (data?.runs || []).filter((r) => r.equivalent_workload);

  return (
    <ReportsShell
      activeTab="routing"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Empty travel saved (comparable)</span>
              <span className="text-xl font-bold">{data.summary.empty_km_saved} km</span>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Deadhead reduction</span>
              <span className="text-xl font-bold">
                {data.summary.empty_km_reduction_pct !== null ? `${data.summary.empty_km_reduction_pct}%` : "Unavailable"}
              </span>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Est. fuel savings (estimate)</span>
              <span className="text-xl font-bold">₹{data.summary.estimated_fuel_savings_inr.toLocaleString("en-IN")}</span>
            </div>
            <Link href="/route-preview" className="panel grid gap-1">
              <span className="text-xs text-muted">Comparable optimization runs</span>
              <span className="text-xl font-bold">
                {data.summary.comparable_proposals} / {data.summary.total_proposals}
              </span>
            </Link>
          </div>

          <EChart
            title="Baseline vs optimized empty travel (km)"
            subtitle="Only equivalent-workload proposals are compared in aggregate savings"
            exportName="route-efficiency"
            empty={comparable.length === 0}
            emptyMessage="No comparable route optimization proposals recorded in this period."
            option={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              xAxis: { type: "category", data: comparable.map((r) => r.target_date) },
              yAxis: { type: "value" },
              series: [
                { name: "Baseline (km)", type: "bar", data: comparable.map((r) => r.baseline_empty_km) },
                { name: "Optimized (km)", type: "bar", data: comparable.map((r) => r.optimized_empty_km) },
              ],
            }}
          />

          <div className="flex items-center justify-between">
            <button
              type="button"
              className="btn-secondary text-xs"
              onClick={() => setShowAdvanced((v) => !v)}
            >
              {showAdvanced ? "Hide" : "Show"} advanced optimization diagnostics
            </button>
            <Link href="/route-preview" className="btn-secondary text-xs">
              Open route optimizer & benchmarks
            </Link>
          </div>

          {showAdvanced && (
            <section className="panel p-0 overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                    <th className="p-3">Date</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Served (Base / Opt)</th>
                    <th className="p-3">Baseline km</th>
                    <th className="p-3">Optimized km</th>
                    <th className="p-3">Saved</th>
                  </tr>
                </thead>
                <tbody>
                  {data.runs.map((r) => (
                    <tr key={r.id} className="border-b border-[var(--border)] last:border-0">
                      <td className="p-3">{r.target_date}</td>
                      <td className="p-3"><StatusBadge status={r.status} /></td>
                      <td className="p-3">
                        {r.baseline_served} / {r.optimized_served}
                        {!r.equivalent_workload && <span className="badge badge-warning ml-2">Workload differs</span>}
                      </td>
                      <td className="p-3">{r.baseline_empty_km} km</td>
                      <td className="p-3">{r.optimized_empty_km} km</td>
                      <td className="p-3 font-medium">{r.saved_km} km</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </div>
      )}
    </ReportsShell>
  );
}
