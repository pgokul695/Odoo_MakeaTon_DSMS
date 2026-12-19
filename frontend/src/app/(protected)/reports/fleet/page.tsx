"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { EChart } from "../../../../components/reports/EChart";
import {
  fmtInrPaise,
  ReportMeta,
  ReportsShell,
  useReportFilters,
} from "../../../../components/reports/ReportsShell";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type FleetMetric = {
  vehicle_id: string;
  fleet_code: string;
  registration_number: string;
  category: string;
  transmission: string;
  operational_status: string;
  compliance_status: string;
  completed_lessons: number;
  fuel_paise: number;
  maintenance_paise: number;
  incidents: number;
};

type FleetPayload = {
  meta: ReportMeta;
  garage_enabled: boolean;
  garage_summary: { open_work_orders: number; low_stock_parts: number } | null;
  items: FleetMetric[];
};

export default function FleetReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<FleetPayload | null>(null);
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
      api<FleetPayload>(`/schools/${school.id}/reports/fleet?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  const topVehicles = (data?.items || []).slice(0, 15);

  return (
    <ReportsShell
      activeTab="fleet"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          {data.garage_enabled && data.garage_summary && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Link href="/garage" className="panel grid gap-1">
                <span className="text-xs text-muted">Open garage work orders</span>
                <span className="text-xl font-bold">{data.garage_summary.open_work_orders}</span>
              </Link>
              <Link href="/garage" className="panel grid gap-1">
                <span className="text-xs text-muted">Low-stock spare parts</span>
                <span className="text-xl font-bold">{data.garage_summary.low_stock_parts}</span>
              </Link>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Completed lessons by vehicle"
              exportName="fleet-utilization"
              empty={topVehicles.length === 0}
              onChartClick={(params: unknown) => {
                const p = params as { dataIndex?: number };
                if (typeof p?.dataIndex === "number" && topVehicles[p.dataIndex]) {
                  router.push(`/fleet/${topVehicles[p.dataIndex].vehicle_id}`);
                }
              }}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: topVehicles.map((v) => v.fleet_code) },
                yAxis: { type: "value" },
                series: [{ name: "Lessons", type: "bar", data: topVehicles.map((v) => v.completed_lessons) }],
              }}
            />

            <EChart
              title="Recorded fuel vs maintenance spend (INR)"
              exportName="fleet-expenses"
              empty={topVehicles.every((v) => v.fuel_paise === 0 && v.maintenance_paise === 0)}
              option={{
                tooltip: { trigger: "axis" },
                legend: { bottom: 0 },
                xAxis: { type: "category", data: topVehicles.map((v) => v.fleet_code) },
                yAxis: { type: "value" },
                series: [
                  { name: "Fuel (₹)", type: "bar", stack: "cost", data: topVehicles.map((v) => Math.round(v.fuel_paise / 100)) },
                  { name: "Maintenance (₹)", type: "bar", stack: "cost", data: topVehicles.map((v) => Math.round(v.maintenance_paise / 100)) },
                ],
              }}
            />
          </div>

          <section className="panel p-0 overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                  <th className="p-3">Vehicle</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Compliance</th>
                  <th className="p-3">Completed lessons</th>
                  <th className="p-3">Fuel</th>
                  <th className="p-3">Maintenance</th>
                  <th className="p-3">Incidents</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((v) => (
                  <tr key={v.vehicle_id} className="border-b border-[var(--border)] last:border-0 hover:bg-[var(--surface-hover)]">
                    <td className="p-3 font-medium">
                      <Link href={`/fleet/${v.vehicle_id}`} className="hover:underline">
                        {v.fleet_code} ({v.registration_number})
                      </Link>
                    </td>
                    <td className="p-3"><StatusBadge status={v.operational_status} /></td>
                    <td className="p-3"><StatusBadge status={v.compliance_status} /></td>
                    <td className="p-3">{v.completed_lessons}</td>
                    <td className="p-3">{fmtInrPaise(v.fuel_paise)}</td>
                    <td className="p-3">{fmtInrPaise(v.maintenance_paise)}</td>
                    <td className="p-3">{v.incidents}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </ReportsShell>
  );
}
