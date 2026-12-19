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
import { api } from "../../../../lib/api";

type FinancePayload = {
  meta: ReportMeta;
  summary: {
    invoiced_paise: number;
    collected_paise: number;
    refunds_paise: number;
    recorded_expenses_paise: number;
    instructor_compensation_paise: number;
    recorded_operating_surplus_paise: number;
    revenue_per_completed_lesson_paise: number | null;
    recorded_cost_per_completed_lesson_paise: number | null;
    completed_lessons: number;
  };
  collections_trend: Array<{ date: string; value: number }>;
  invoiced_trend: Array<{ date: string; value: number }>;
  by_method: Array<{ name: string; value: number }>;
  expenses_by_category: Array<{ name: string; value: number }>;
  receivables_aging: Array<{ bucket: string; amount_paise: number }>;
};

export default function FinanceReportPage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { queryString } = useReportFilters();
  const [method, setMethod] = useState("all");
  const qs = `${queryString()}&payment_method=${encodeURIComponent(method)}`;

  const [data, setData] = useState<FinancePayload | null>(null);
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
      api<FinancePayload>(`/schools/${school.id}/reports/finance?${qs}`)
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
      activeTab="finance"
      meta={data?.meta}
      loading={loading}
      error={error}
      onRefresh={refresh}
      extraFilters={
        <select
          aria-label="Filter by payment method"
          value={method}
          onChange={(e) => setMethod(e.target.value)}
          className="w-auto text-sm"
        >
          <option value="all">All payment methods</option>
          <option value="cash">Cash</option>
          <option value="upi">UPI</option>
          <option value="razorpay">Razorpay</option>
          <option value="bank_transfer">Bank transfer</option>
        </select>
      }
    >
      {data && (
        <div className="grid gap-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Link href="/finance" className="panel grid gap-1">
              <span className="text-xs text-muted">Invoiced</span>
              <span className="text-xl font-bold">{fmtInrPaise(data.summary.invoiced_paise)}</span>
            </Link>
            <Link href="/finance" className="panel grid gap-1">
              <span className="text-xs text-muted">Collected (confirmed)</span>
              <span className="text-xl font-bold">{fmtInrPaise(data.summary.collected_paise)}</span>
            </Link>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Recorded surplus (cash basis)</span>
              <span className="text-xl font-bold">{fmtInrPaise(data.summary.recorded_operating_surplus_paise)}</span>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Collected / completed lesson</span>
              <span className="text-xl font-bold">{fmtInrPaise(data.summary.revenue_per_completed_lesson_paise)}</span>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <EChart
              title="Invoiced vs collected trend (INR)"
              exportName="invoiced-vs-collected"
              empty={data.collections_trend.length === 0 && data.invoiced_trend.length === 0}
              option={{
                tooltip: { trigger: "axis" },
                legend: { bottom: 0 },
                xAxis: { type: "category", data: data.collections_trend.map((d) => d.date) },
                yAxis: { type: "value" },
                series: [
                  { name: "Collected (₹)", type: "bar", data: data.collections_trend.map((d) => Math.round(d.value / 100)) },
                  { name: "Invoiced (₹)", type: "line", smooth: true, data: data.invoiced_trend.map((d) => Math.round(d.value / 100)) },
                ],
              }}
            />

            <EChart
              title="Receivables aging (current open balance)"
              exportName="receivables-aging"
              empty={data.receivables_aging.every((b) => b.amount_paise === 0)}
              onChartClick={() => router.push("/finance")}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.receivables_aging.map((b) => b.bucket) },
                yAxis: { type: "value" },
                series: [{ name: "Outstanding (₹)", type: "bar", data: data.receivables_aging.map((b) => Math.round(b.amount_paise / 100)) }],
              }}
            />

            <EChart
              title="Payment method distribution"
              exportName="payment-methods"
              empty={data.by_method.length === 0}
              option={{
                tooltip: { trigger: "item" },
                legend: { bottom: 0 },
                series: [
                  {
                    type: "pie",
                    radius: ["45%", "70%"],
                    data: data.by_method.map((m) => ({ name: m.name, value: Math.round(m.value / 100) })),
                  },
                ],
              }}
            />

            <EChart
              title="Recorded operating expenses"
              exportName="expense-breakdown"
              empty={data.expenses_by_category.length === 0}
              onChartClick={() => router.push("/fleet")}
              option={{
                tooltip: { trigger: "axis" },
                xAxis: { type: "category", data: data.expenses_by_category.map((e) => e.name) },
                yAxis: { type: "value" },
                series: [{ name: "Expense (₹)", type: "bar", data: data.expenses_by_category.map((e) => Math.round(e.value / 100)) }],
              }}
            />
          </div>
        </div>
      )}
    </ReportsShell>
  );
}
