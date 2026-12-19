"use client";

import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";

type PayrollProfile = {
  id: string;
  member_id: string;
  staff_name: string | null;
  employment_type: string;
  base_salary_paise: number;
  active: boolean;
};

type PayrollRun = {
  id: string;
  period_start: string;
  period_end: string;
  status: string;
  total_gross_paise: number;
  line_items: Array<{
    id: string;
    staff_name: string | null;
    base_paise: number;
    lesson_earnings_paise: number;
    net_paise: number;
    status: string;
  }>;
};

function fmtInr(paise: number) {
  return `₹${(paise / 100).toLocaleString("en-IN")}`;
}

export default function PayrollPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = Boolean(school?.enabled_extensions.includes("payroll"));

  const [profiles, setProfiles] = useState<PayrollProfile[]>([]);
  const [runs, setRuns] = useState<PayrollRun[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    setError("");
    try {
      const [p, r] = await Promise.all([
        api<{ items: PayrollProfile[] }>(`/schools/${school.id}/payroll/profiles`),
        api<{ items: PayrollRun[] }>(`/schools/${school.id}/payroll/runs`),
      ]);
      setProfiles(p.items);
      setRuns(r.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, enabled]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  async function runAction(path: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/payroll/${path}`, {});
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Staff Management &amp; Payroll</h1>
        <p className="text-sm text-muted">
          Enable Staff Management &amp; Payroll in Settings → Extensions to manage
          staff pay profiles and payroll runs.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div>
        <h1>Staff Management &amp; Payroll</h1>
        <p className="text-sm text-muted">
          Consolidated staff salaries and instructor lesson-earning payouts.
        </p>
      </div>
      {error ? <p role="alert">{error}</p> : null}

      <section className="panel grid gap-3">
        <h2 className="text-base font-semibold">Staff pay profiles ({profiles.length})</h2>
        {profiles.length === 0 ? (
          <p className="text-sm text-muted">No staff payroll profiles configured yet.</p>
        ) : (
          <div className="grid gap-2 text-sm">
            {profiles.map((p) => (
              <div key={p.id} className="flex justify-between py-2 border-b border-border last:border-0">
                <span>
                  <strong>{p.staff_name || p.member_id}</strong> ({p.employment_type.replace("_", " ")})
                </span>
                <span>Base: {fmtInr(p.base_salary_paise)}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="panel grid gap-3">
        <h2 className="text-base font-semibold">Payroll runs ({runs.length})</h2>
        {runs.length === 0 ? (
          <p className="text-sm text-muted">No payroll runs generated yet.</p>
        ) : (
          <div className="grid gap-3">
            {runs.map((r) => (
              <div key={r.id} className="rounded-xl border border-border p-3 grid gap-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong>
                    {r.period_start} → {r.period_end}
                  </strong>
                  <div className="flex items-center gap-2">
                    <span>{fmtInr(r.total_gross_paise)}</span>
                    <StatusBadge status={r.status} />
                    {r.status === "DRAFT" ? (
                      <button
                        type="button"
                        className="btn-primary text-xs"
                        disabled={busy}
                        onClick={() => void runAction(`runs/${r.id}/approve`)}
                      >
                        Approve
                      </button>
                    ) : r.status === "APPROVED" ? (
                      <button
                        type="button"
                        className="btn-primary text-xs"
                        disabled={busy}
                        onClick={() => void runAction(`runs/${r.id}/mark-paid`)}
                      >
                        Mark paid
                      </button>
                    ) : null}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
