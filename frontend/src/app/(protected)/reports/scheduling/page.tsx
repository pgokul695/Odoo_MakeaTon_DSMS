"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { EChart } from "../../../../components/reports/EChart";
import {
  ReportMeta,
  ReportsShell,
  useReportFilters,
} from "../../../../components/reports/ReportsShell";
import { api } from "../../../../lib/api";

type SchedulingPayload = {
  meta: ReportMeta;
  summary: {
    total_lessons: number;
    completed: number;
    cancelled: number;
    no_shows: number;
    cancellation_rate_pct: number | null;
    recovery_cases: number;
    woman_preference_lessons?: number;
    preference_fulfilled_pct?: number | null;
    unfulfilled_strict_requests?: number;
    active_woman_instructors?: number;
    total_active_instructors?: number;
  };
  preference_capacity?: {
    woman_preference_lessons: number;
    strict_woman_lessons: number;
    fulfilled_count: number;
    fulfilled_pct: number | null;
    unfulfilled_strict_requests: number;
    active_woman_instructors: number;
    total_active_instructors: number;
  };
  heatmap: Array<{ dow: number; hour: number; count: number }>;
  by_status: Array<{ name: string; value: number }>;
  by_category: Array<{ name: string; value: number }>;
  completed_trend: Array<{ date: string; value: number }>;
};

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const HOURS = Array.from({ length: 15 }, (_, i) => i + 6); // 06..20

export default function SchedulingReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<SchedulingPayload | null>(null);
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
      api<SchedulingPayload>(`/schools/${school.id}/reports/scheduling?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  const hmPoints = (data?.heatmap || [])
    .filter((h) => h.hour >= 6 && h.hour <= 20)
    .map((h) => [h.hour - 6, h.dow, h.count]);
  const hmMax = Math.max(1, ...hmPoints.map((p) => p[2]));

  return (
    <ReportsShell
      activeTab="scheduling"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Link href="/schedule" className="panel grid gap-1">
              <span className="text-xs text-muted">Total lessons</span>
              <span className="text-xl font-bold">{data.summary.total_lessons}</span>
            </Link>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Completed</span>
              <span className="text-xl font-bold">{data.summary.completed}</span>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Cancellation rate</span>
              <span className="text-xl font-bold">
                {data.summary.cancellation_rate_pct !== null ? `${data.summary.cancellation_rate_pct}%` : "Unavailable"}
              </span>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Recovery cases</span>
              <span className="text-xl font-bold">{data.summary.recovery_cases}</span>
            </div>
          </div>

          {data.preference_capacity && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="panel grid gap-1">
                <span className="text-xs text-muted">Woman-preference lessons</span>
                <span className="text-xl font-bold">
                  {data.preference_capacity.woman_preference_lessons}
                </span>
              </div>
              <div className="panel grid gap-1">
                <span className="text-xs text-muted">Preferences fulfilled</span>
                <span className="text-xl font-bold">
                  {data.preference_capacity.fulfilled_pct !== null
                    ? `${data.preference_capacity.fulfilled_pct}%`
                    : "Unavailable"}
                </span>
              </div>
              <div className="panel grid gap-1">
                <span className="text-xs text-muted">Unfulfilled strict requests</span>
                <span className="text-xl font-bold">
                  {data.preference_capacity.unfulfilled_strict_requests}
                </span>
              </div>
              <div className="panel grid gap-1">
                <span className="text-xs text-muted">Active woman instructors</span>
                <span className="text-xl font-bold">
                  {data.preference_capacity.active_woman_instructors} /{" "}
                  {data.preference_capacity.total_active_instructors}
                </span>
              </div>
            </div>
          )}

          <EChart
            title="Day-of-week × Hour demand heatmap"
            subtitle="Click any cell to open the Schedule workspace"
            exportName="scheduling-heatmap"
            height={320}
            empty={hmPoints.length === 0}
            onChartClick={() => router.push("/schedule")}
            option={{
              tooltip: { position: "top" },
              grid: { left: 48, right: 20, top: 20, bottom: 50 },
              xAxis: { type: "category", data: HOURS.map((h) => `${h}:00`), splitArea: { show: true } },
              yAxis: { type: "category", data: DAYS, splitArea: { show: true } },
              visualMap: { min: 0, max: hmMax, calculable: true, orient: "horizontal", left: "center", bottom: 0 },
              series: [{ name: "Lessons", type: "heatmap", data: hmPoints, label: { show: hmPoints.length <= 45 } }],
            }}
          />

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Completed lessons trend"
              exportName="completed-lessons-trend"
              empty={data.completed_trend.length === 0}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.completed_trend.map((d) => d.date) },
                yAxis: { type: "value" },
                series: [{ name: "Completed", type: "line", smooth: true, data: data.completed_trend.map((d) => d.value) }],
              }}
            />
            <EChart
              title="Demand by vehicle category"
              exportName="scheduling-category"
              empty={data.by_category.length === 0}
              option={{
                tooltip: { trigger: "item" },
                legend: { bottom: 0 },
                series: [{ type: "pie", radius: ["45%", "70%"], data: data.by_category }],
              }}
            />
          </div>
        </div>
      )}
    </ReportsShell>
  );
}
