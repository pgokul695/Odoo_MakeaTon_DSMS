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

type AdmissionsPayload = {
  meta: ReportMeta;
  summary: {
    total_enquiries: number;
    converted_enquiries: number;
    conversion_rate_pct: number | null;
    referral_enquiries: number;
    referral_conversion_pct: number | null;
    interest_form_enquiries: number;
    interest_form_conversion_pct: number | null;
    overdue_followups_current: number;
  };
  enquiries_trend: Array<{ date: string; value: number }>;
  enrollments_trend: Array<{ date: string; value: number }>;
  by_source: Array<{ source: string; enquiries: number; converted: number; conversion_rate_pct: number }>;
  interest_forms: Array<{
    form_id: string;
    title: string;
    campaign_name: string | null;
    enquiries: number;
    converted: number;
    conversion_rate_pct: number;
  }>;
};

export default function AdmissionsReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString, updateFilter } = useReportFilters();
  const [source, setSource] = useState("all");
  const qs = `${queryString()}&source=${encodeURIComponent(source)}`;

  const [data, setData] = useState<AdmissionsPayload | null>(null);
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
      api<AdmissionsPayload>(`/schools/${school.id}/reports/admissions?${qs}`)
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
      activeTab="admissions"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
      extraFilters={
        <select
          aria-label="Filter by source"
          value={source}
          onChange={(e) => {
            setSource(e.target.value);
            updateFilter({ source: e.target.value });
          }}
          className="w-auto text-sm"
        >
          <option value="all">All sources</option>
          <option value="public_interest_form">Public interest form</option>
          <option value="walk_in">Walk-in</option>
          <option value="phone">Phone</option>
          <option value="referral">Referral</option>
        </select>
      }
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Link href="/enquiries" className="panel grid gap-1">
              <span className="text-xs text-muted">Cohort enquiries</span>
              <span className="text-xl font-bold">{data.summary.total_enquiries}</span>
            </Link>
            <Link href="/enrollments" className="panel grid gap-1">
              <span className="text-xs text-muted">Cohort conversion</span>
              <span className="text-xl font-bold">
                {data.summary.conversion_rate_pct !== null ? `${data.summary.conversion_rate_pct}%` : "Unavailable"}
              </span>
            </Link>
            <Link href="/referrals" className="panel grid gap-1">
              <span className="text-xs text-muted">Referral conversion</span>
              <span className="text-xl font-bold">
                {data.summary.referral_conversion_pct !== null ? `${data.summary.referral_conversion_pct}%` : "Unavailable"}
              </span>
            </Link>
            <Link href="/enquiries?overdue=1" className="panel grid gap-1">
              <span className="text-xs text-muted">Overdue follow-ups</span>
              <span className="text-xl font-bold">{data.summary.overdue_followups_current}</span>
            </Link>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Enquiries & enrollments over time"
              exportName="admissions-trend"
              empty={data.enquiries_trend.length === 0 && data.enrollments_trend.length === 0}
              option={{
                tooltip: { trigger: "axis" },
                legend: { bottom: 0 },
                xAxis: { type: "category", data: data.enquiries_trend.map((d) => d.date) },
                yAxis: { type: "value" },
                series: [
                  { name: "Enquiries", type: "line", smooth: true, data: data.enquiries_trend.map((d) => d.value) },
                  { name: "Enrollments", type: "line", smooth: true, data: data.enrollments_trend.map((d) => d.value) },
                ],
              }}
            />

            <EChart
              title="Conversion rate by acquisition source (%)"
              exportName="source-conversion"
              empty={data.by_source.length === 0}
              onChartClick={() => router.push("/enquiries")}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.by_source.map((s) => s.source.replaceAll("_", " ")) },
                yAxis: { type: "value", max: 100 },
                series: [{ name: "Conversion %", type: "bar", data: data.by_source.map((s) => s.conversion_rate_pct) }],
              }}
            />
          </div>

          <section className="panel grid gap-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Public interest forms & campaigns</h2>
              <Link href="/enquiries?tab=forms" className="btn-secondary text-xs">
                Manage forms
              </Link>
            </div>
            {data.interest_forms.length === 0 ? (
              <p className="text-sm text-muted">No interest form enquiries in this period.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                      <th className="p-2.5">Form</th>
                      <th className="p-2.5">Campaign</th>
                      <th className="p-2.5">Enquiries</th>
                      <th className="p-2.5">Converted</th>
                      <th className="p-2.5">Conversion %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.interest_forms.map((f) => (
                      <tr key={f.form_id} className="border-b border-[var(--border)] last:border-0">
                        <td className="p-2.5 font-medium">{f.title}</td>
                        <td className="p-2.5 text-muted">{f.campaign_name || "General"}</td>
                        <td className="p-2.5">{f.enquiries}</td>
                        <td className="p-2.5">{f.converted}</td>
                        <td className="p-2.5">{f.conversion_rate_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </ReportsShell>
  );
}
