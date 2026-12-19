"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Info,
  MinusCircle,
  XCircle,
} from "lucide-react";

export type StatusTone = "success" | "info" | "warning" | "danger" | "neutral";

const TONE_BY_STATUS: Record<string, StatusTone> = {
  // Green: successful, completed, compliant, operational
  COMPLETED: "success",
  ACTIVE: "success",
  VERIFIED: "success",
  PAID: "success",
  COMPLIANT: "success",
  AVAILABLE: "success",
  PASS: "success",
  PASSED: "success",
  APPROVED: "success",
  RESOLVED: "success",
  COMPETENT: "success",
  CONSISTENT: "success",
  READY: "success",
  DL_ISSUED: "success",
  RECONCILED: "success",

  // Blue: active or informational
  CONFIRMED: "info",
  IN_PROGRESS: "info",
  ISSUED: "info",
  IN_REVIEW: "info",
  LL_ISSUED: "info",
  DL_APPLIED: "info",
  DL_TEST_SCHEDULED: "info",
  CONVERTED: "info",
  DEVELOPING: "info",
  INTRODUCED: "info",
  CONTACTED: "info",

  // Amber: pending, awaiting review, approaching expiry
  PENDING: "warning",
  REQUESTED: "warning",
  FOLLOW_UP: "warning",
  TRIAL_BOOKED: "warning",
  AWAITING_RESULT: "warning",
  PARTIALLY_PAID: "warning",
  PARTIALLY_APPROVED: "warning",
  HELD_BY_INSTRUCTOR: "warning",
  SUBMITTED: "warning",
  EXPIRING_SOON: "warning",
  NEEDS_PRACTICE: "warning",
  REQUIRES_ASSISTANCE: "warning",
  LL_APPLIED: "warning",
  DOCUMENTS_PENDING: "warning",
  CHECK_IN_PENDING: "warning",
  RESCHEDULING_REQUIRED: "warning",
  PLANNED: "warning",
  OPEN: "warning",
  MEDIUM: "warning",

  // Red: critical, blocked, overdue, failed, expired
  FAILED: "danger",
  FAIL: "danger",
  OVERDUE: "danger",
  EXPIRED: "danger",
  CANCELLED: "danger",
  BLOCKED: "danger",
  RESTRICTED: "danger",
  CRITICAL: "danger",
  HIGH: "danger",
  NO_SHOW: "danger",
  DISRUPTED: "danger",
  REJECTED: "danger",
  VOID: "danger",
  SUSPENDED: "danger",
  REVOKED: "danger",
  DL_FAILED: "danger",
  NOT_READY: "danger",
  UNPAID: "danger",

  // Neutral grey: draft, inactive, unassessed, unavailable
  DRAFT: "neutral",
  INACTIVE: "neutral",
  NOT_ASSESSED: "neutral",
  UNAVAILABLE: "neutral",
  UNKNOWN: "neutral",
  NOT_STARTED: "neutral",
  CLOSED: "neutral",
  ARCHIVED: "neutral",
  NONE: "neutral",
};

export function getStatusTone(status: string | null | undefined): StatusTone {
  if (!status) return "neutral";
  const key = status.trim().toUpperCase().replace(/\s+/g, "_");
  return TONE_BY_STATUS[key] ?? "neutral";
}

export function formatStatusLabel(status: string | null | undefined): string {
  if (!status) return "Unknown";
  return status
    .trim()
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

const TONE_CLASSES: Record<StatusTone, string> = {
  success:
    "bg-[color-mix(in_srgb,var(--success)_14%,transparent)] text-[var(--success)] border-[color-mix(in_srgb,var(--success)_35%,transparent)]",
  info: "bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)] border-[color-mix(in_srgb,var(--primary)_35%,transparent)]",
  warning:
    "bg-[color-mix(in_srgb,var(--warning)_14%,transparent)] text-[var(--warning)] border-[color-mix(in_srgb,var(--warning)_35%,transparent)]",
  danger:
    "bg-[color-mix(in_srgb,var(--error)_14%,transparent)] text-[var(--error)] border-[color-mix(in_srgb,var(--error)_35%,transparent)]",
  neutral:
    "bg-[var(--card-elevated)] text-[var(--muted)] border-[var(--border)]",
};

function StatusIcon({ tone }: { tone: StatusTone }) {
  switch (tone) {
    case "success":
      return <CheckCircle2 size={12} aria-hidden />;
    case "info":
      return <Info size={12} aria-hidden />;
    case "warning":
      return <Clock size={12} aria-hidden />;
    case "danger":
      return <XCircle size={12} aria-hidden />;
    default:
      return <MinusCircle size={12} aria-hidden />;
  }
}

export function StatusBadge({
  status,
  label,
  tone,
}: {
  status: string;
  label?: string;
  tone?: StatusTone;
}) {
  const resolvedTone = tone ?? getStatusTone(status);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[resolvedTone]}`}
    >
      {resolvedTone === "danger" && status.toUpperCase() === "CRITICAL" ? (
        <AlertTriangle size={12} aria-hidden />
      ) : (
        <StatusIcon tone={resolvedTone} />
      )}
      <span>{label ?? formatStatusLabel(status)}</span>
    </span>
  );
}
