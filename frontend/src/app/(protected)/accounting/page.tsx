"use client";

import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

type TrialRow = {
  account_code: string;
  debit_paise: number;
  credit_paise: number;
  net_paise: number;
};

type GstSummary = {
  invoice_count: number;
  taxable_paise: number;
  tax_paise: number;
  govt_fee_paise: number;
  total_invoiced_paise: number;
};

function fmtInr(paise: number) {
  return `₹${(paise / 100).toLocaleString("en-IN")}`;
}

export default function AccountingPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = Boolean(school?.enabled_extensions.includes("accounting_advanced"));

  const [trial, setTrial] = useState<TrialRow[]>([]);
  const [gst, setGst] = useState<GstSummary | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    setError("");
    try {
      const [tb, gs] = await Promise.all([
        api<{ items: TrialRow[] }>(`/schools/${school.id}/accounting/trial-balance`),
        api<GstSummary>(`/schools/${school.id}/accounting/gst-summary`),
      ]);
      setTrial(tb.items);
      setGst(gs);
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

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Advanced Accounting</h1>
        <p className="text-sm text-muted">
          Enable Advanced Accounting in Settings → Extensions to access trial
          balances, GST summaries, and credit notes.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div>
        <h1>Advanced Accounting</h1>
        <p className="text-sm text-muted">
          Consolidated trial balance, GST summary, and journal ledger.
        </p>
      </div>
      {error ? <p role="alert">{error}</p> : null}

      {gst ? (
        <section className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="panel">
            <span className="text-xs text-muted">Taxable value</span>
            <p className="text-lg font-bold">{fmtInr(gst.taxable_paise)}</p>
          </div>
          <div className="panel">
            <span className="text-xs text-muted">Tax (GST)</span>
            <p className="text-lg font-bold">{fmtInr(gst.tax_paise)}</p>
          </div>
          <div className="panel">
            <span className="text-xs text-muted">Govt fees</span>
            <p className="text-lg font-bold">{fmtInr(gst.govt_fee_paise)}</p>
          </div>
          <div className="panel">
            <span className="text-xs text-muted">Total invoiced</span>
            <p className="text-lg font-bold">{fmtInr(gst.total_invoiced_paise)}</p>
          </div>
        </section>
      ) : null}

      <section className="panel grid gap-3">
        <h2 className="text-base font-semibold">Trial balance</h2>
        {trial.length === 0 ? (
          <p className="text-sm text-muted">No journal entries posted yet.</p>
        ) : (
          <div className="grid gap-2 text-sm">
            {trial.map((r) => (
              <div key={r.account_code} className="flex justify-between py-2 border-b border-border last:border-0">
                <strong className="font-mono text-xs">{r.account_code}</strong>
                <span>
                  Dr {fmtInr(r.debit_paise)} · Cr {fmtInr(r.credit_paise)}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
