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

type InstructorMetric = {
  instructor_id: string;
  name: string;
  engagement_status: string;
  assigned_learners: number;
  booked_lessons: number;
  completed_lessons: number;
  cancelled_lessons: number;
  completed_hours: number;
  compensation_paise: number | null;
};

type InstructorsPayload = {
  meta: ReportMeta;
  items: InstructorMetric[];
};

export default function InstructorsReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<InstructorsPayload | null>(null);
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
      api<InstructorsPayload>(`/schools/${school.id}/reports/instructors?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  const topItems = (data?.items || []).slice(0, 15);

  return (
    <ReportsShell
      activeTab="instructors"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          <EChart
            title="Instructor completed hours & booked vs completed lessons"
            subtitle="Utilization is not equivalent to teaching quality; click a bar to open the instructor workspace"
            exportName="instructor-workload"
            height={Math.max(260, topItems.length * 32)}
            empty={topItems.length === 0}
            onChartClick={(params: unknown) => {
              const p = params as { dataIndex?: number };
              if (typeof p?.dataIndex === "number" && topItems[p.dataIndex]) {
                router.push(`/instructors/${topItems[p.dataIndex].instructor_id}`);
              }
            }}
            option={{
              tooltip: { trigger: "axis" },
              legend: { bottom: 0 },
              xAxis: { type: "value" },
              yAxis: { type: "category", data: topItems.map((i) => i.name).reverse() },
              series: [
                { name: "Completed lessons", type: "bar", data: topItems.map((i) => i.completed_lessons).reverse() },
                { name: "Booked lessons", type: "bar", data: topItems.map((i) => i.booked_lessons).reverse() },
              ],
            }}
          />

          <section className="panel p-0 overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                  <th className="p-3">Instructor</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Assigned learners</th>
                  <th className="p-3">Booked</th>
                  <th className="p-3">Completed</th>
                  <th className="p-3">Cancelled</th>
                  <th className="p-3">Hours</th>
                  <th className="p-3">Compensation</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((i) => (
                  <tr key={i.instructor_id} className="border-b border-[var(--border)] last:border-0 hover:bg-[var(--surface-hover)]">
                    <td className="p-3 font-medium">
                      <Link href={`/instructors/${i.instructor_id}`} className="hover:underline">
                        {i.name}
                      </Link>
                    </td>
                    <td className="p-3"><StatusBadge status={i.engagement_status} /></td>
                    <td className="p-3">{i.assigned_learners}</td>
                    <td className="p-3">{i.booked_lessons}</td>
                    <td className="p-3">{i.completed_lessons}</td>
                    <td className="p-3">{i.cancelled_lessons}</td>
                    <td className="p-3">{i.completed_hours} h</td>
                    <td className="p-3">{i.compensation_paise !== null ? fmtInrPaise(i.compensation_paise) : "Restricted"}</td>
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
