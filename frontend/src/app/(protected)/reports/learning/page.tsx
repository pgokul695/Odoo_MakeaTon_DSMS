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

type LearningPayload = {
  meta: ReportMeta;
  summary: {
    mock_test_avg_pct: number | null;
    school_ready_learners: number;
    official_tests_recorded: number;
    official_pass_rate_pct: number | null;
  };
  competency_breakdown: Array<{
    competency: string;
    vehicle_category: string;
    proficiency: string;
    count: number;
  }>;
  licence_stages: Array<{ stage: string; count: number }>;
};

export default function LearningReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const qs = queryString();

  const [data, setData] = useState<LearningPayload | null>(null);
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
      api<LearningPayload>(`/schools/${school.id}/reports/learning?${qs}`)
        .then((res) => alive && setData(res))
        .catch((e) => alive && setError((e as Error).message))
        .finally(() => alive && setLoading(false));
    }, 0);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [school, qs, tick]);

  const bySkill = new Map<string, { proficient: number; developing: number }>();
  for (const row of data?.competency_breakdown || []) {
    const key = `${row.competency} (${row.vehicle_category})`;
    const cur = bySkill.get(key) || { proficient: 0, developing: 0 };
    if (["PROFICIENT", "INDEPENDENT", "COMPLETED"].includes(row.proficiency.toUpperCase())) {
      cur.proficient += row.count;
    } else {
      cur.developing += row.count;
    }
    bySkill.set(key, cur);
  }
  const skillNames = Array.from(bySkill.keys()).slice(0, 12);

  return (
    <ReportsShell
      activeTab="learning"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Link href="/learning" className="panel grid gap-1">
              <span className="text-xs text-muted">Mock test average</span>
              <span className="text-xl font-bold">
                {data.summary.mock_test_avg_pct !== null ? `${data.summary.mock_test_avg_pct}%` : "Unavailable"}
              </span>
            </Link>
            <Link href="/learning" className="panel grid gap-1">
              <span className="text-xs text-muted">School readiness (Ready)</span>
              <span className="text-xl font-bold">{data.summary.school_ready_learners}</span>
            </Link>
            <Link href="/licences" className="panel grid gap-1">
              <span className="text-xs text-muted">Official tests recorded</span>
              <span className="text-xl font-bold">{data.summary.official_tests_recorded}</span>
            </Link>
            <Link href="/licences" className="panel grid gap-1">
              <span className="text-xs text-muted">Official pass rate (excl. simulated)</span>
              <span className="text-xl font-bold">
                {data.summary.official_pass_rate_pct !== null ? `${data.summary.official_pass_rate_pct}%` : "Unavailable"}
              </span>
            </Link>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Competency assessment breakdown"
              subtitle="Scoped by course curriculum & vehicle category"
              exportName="competency-breakdown"
              empty={skillNames.length === 0}
              onChartClick={() => router.push("/learning")}
              option={{
                tooltip: { trigger: "axis" },
                legend: { bottom: 0 },
                xAxis: { type: "value" },
                yAxis: { type: "category", data: skillNames.slice().reverse() },
                series: [
                  {
                    name: "Proficient",
                    type: "bar",
                    stack: "s",
                    data: skillNames.map((s) => bySkill.get(s)?.proficient || 0).reverse(),
                  },
                  {
                    name: "Needs practice",
                    type: "bar",
                    stack: "s",
                    data: skillNames.map((s) => bySkill.get(s)?.developing || 0).reverse(),
                  },
                ],
              }}
            />

            <EChart
              title="Licence application stage funnel"
              exportName="licence-stages"
              empty={data.licence_stages.length === 0}
              onChartClick={() => router.push("/licences")}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.licence_stages.map((s) => s.stage) },
                yAxis: { type: "value" },
                series: [{ name: "Learners", type: "bar", data: data.licence_stages.map((s) => s.count) }],
              }}
            />
          </div>
        </div>
      )}
    </ReportsShell>
  );
}
