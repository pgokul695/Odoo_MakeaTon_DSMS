"use client";

import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Dialog } from "../../../components/ui/Dialog";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";

type BranchRow = {
  id: string;
  code: string;
  name: string;
  is_primary: boolean;
  address: string | null;
  service_areas: string[];
  available_categories: string[];
  active: boolean;
};

type BranchAnalyticsRow = {
  branch_id: string;
  code: string;
  name: string;
  active: boolean;
  enquiries_count: number;
  converted_enquiries: number;
  conversion_rate_pct: number;
  active_enrollments: number;
  invoiced_paise: number;
  collected_paise: number;
  receivables_paise: number;
  operating_expenses_paise: number;
  vehicles_count: number;
  instructors_count: number;
  lessons_total: number;
  lessons_completed: number;
  completion_rate_pct: number;
  simulator_sessions: number;
};

function fmtInr(paise: number) {
  return `₹${(paise / 100).toLocaleString("en-IN")}`;
}

export default function BranchesPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = Boolean(school?.enabled_extensions.includes("multi_branch"));

  const [branches, setBranches] = useState<BranchRow[]>([]);
  const [analytics, setAnalytics] = useState<BranchAnalyticsRow[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    setError("");
    try {
      const [b, a] = await Promise.all([
        api<{ items: BranchRow[] }>(`/schools/${school.id}/branches`),
        api<{ branches: BranchAnalyticsRow[] }>(`/schools/${school.id}/branches/analytics`),
      ]);
      setBranches(b.items);
      setAnalytics(a.branches);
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

  async function createBranch(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches`, {
        code,
        name,
        address: address || null,
      });
      setCode("");
      setName("");
      setAddress("");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function seedDemo() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches/seed-demo`, {});
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Multi-Branch Operations</h1>
        <p className="text-sm text-muted">
          Enable Multi-Branch Operations in Settings → Extensions to manage
          branches, resource transfers, and comparative branch analytics.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Branches &amp; comparative analytics</h1>
          <p className="text-sm text-muted">
            Physical locations, resource distribution, and branch performance.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void seedDemo()}>
            Seed 3 Kochi branches
          </button>
          <button type="button" className="btn-primary text-xs" onClick={() => setShowCreate(true)}>
            Add branch
          </button>
        </div>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {branches.map((b) => (
          <div key={b.id} className="panel grid gap-1.5 text-sm">
            <div className="flex items-center justify-between">
              <strong>{b.name}</strong>
              <StatusBadge status={b.active ? "ACTIVE" : "INACTIVE"} />
            </div>
            <span className="text-xs font-mono text-muted">
              {b.code} {b.is_primary ? "· Primary" : ""}
            </span>
            {b.address ? <p className="text-xs text-muted">{b.address}</p> : null}
            {b.service_areas.length > 0 ? (
              <div className="flex flex-wrap gap-1 pt-1">
                {b.service_areas.map((a) => (
                  <span key={a} className="badge text-xs">
                    {a}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        ))}
      </section>

      <section className="panel grid gap-3 overflow-x-auto">
        <h2 className="text-base font-semibold">Branch comparison</h2>
        <table className="w-full text-sm text-left">
          <thead>
            <tr className="border-b border-border text-xs text-muted">
              <th className="py-2 pr-3">Branch</th>
              <th className="py-2 pr-3">Enquiries</th>
              <th className="py-2 pr-3">Conversion</th>
              <th className="py-2 pr-3">Active learners</th>
              <th className="py-2 pr-3">Vehicles / Inst</th>
              <th className="py-2 pr-3">Collected</th>
              <th className="py-2 pr-3">Receivables</th>
              <th className="py-2">Expenses</th>
            </tr>
          </thead>
          <tbody>
            {analytics.map((r) => (
              <tr key={r.branch_id} className="border-b border-border last:border-0">
                <td className="py-2 pr-3 font-medium">{r.name}</td>
                <td className="py-2 pr-3">{r.enquiries_count}</td>
                <td className="py-2 pr-3">{r.conversion_rate_pct}%</td>
                <td className="py-2 pr-3">{r.active_enrollments}</td>
                <td className="py-2 pr-3">
                  {r.vehicles_count} / {r.instructors_count}
                </td>
                <td className="py-2 pr-3">{fmtInr(r.collected_paise)}</td>
                <td className="py-2 pr-3">{fmtInr(r.receivables_paise)}</td>
                <td className="py-2">{fmtInr(r.operating_expenses_paise)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <Dialog open={showCreate} onClose={() => setShowCreate(false)} title="Create branch">
        <form onSubmit={createBranch} className="grid gap-3">
          <label className="grid gap-1 text-sm">
            Branch code
            <input required value={code} onChange={(e) => setCode(e.target.value)} placeholder="EDAPPALLY" />
          </label>
          <label className="grid gap-1 text-sm">
            Branch name
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Edappally Branch" />
          </label>
          <label className="grid gap-1 text-sm">
            Address
            <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="NH 66 Bypass, Edappally" />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setShowCreate(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              {busy ? "Saving…" : "Save branch"}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
