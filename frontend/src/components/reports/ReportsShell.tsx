"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Download,
  Info,
  Printer,
  RefreshCw,
} from "lucide-react";
import { useWorkspace } from "../WorkspaceContext";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export const REPORT_TABS = [
  { id: "overview", label: "Overview", href: "/reports" },
  { id: "admissions", label: "Admissions", href: "/reports/admissions" },
  { id: "finance", label: "Finance", href: "/reports/finance" },
  { id: "scheduling", label: "Scheduling", href: "/reports/scheduling" },
  { id: "instructors", label: "Instructors", href: "/reports/instructors" },
  { id: "fleet", label: "Fleet", href: "/reports/fleet" },
  { id: "learning", label: "Learning & licences", href: "/reports/learning" },
  { id: "routing", label: "Route efficiency", href: "/reports/routing" },
] as const;

export type ReportMeta = {
  preset: string;
  compare: string;
  timezone: string;
  grain: string;
  start_date: string;
  end_date: string;
  comp_start_date: string | null;
  comp_end_date: string | null;
  definition: string;
  basis: string;
  generated_at: string;
};

export type KpiItem = {
  key: string;
  label: string;
  value: number | null;
  previous: number | null;
  delta_pct: number | null;
  unit: string;
  drill_down_href: string;
  definition: string;
};

export type InsightItem = {
  id: string;
  severity: "high" | "medium" | "info";
  category: string;
  statement: string;
  supporting_value: string;
  period_label: string;
  basis: string;
  suggested_action: string;
  drill_down_href: string;
};

export function fmtInrPaise(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "Unavailable";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export function useReportFilters() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  const preset = searchParams.get("preset") || "last_30d";
  const compare = searchParams.get("compare") || "prev_period";
  const startDate = searchParams.get("start_date") || "";
  const endDate = searchParams.get("end_date") || "";

  function updateFilter(patch: Record<string, string>) {
    const qs = new URLSearchParams(searchParams.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) qs.set(k, v);
      else qs.delete(k);
    }
    router.replace(`${pathname}?${qs.toString()}`, { scroll: false });
  }

  function queryString() {
    const qs = new URLSearchParams({ preset, compare });
    if (preset === "custom" && startDate && endDate) {
      qs.set("start_date", startDate);
      qs.set("end_date", endDate);
    }
    return qs.toString();
  }

  return { preset, compare, startDate, endDate, updateFilter, queryString };
}

export function ReportKpiCard({ kpi }: { kpi: KpiItem }) {
  const displayVal =
    kpi.value === null
      ? "Unavailable"
      : kpi.unit === "paise"
        ? fmtInrPaise(kpi.value)
        : kpi.unit === "pct"
          ? `${kpi.value}%`
          : kpi.value.toLocaleString("en-IN");

  return (
    <Link
      href={kpi.drill_down_href}
      className="panel grid gap-1.5 hover:border-[var(--primary)]/50 transition-colors"
      title={kpi.definition}
    >
      <span className="text-xs text-muted">{kpi.label}</span>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xl font-bold tracking-tight">{displayVal}</span>
        {kpi.delta_pct !== null && (
          <span
            className={`text-xs inline-flex items-center gap-0.5 font-medium ${
              kpi.delta_pct >= 0 ? "text-success" : "text-warning"
            }`}
          >
            {kpi.delta_pct >= 0 ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
            {Math.abs(kpi.delta_pct)}%
          </span>
        )}
      </div>
      <span className="text-[11px] text-muted truncate">{kpi.definition}</span>
    </Link>
  );
}

export function InsightsPanel({ insights }: { insights: InsightItem[] }) {
  if (!insights || insights.length === 0) return null;
  return (
    <section className="panel grid gap-3">
      <h2 className="text-sm font-semibold">Actionable insights</h2>
      <div className="grid gap-2.5">
        {insights.map((ins) => (
          <div
            key={ins.id}
            className="flex flex-wrap items-start justify-between gap-3 p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-hover)]"
          >
            <div className="grid gap-1 min-w-0 flex-1">
              <div className="flex items-center gap-2 text-xs">
                {ins.severity === "high" ? (
                  <AlertTriangle size={14} className="text-danger shrink-0" />
                ) : (
                  <Info size={14} className="text-primary shrink-0" />
                )}
                <span className="font-semibold text-sm text-fg">{ins.statement}</span>
              </div>
              <p className="text-xs text-muted">
                {ins.supporting_value} · {ins.period_label} ({ins.basis}) —{" "}
                {ins.suggested_action}
              </p>
            </div>
            <Link href={ins.drill_down_href} className="btn-secondary text-xs shrink-0">
              Investigate
            </Link>
          </div>
        ))}
      </div>
    </section>
  );
}

export function ReportsShell({
  activeTab,
  meta,
  loading,
  error,
  onRefresh,
  extraFilters,
  children,
}: {
  activeTab: (typeof REPORT_TABS)[number]["id"];
  meta?: ReportMeta | null;
  loading?: boolean;
  error?: string;
  onRefresh?: () => void;
  extraFilters?: React.ReactNode;
  children: React.ReactNode;
}) {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const { preset, compare, startDate, endDate, updateFilter, queryString } = useReportFilters();

  if (!school) return null;
  const qs = queryString();

  return (
    <div className="grid gap-5">
      {/* Header & Exports */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Reports</h1>
          <p className="text-sm text-muted mt-0.5">
            {meta
              ? `${meta.start_date} to ${meta.end_date} (${meta.timezone}) · ${meta.definition}`
              : "Operational, financial, scheduling, and learning analytics."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 print:hidden">
          {onRefresh && (
            <button type="button" className="btn-secondary text-xs inline-flex items-center gap-1" onClick={onRefresh}>
              <RefreshCw size={13} /> Refresh
            </button>
          )}
          <a
            href={`${API_BASE}/schools/${school.id}/reports/export?report=${activeTab}&${qs}`}
            className="btn-secondary text-xs inline-flex items-center gap-1"
          >
            <Download size={13} /> Export CSV
          </a>
          <button
            type="button"
            className="btn-secondary text-xs inline-flex items-center gap-1"
            onClick={() => window.print()}
          >
            <Printer size={13} /> Print / PDF
          </button>
        </div>
      </div>

      {/* Horizontal Contextual Navigation */}
      <nav
        className="flex flex-wrap gap-1.5 border-b border-[var(--border)] pb-2 overflow-x-auto print:hidden"
        aria-label="Report destinations"
      >
        {REPORT_TABS.map((t) => {
          const active = t.id === activeTab;
          return (
            <Link
              key={t.id}
              href={`${t.href}?${qs}`}
              className={active ? "btn-primary text-xs" : "btn-secondary text-xs"}
            >
              {t.label}
            </Link>
          );
        })}
      </nav>

      {/* Shared Reporting Filter Toolbar */}
      <div className="panel py-3 flex flex-wrap items-center gap-2 print:hidden">
        <select
          aria-label="Date range"
          value={preset}
          onChange={(e) => updateFilter({ preset: e.target.value })}
          className="w-auto text-sm"
        >
          <option value="today">Today</option>
          <option value="last_7d">Last 7 days</option>
          <option value="last_30d">Last 30 days</option>
          <option value="this_month">This month</option>
          <option value="prev_month">Previous month</option>
          <option value="this_quarter">This quarter</option>
          <option value="this_year">This year</option>
          <option value="custom">Custom range</option>
        </select>

        {preset === "custom" && (
          <>
            <input
              type="date"
              aria-label="Start date"
              value={startDate}
              onChange={(e) => updateFilter({ start_date: e.target.value })}
              className="w-auto text-sm"
            />
            <input
              type="date"
              aria-label="End date"
              value={endDate}
              onChange={(e) => updateFilter({ end_date: e.target.value })}
              className="w-auto text-sm"
            />
          </>
        )}

        <select
          aria-label="Comparison period"
          value={compare}
          onChange={(e) => updateFilter({ compare: e.target.value })}
          className="w-auto text-sm"
        >
          <option value="prev_period">vs Previous equivalent period</option>
          <option value="prev_month">vs Previous month</option>
          <option value="prev_year">vs Previous year</option>
          <option value="none">No comparison</option>
        </select>

        {extraFilters}
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="panel py-12 text-center text-sm text-muted">
          Calculating analytical aggregates…
        </div>
      ) : (
        children
      )}
    </div>
  );
}
