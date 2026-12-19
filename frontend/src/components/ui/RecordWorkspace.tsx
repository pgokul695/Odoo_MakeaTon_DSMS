"use client";

import Link from "next/link";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { StatusBadge } from "./StatusBadge";

export type WorkspaceTab = {
  id: string;
  label: string;
  count?: number;
};

export type SummaryMetric = {
  label: string;
  value: React.ReactNode;
};

export function RecordWorkspace({
  backHref,
  backLabel = "Back",
  breadcrumbs,
  title,
  identifier,
  status,
  subtitle,
  primaryAction,
  secondaryActions,
  summary,
  tabs,
  activeTab,
  onTabChange,
  loading = false,
  error,
  onRetry,
  children,
}: {
  backHref: string;
  backLabel?: string;
  breadcrumbs?: Array<{ label: string; href?: string }>;
  title: string;
  identifier?: string | null;
  status?: string | null;
  subtitle?: React.ReactNode;
  primaryAction?: React.ReactNode;
  secondaryActions?: React.ReactNode;
  summary?: SummaryMetric[];
  tabs?: WorkspaceTab[];
  activeTab?: string;
  onTabChange?: (tabId: string) => void;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="grid gap-5">
      {/* Breadcrumbs & Back */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={backHref}
            className="inline-flex items-center gap-1.5 text-fg hover:text-primary font-medium transition-colors"
          >
            <ArrowLeft size={14} /> {backLabel}
          </Link>
          {breadcrumbs && breadcrumbs.length > 0 && (
            <>
              <span aria-hidden="true">/</span>
              {breadcrumbs.map((b, i) => (
                <span key={`${b.label}-${i}`} className="inline-flex items-center gap-2">
                  {b.href ? (
                    <Link href={b.href} className="hover:text-fg transition-colors">
                      {b.label}
                    </Link>
                  ) : (
                    <span className="text-fg">{b.label}</span>
                  )}
                  {i < breadcrumbs.length - 1 && <span aria-hidden="true">/</span>}
                </span>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Record Header */}
      <div className="panel grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="grid gap-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold tracking-tight truncate">{title}</h1>
              {identifier && (
                <span className="badge font-mono text-xs">{identifier}</span>
              )}
              {status && <StatusBadge status={status} />}
            </div>
            {subtitle && <div className="text-sm text-muted">{subtitle}</div>}
          </div>
          {(primaryAction || secondaryActions) && (
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {secondaryActions}
              {primaryAction}
            </div>
          )}
        </div>

        {summary && summary.length > 0 && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-[var(--border)]">
            {summary.map((item) => (
              <div key={item.label} className="grid gap-0.5">
                <span className="text-xs text-muted">{item.label}</span>
                <span className="text-sm font-semibold text-fg">{item.value}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Horizontal Contextual Tabs */}
      {tabs && tabs.length > 0 && onTabChange && (
        <div
          className="flex flex-wrap gap-1.5 border-b border-[var(--border)] pb-2 overflow-x-auto"
          role="tablist"
          aria-label="Record sections"
        >
          {tabs.map((t) => {
            const active = t.id === activeTab;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={active}
                className={active ? "btn-primary text-xs" : "btn-secondary text-xs"}
                onClick={() => onTabChange(t.id)}
              >
                <span>{t.label}</span>
                {typeof t.count === "number" && (
                  <span className="ml-1.5 opacity-80">({t.count})</span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Error / Loading / Content */}
      {error && (
        <div
          className="panel border-danger/40 text-danger text-sm flex flex-wrap items-center justify-between gap-3"
          role="alert"
        >
          <span>{error}</span>
          {onRetry && (
            <button
              type="button"
              className="btn-secondary text-xs inline-flex items-center gap-1"
              onClick={onRetry}
            >
              <RefreshCw size={13} /> Retry
            </button>
          )}
        </div>
      )}

      {loading ? (
        <div className="panel py-10 text-center text-sm text-muted">
          Loading record workspace…
        </div>
      ) : (
        children
      )}
    </div>
  );
}
