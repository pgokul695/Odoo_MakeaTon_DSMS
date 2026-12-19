"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Circle, RefreshCw } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";

export type OnboardingStep = {
  key: string;
  title: string;
  description: string;
  completed: boolean;
  route: string;
  action_label: string;
  optional: boolean;
};

export type OnboardingStatus = {
  school_id: string;
  school_name: string;
  slug: string;
  dismissed: boolean;
  completed_count: number;
  total_count: number;
  steps: OnboardingStep[];
};

export default function OnboardingPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const schoolId = school?.id;
  const canManage = Boolean(
    school?.roles.includes("owner") || school?.roles.includes("admin"),
  );

  const [data, setData] = useState<OnboardingStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!schoolId || !canManage) return;
    setLoading(true);
    setError("");
    try {
      const res = await api<OnboardingStatus>(`/schools/${schoolId}/onboarding`);
      setData(res);
    } catch (e) {
      setError((e as Error).message || "Unable to load setup checklist.");
    } finally {
      setLoading(false);
    }
  }, [schoolId, canManage]);

  useEffect(() => {
    if (!schoolId || !canManage) return;
    let live = true;
    api<OnboardingStatus>(`/schools/${schoolId}/onboarding`)
      .then((res) => {
        if (live) {
          setData(res);
          setError("");
        }
      })
      .catch((e) => {
        if (live) {
          setError((e as Error).message || "Unable to load setup checklist.");
        }
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [schoolId, canManage]);

  async function toggleDismiss(dismissed: boolean) {
    if (!schoolId) return;
    setSaving(true);
    try {
      await api(`/schools/${schoolId}/onboarding`, { dismissed }, "PATCH");
      setData((prev) => (prev ? { ...prev, dismissed } : prev));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  if (!school) return null;

  if (!canManage) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <div className="rounded-xl border border-border bg-card p-6">
          <h1 className="text-lg font-semibold">Business Setup Checklist</h1>
          <p className="mt-2 text-sm text-muted">
            Only school owners and administrators can view or manage school setup progress.
          </p>
          <Link href="/dashboard" className="btn-secondary mt-4 inline-flex">
            Back to dashboard
          </Link>
        </div>
      </div>
    );
  }

  const pct = data
    ? Math.round((data.completed_count / Math.max(1, data.total_count)) * 100)
    : 0;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-border bg-card p-6">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Initial setup
          </p>
          <h1 className="mt-1 text-2xl font-semibold text-foreground">
            {school.name} setup checklist
          </h1>
          <p className="mt-1 text-sm text-muted">
            Complete these steps in any order. You can use the rest of FirstGear at any time.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn-secondary inline-flex items-center gap-1.5"
            onClick={load}
            disabled={loading}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          {data && (
            <button
              type="button"
              className="btn-secondary"
              disabled={saving}
              onClick={() => toggleDismiss(!data.dismissed)}
            >
              {data.dismissed ? "Show on dashboard" : "Dismiss from dashboard"}
            </button>
          )}
          <Link href="/dashboard" className="btn-primary">
            Open dashboard
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-danger/30 bg-danger/10 p-4 text-sm text-danger">
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="rounded-xl border border-border bg-card p-5">
            <div className="flex items-center justify-between text-sm">
              <span className="font-medium text-foreground">
                {data.completed_count} of {data.total_count} steps completed
              </span>
              <span className="text-muted">{pct}%</span>
            </div>
            <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-secondary">
              <div
                className="h-full rounded-full bg-primary transition-all"
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>

          <div className="grid gap-3">
            {data.steps.map((step) => (
              <div
                key={step.key}
                className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-4"
              >
                <div className="flex items-start gap-3">
                  {step.completed ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" />
                  ) : (
                    <Circle className="mt-0.5 h-5 w-5 shrink-0 text-muted" />
                  )}
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-semibold text-foreground">
                        {step.title}
                      </h2>
                      <StatusBadge
                        status={step.completed ? "active" : step.optional ? "pending" : "draft"}
                        label={
                          step.completed
                            ? "Completed"
                            : step.optional
                              ? "Optional"
                              : "Pending"
                        }
                      />
                    </div>
                    <p className="mt-1 text-xs text-muted">{step.description}</p>
                  </div>
                </div>
                <Link
                  href={step.route}
                  className={
                    step.completed
                      ? "btn-secondary inline-flex items-center gap-1.5 text-xs"
                      : "btn-primary inline-flex items-center gap-1.5 text-xs"
                  }
                >
                  {step.action_label}
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

