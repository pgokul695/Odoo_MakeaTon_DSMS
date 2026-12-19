"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { EChart } from "../../../components/reports/EChart";
import {
  InsightItem,
  InsightsPanel,
  KpiItem,
  ReportKpiCard,
  ReportMeta,
  ReportsShell,
  useReportFilters,
} from "../../../components/reports/ReportsShell";
import { api } from "../../../lib/api";

type OverviewPayload = {
  meta: ReportMeta;
  kpis: KpiItem[];
  collections_trend: Array<{ date: string; value: number }>;
  enrollments_trend: Array<{ date: string; value: number }>;
  admissions_funnel: Array<{ stage: string; count: number }>;
  course_distribution: Array<{ name: string; value: number }>;
  scheduling_summary: { total: number; completed: number; confirmed: number; cancelled: number };
  insights: InsightItem[];
};

export default function ReportsOverviewPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<OverviewPayload | null>(null);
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
      api<OverviewPayload>(`/schools/${school.id}/reports/overview?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  return (
    <ReportsShell
      activeTab="overview"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {data.kpis.map((k) => (
              <ReportKpiCard key={k.key} kpi={k} />
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Collections trend (INR)"
              subtitle="Confirmed payments received by period bucket"
              exportName="collections-trend"
              empty={data.collections_trend.length === 0}
              onChartClick={() => router.push(`/reports/finance?${qs}`)}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.collections_trend.map((d) => d.date) },
                yAxis: { type: "value" },
                series: [
                  {
                    name: "Collected (₹)",
                    type: "line",
                    smooth: true,
                    areaStyle: { opacity: 0.15 },
                    data: data.collections_trend.map((d) => Math.round(d.value / 100)),
                  },
                ],
              }}
            />

            <EChart
              title="Admissions funnel"
              subtitle="Cohort progression from enquiry to conversion"
              exportName="admissions-funnel"
              empty={data.admissions_funnel.every((f) => f.count === 0)}
              onChartClick={() => router.push(`/reports/admissions?${qs}`)}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "value" },
                yAxis: {
                  type: "category",
                  data: data.admissions_funnel.map((f) => f.stage).reverse(),
                },
                series: [
                  {
                    name: "Prospects",
                    type: "bar",
                    data: data.admissions_funnel.map((f) => f.count).reverse(),
                  },
                ],
              }}
            />

            <EChart
              title="Course enrollment share"
              subtitle="New enrollments by course"
              exportName="course-distribution"
              empty={data.course_distribution.length === 0}
              onChartClick={() => router.push("/enrollments")}
              option={{
                tooltip: { trigger: "item" },
                legend: { bottom: 0 },
                series: [
                  {
                    type: "pie",
                    radius: ["45%", "70%"],
                    data: data.course_distribution,
                  },
                ],
              }}
            />

            <EChart
              title="Lesson fulfillment breakdown"
              subtitle="Completed vs confirmed vs cancelled in selected period"
              exportName="scheduling-summary"
              empty={data.scheduling_summary.total === 0}
              onChartClick={() => router.push(`/reports/scheduling?${qs}`)}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: ["Completed", "Confirmed", "Cancelled"] },
                yAxis: { type: "value" },
                series: [
                  {
                    type: "bar",
                    data: [
                      data.scheduling_summary.completed,
                      data.scheduling_summary.confirmed,
                      data.scheduling_summary.cancelled,
                    ],
                  },
                ],
              }}
            />
          </div>

          <InsightsPanel insights={data.insights} />
        </div>
      )}
    </ReportsShell>
  );
}
