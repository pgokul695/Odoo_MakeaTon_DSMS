"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { EChart } from "../../../components/reports/EChart";
import { api } from "../../../lib/api";

type AccountRow = {
  account_id: string;
  account_code: string;
  account_name: string;
  account_type: string;
  normal_balance: string;
  debit_paise: number;
  credit_paise: number;
  balance_paise: number;
};

type Overview = {
  revenue_paise: number;
  expenses_paise: number;
  net_profit_paise: number;
  cash_and_bank_paise: number;
  accounts_receivable_paise: number;
  payroll_liability_paise: number;
  monthly_series: Array<{
    month: string;
    revenue_paise: number;
    expense_paise: number;
    profit_paise: number;
  }>;
};

type JournalEntryRow = {
  id: string;
  entry_number: string;
  entry_date: string;
  source_type: string;
  description: string;
  status: string;
  total_debit_paise: number;
  total_credit_paise: number;
  lines: Array<{
    id: string;
    account_code: string;
    account_name: string;
    debit_paise: number;
    credit_paise: number;
    memo: string | null;
  }>;
};

type LedgerResponse = {
  account: { code: string; name: string; account_type: string; normal_balance: string };
  closing_balance_paise: number;
  items: Array<{
    entry_id: string;
    entry_number: string;
    entry_date: string;
    description: string;
    debit_paise: number;
    credit_paise: number;
    running_balance_paise: number;
  }>;
};

type TrialBalance = {
  items: Array<{
    account_code: string;
    account_name?: string;
    account_type?: string;
    debit_paise: number;
    credit_paise: number;
    net_paise: number;
  }>;
  total_debit_paise: number;
  total_credit_paise: number;
};

type ProfitLoss = {
  revenue_items: AccountRow[];
  expense_items: AccountRow[];
  total_revenue_paise: number;
  total_expense_paise: number;
  net_profit_paise: number;
};

type BalanceSheet = {
  assets: AccountRow[];
  liabilities: AccountRow[];
  equity: AccountRow[];
  current_earnings_paise: number;
  total_assets_paise: number;
  total_liabilities_paise: number;
  total_equity_paise: number;
  balanced: boolean;
};

type AgeingResponse = {
  total_receivables_paise: number;
  buckets: Record<string, number>;
  items: Array<{
    invoice_id: string;
    invoice_number: string;
    due_date: string | null;
    outstanding_paise: number;
    days_overdue: number;
    bucket: string;
  }>;
};

type CashBankResponse = {
  payments: Array<{
    id: string;
    method: string;
    provider: string;
    amount_paise: number;
    received_at: string;
    receipt_number: string | null;
  }>;
  handovers: Array<{
    id: string;
    status: string;
    total_paise: number;
    created: string;
  }>;
};

type ReconciliationResponse = {
  all_reconciled: boolean;
  checks: Array<{
    name: string;
    expected_paise: number;
    actual_paise: number;
    variance_paise: number;
    reconciled: boolean;
  }>;
};

const inr = (p: number) => `₹${(p / 100).toLocaleString("en-IN")}`;

export default function AccountingPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school ?? null;
  const enabled = Boolean(school?.enabled_extensions.includes("accounting_advanced"));
  const selectedBranchId = workspace?.workspace_preferences.selected_branch_id ?? null;
  const seqRef = useRef(0);
  const lastBranchRef = useRef<string | null>(selectedBranchId);

  const [tab, setTab] = useState<
    "overview" | "coa" | "journals" | "ledger" | "tb" | "statements" | "ageing" | "cash" | "reconcile"
  >("overview");

  const [overview, setOverview] = useState<Overview | null>(null);
  const [gst, setGst] = useState<{ subtotal_paise: number; tax_paise: number; total_paise: number; paid_paise: number } | null>(null);
  const [coa, setCoa] = useState<AccountRow[]>([]);
  const [journals, setJournals] = useState<JournalEntryRow[]>([]);
  const [journalTotal, setJournalTotal] = useState(0);
  const [journalQ, setJournalQ] = useState("");
  const [journalPage, setJournalPage] = useState(1);

  useEffect(() => {
    if (lastBranchRef.current !== selectedBranchId) {
      lastBranchRef.current = selectedBranchId;
      setJournalPage(1);
    }
  }, [selectedBranchId]);
  const [ledgerAcct, setLedgerAcct] = useState("1010");
  const [ledger, setLedger] = useState<LedgerResponse | null>(null);
  const [tb, setTb] = useState<TrialBalance | null>(null);
  const [pl, setPl] = useState<ProfitLoss | null>(null);
  const [bs, setBs] = useState<BalanceSheet | null>(null);
  const [ageing, setAgeing] = useState<AgeingResponse | null>(null);
  const [cashBank, setCashBank] = useState<CashBankResponse | null>(null);
  const [reconcile, setReconcile] = useState<ReconciliationResponse | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Manual journal dialog
  const [showNewJe, setShowNewJe] = useState(false);
  const [jeDate, setJeDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [jeDesc, setJeDesc] = useState("");
  const [jeDebitCode, setJeDebitCode] = useState("5300");
  const [jeCreditCode, setJeCreditCode] = useState("1010");
  const [jeAmountInr, setJeAmountInr] = useState("1000");

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    const seq = ++seqRef.current;
    setError("");
    try {
      const bq = selectedBranchId ? `?branch_id=${selectedBranchId}` : "";
      const jParams = new URLSearchParams({
        page: String(journalPage),
        page_size: "20",
      });
      if (journalQ.trim()) jParams.set("q", journalQ.trim());
      if (selectedBranchId) jParams.set("branch_id", selectedBranchId);

      const [ovRes, gRes, cRes, jRes, lRes, tbRes, plRes, bsRes, agRes, cbRes, recRes] =
        await Promise.all([
          api<Overview>(`/schools/${school.id}/accounting/overview${bq}`),
          api<{ subtotal_paise: number; tax_paise: number; total_paise: number; paid_paise: number }>(
            `/schools/${school.id}/accounting/gst-summary`,
          ),
          api<{ items: AccountRow[] }>(`/schools/${school.id}/accounting/chart-of-accounts`),
          api<{ items: JournalEntryRow[]; total: number }>(
            `/schools/${school.id}/accounting/journal-entries?${jParams.toString()}`,
          ),
          api<LedgerResponse>(
            `/schools/${school.id}/accounting/general-ledger?account_code=${encodeURIComponent(ledgerAcct)}`,
          ),
          api<TrialBalance>(`/schools/${school.id}/accounting/trial-balance${bq}`),
          api<ProfitLoss>(`/schools/${school.id}/accounting/profit-loss${bq}`),
          api<BalanceSheet>(`/schools/${school.id}/accounting/balance-sheet`),
          api<AgeingResponse>(`/schools/${school.id}/accounting/receivables-ageing${bq}`),
          api<CashBankResponse>(`/schools/${school.id}/accounting/cash-bank`),
          api<ReconciliationResponse>(`/schools/${school.id}/accounting/reconciliation`),
        ]);
      if (seq !== seqRef.current) return;
      setOverview(ovRes);
      setGst(gRes);
      setCoa(cRes.items);
      setJournals(jRes.items);
      setJournalTotal(jRes.total);
      setLedger(lRes);
      setTb(tbRes);
      setPl(plRes);
      setBs(bsRes);
      setAgeing(agRes);
      setCashBank(cbRes);
      setReconcile(recRes);
    } catch (e) {
      if (seq === seqRef.current) setError((e as Error).message);
    }
  }, [school, enabled, selectedBranchId, journalPage, journalQ, ledgerAcct]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  const trendOption = useMemo(() => {
    if (!overview) return null;
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: ["Revenue", "Expenses", "Net Profit"] },
      xAxis: { type: "category" as const, data: overview.monthly_series.map((m) => m.month) },
      yAxis: { type: "value" as const, name: "₹" },
      series: [
        {
          name: "Revenue",
          type: "bar" as const,
          data: overview.monthly_series.map((m) => Math.round(m.revenue_paise / 100)),
        },
        {
          name: "Expenses",
          type: "bar" as const,
          data: overview.monthly_series.map((m) => Math.round(m.expense_paise / 100)),
        },
        {
          name: "Net Profit",
          type: "line" as const,
          smooth: true,
          data: overview.monthly_series.map((m) => Math.round(m.profit_paise / 100)),
        },
      ],
    };
  }, [overview]);

  async function postManualEntry(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    const amt = Math.round(Number(jeAmountInr || 0) * 100);
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/accounting/journal-entries`, {
        entry_date: jeDate,
        branch_id: selectedBranchId,
        description: jeDesc,
        lines: [
          { account_code: jeDebitCode, debit_paise: amt, credit_paise: 0 },
          { account_code: jeCreditCode, debit_paise: 0, credit_paise: amt },
        ],
      });
      setJeDesc("");
      setShowNewJe(false);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reverseEntry(entryId: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/accounting/journal-entries/${entryId}/reverse`, {});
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
        <h1>Advanced Accounting</h1>
        <p className="text-sm text-muted">
          Enable Advanced Accounting in Settings → Extensions to view double-entry
          ledgers, trial balance, financial statements, and reconciliation.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Advanced accounting</h1>
          <p className="text-sm text-muted">
            Double-entry general ledger, financial statements, receivables ageing, and reconciliation.
          </p>
        </div>
        <button type="button" className="btn-primary text-xs" onClick={() => setShowNewJe(true)}>
          New adjusting entry
        </button>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      <div className="flex flex-wrap gap-1.5">
        {(
          [
            ["overview", "Overview"],
            ["coa", "Chart of accounts"],
            ["journals", `Journal entries (${journalTotal})`],
            ["ledger", "General ledger"],
            ["tb", "Trial balance"],
            ["statements", "P&L & Balance sheet"],
            ["ageing", "Receivables ageing"],
            ["cash", "Cash & bank"],
            ["reconcile", "Reconciliation"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            className={`tab ${tab === k ? "tab-active" : ""}`}
            onClick={() => setTab(k)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "overview" && overview ? (
        <div className="grid gap-4">
          <section className="grid grid-cols-2 lg:grid-cols-6 gap-3">
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Total revenue</span>
              <strong className="text-lg">{inr(overview.revenue_paise)}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Total expenses</span>
              <strong className="text-lg">{inr(overview.expenses_paise)}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Net profit</span>
              <strong className="text-lg">{inr(overview.net_profit_paise)}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Cash &amp; bank</span>
              <strong className="text-lg">{inr(overview.cash_and_bank_paise)}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Accounts receivable</span>
              <strong className="text-lg">{inr(overview.accounts_receivable_paise)}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Payroll liability</span>
              <strong className="text-lg">{inr(overview.payroll_liability_paise)}</strong>
            </div>
          </section>

          {trendOption ? (
            <EChart
              title="6-month revenue, expense & profit trend"
              option={trendOption}
              height={260}
            />
          ) : null}

          {gst ? (
            <section className="panel grid gap-2">
              <h2 className="text-sm font-semibold">GST &amp; billing summary</h2>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div>Taxable subtotal: <strong>{inr(gst.subtotal_paise)}</strong></div>
                <div>GST / Tax: <strong>{inr(gst.tax_paise)}</strong></div>
                <div>Invoiced total: <strong>{inr(gst.total_paise)}</strong></div>
                <div>Collected: <strong>{inr(gst.paid_paise)}</strong></div>
              </div>
            </section>
          ) : null}
        </div>
      ) : null}

      {tab === "coa" ? (
        <section className="panel grid gap-3">
          <h2 className="text-base font-semibold">Chart of accounts ({coa.length})</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-2 pr-2">Code</th>
                  <th className="py-2 pr-2">Account name</th>
                  <th className="py-2 pr-2">Type</th>
                  <th className="py-2 pr-2">Normal</th>
                  <th className="py-2 pr-2">Debits</th>
                  <th className="py-2 pr-2">Credits</th>
                  <th className="py-2">Balance</th>
                </tr>
              </thead>
              <tbody>
                {coa.map((a) => (
                  <tr key={a.account_id} className="border-b border-border">
                    <td className="py-2 pr-2 font-mono">{a.account_code}</td>
                    <td className="py-2 pr-2 font-medium">{a.account_name}</td>
                    <td className="py-2 pr-2">{a.account_type}</td>
                    <td className="py-2 pr-2">{a.normal_balance}</td>
                    <td className="py-2 pr-2">{inr(a.debit_paise)}</td>
                    <td className="py-2 pr-2">{inr(a.credit_paise)}</td>
                    <td className="py-2 font-semibold">{inr(a.balance_paise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "journals" ? (
        <section className="panel grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Journal entries ({journalTotal})</h2>
            <input
              type="search"
              placeholder="Search entry # or description..."
              value={journalQ}
              onChange={(e) => {
                setJournalQ(e.target.value);
                setJournalPage(1);
              }}
              className="text-xs min-h-9"
            />
          </div>
          <div className="grid gap-3">
            {journals.map((je) => (
              <div key={je.id} className="rounded-xl border border-border p-3 grid gap-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <strong className="font-mono">{je.entry_number}</strong>
                    <span>{je.entry_date}</span>
                    <span className="badge badge-neutral">{je.source_type}</span>
                    <span className={`badge ${je.status === "POSTED" ? "badge-success" : "badge-warning"}`}>
                      {je.status}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span>{inr(je.total_debit_paise)}</span>
                    {je.status === "POSTED" ? (
                      <button
                        type="button"
                        className="btn-secondary text-[11px] py-1 px-2"
                        disabled={busy}
                        onClick={() => void reverseEntry(je.id)}
                      >
                        Reverse
                      </button>
                    ) : null}
                  </div>
                </div>
                <div className="text-muted">{je.description}</div>
                <div className="grid gap-1 border-t border-border pt-1.5">
                  {je.lines.map((l) => (
                    <div key={l.id} className="flex justify-between">
                      <span>
                        <span className="font-mono">{l.account_code}</span> · {l.account_name}
                      </span>
                      <span>
                        {l.debit_paise > 0 ? `Dr ${inr(l.debit_paise)}` : `Cr ${inr(l.credit_paise)}`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
          {journalTotal > 20 ? (
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={journalPage <= 1}
                onClick={() => setJournalPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={journalPage * 20 >= journalTotal}
                onClick={() => setJournalPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          ) : null}
        </section>
      ) : null}

      {tab === "ledger" && ledger ? (
        <section className="panel grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">
              General ledger · {ledger.account.code} {ledger.account.name}
            </h2>
            <select value={ledgerAcct} onChange={(e) => setLedgerAcct(e.target.value)} className="text-xs">
              {coa.map((a) => (
                <option key={a.account_code} value={a.account_code}>
                  {a.account_code} · {a.account_name}
                </option>
              ))}
            </select>
          </div>
          <div className="text-xs font-semibold">Closing balance: {inr(ledger.closing_balance_paise)}</div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-1.5 pr-2">Date</th>
                  <th className="py-1.5 pr-2">Entry #</th>
                  <th className="py-1.5 pr-2">Description</th>
                  <th className="py-1.5 pr-2">Debit</th>
                  <th className="py-1.5 pr-2">Credit</th>
                  <th className="py-1.5">Running balance</th>
                </tr>
              </thead>
              <tbody>
                {ledger.items.map((it, idx) => (
                  <tr key={`${it.entry_id}-${idx}`} className="border-b border-border">
                    <td className="py-1.5 pr-2">{it.entry_date}</td>
                    <td className="py-1.5 pr-2 font-mono">{it.entry_number}</td>
                    <td className="py-1.5 pr-2">{it.description}</td>
                    <td className="py-1.5 pr-2">{it.debit_paise ? inr(it.debit_paise) : "—"}</td>
                    <td className="py-1.5 pr-2">{it.credit_paise ? inr(it.credit_paise) : "—"}</td>
                    <td className="py-1.5 font-semibold">{inr(it.running_balance_paise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "tb" && tb ? (
        <section className="panel grid gap-3">
          <h2 className="text-base font-semibold">Trial balance</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-1.5 pr-2">Account</th>
                  <th className="py-1.5 pr-2">Debit</th>
                  <th className="py-1.5">Credit</th>
                </tr>
              </thead>
              <tbody>
                {tb.items.map((r) => (
                  <tr key={r.account_code} className="border-b border-border">
                    <td className="py-1.5 pr-2">
                      <span className="font-mono">{r.account_code}</span> · {r.account_name ?? r.account_code}
                    </td>
                    <td className="py-1.5 pr-2">{inr(r.debit_paise)}</td>
                    <td className="py-1.5">{inr(r.credit_paise)}</td>
                  </tr>
                ))}
                <tr className="font-semibold">
                  <td className="py-2 pr-2">Totals</td>
                  <td className="py-2 pr-2">{inr(tb.total_debit_paise)}</td>
                  <td className="py-2">{inr(tb.total_credit_paise)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "statements" && pl && bs ? (
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="panel grid gap-3 content-start text-xs">
            <h2 className="text-base font-semibold">Profit &amp; loss statement</h2>
            <strong className="text-muted">Revenue</strong>
            {pl.revenue_items.map((r) => (
              <div key={r.account_code} className="flex justify-between border-b border-border pb-1">
                <span>{r.account_code} · {r.account_name}</span>
                <span>{inr(r.balance_paise)}</span>
              </div>
            ))}
            <div className="flex justify-between font-semibold">
              <span>Total revenue</span>
              <span>{inr(pl.total_revenue_paise)}</span>
            </div>
            <strong className="text-muted pt-2">Expenses</strong>
            {pl.expense_items.map((r) => (
              <div key={r.account_code} className="flex justify-between border-b border-border pb-1">
                <span>{r.account_code} · {r.account_name}</span>
                <span>{inr(r.balance_paise)}</span>
              </div>
            ))}
            <div className="flex justify-between font-semibold">
              <span>Total expenses</span>
              <span>{inr(pl.total_expense_paise)}</span>
            </div>
            <div className="flex justify-between text-sm font-bold pt-2 border-t border-border">
              <span>Net profit</span>
              <span>{inr(pl.net_profit_paise)}</span>
            </div>
          </div>

          <div className="panel grid gap-3 content-start text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Balance sheet</h2>
              <span className={`badge ${bs.balanced ? "badge-success" : "badge-danger"}`}>
                {bs.balanced ? "Balanced" : "Out of balance"}
              </span>
            </div>
            <strong className="text-muted">Assets</strong>
            {bs.assets.map((r) => (
              <div key={r.account_code} className="flex justify-between border-b border-border pb-1">
                <span>{r.account_code} · {r.account_name}</span>
                <span>{inr(r.balance_paise)}</span>
              </div>
            ))}
            <div className="flex justify-between font-semibold">
              <span>Total assets</span>
              <span>{inr(bs.total_assets_paise)}</span>
            </div>
            <strong className="text-muted pt-2">Liabilities &amp; equity</strong>
            {bs.liabilities.map((r) => (
              <div key={r.account_code} className="flex justify-between border-b border-border pb-1">
                <span>{r.account_code} · {r.account_name}</span>
                <span>{inr(r.balance_paise)}</span>
              </div>
            ))}
            {bs.equity.map((r) => (
              <div key={r.account_code} className="flex justify-between border-b border-border pb-1">
                <span>{r.account_code} · {r.account_name}</span>
                <span>{inr(r.balance_paise)}</span>
              </div>
            ))}
            <div className="flex justify-between border-b border-border pb-1">
              <span>Current period net earnings</span>
              <span>{inr(bs.current_earnings_paise)}</span>
            </div>
            <div className="flex justify-between text-sm font-bold pt-2 border-t border-border">
              <span>Total liabilities + equity</span>
              <span>{inr(bs.total_liabilities_paise + bs.total_equity_paise)}</span>
            </div>
          </div>
        </section>
      ) : null}

      {tab === "ageing" && ageing ? (
        <section className="panel grid gap-3">
          <h2 className="text-base font-semibold">
            Receivables ageing · Total {inr(ageing.total_receivables_paise)}
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
            <div className="rounded-lg border border-border p-2">Current: <strong>{inr(ageing.buckets.current ?? 0)}</strong></div>
            <div className="rounded-lg border border-border p-2">1–30d: <strong>{inr(ageing.buckets["1_30"] ?? 0)}</strong></div>
            <div className="rounded-lg border border-border p-2">31–60d: <strong>{inr(ageing.buckets["31_60"] ?? 0)}</strong></div>
            <div className="rounded-lg border border-border p-2">61–90d: <strong>{inr(ageing.buckets["61_90"] ?? 0)}</strong></div>
            <div className="rounded-lg border border-border p-2">90+d: <strong>{inr(ageing.buckets["90_plus"] ?? 0)}</strong></div>
          </div>
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted">
                  <th className="py-1.5 pr-2">Invoice #</th>
                  <th className="py-1.5 pr-2">Due date</th>
                  <th className="py-1.5 pr-2">Days overdue</th>
                  <th className="py-1.5">Outstanding</th>
                </tr>
              </thead>
              <tbody>
                {ageing.items.map((it) => (
                  <tr key={it.invoice_id} className="border-b border-border">
                    <td className="py-1.5 pr-2 font-mono">{it.invoice_number}</td>
                    <td className="py-1.5 pr-2">{it.due_date ?? "—"}</td>
                    <td className="py-1.5 pr-2">{it.days_overdue}d</td>
                    <td className="py-1.5 font-semibold">{inr(it.outstanding_paise)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "cash" && cashBank ? (
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="panel grid gap-2 text-xs content-start">
            <h2 className="text-base font-semibold">Recent collections ({cashBank.payments.length})</h2>
            {cashBank.payments.map((p) => (
              <div key={p.id} className="flex justify-between border-b border-border pb-1">
                <span>{p.receipt_number ?? p.id.slice(0, 8)} · {p.method} ({p.provider})</span>
                <strong>{inr(p.amount_paise)}</strong>
              </div>
            ))}
          </div>
          <div className="panel grid gap-2 text-xs content-start">
            <h2 className="text-base font-semibold">Cash handovers ({cashBank.handovers.length})</h2>
            {cashBank.handovers.map((h) => (
              <div key={h.id} className="flex justify-between border-b border-border pb-1">
                <span>{h.created.slice(0, 10)} · {h.status}</span>
                <strong>{inr(h.total_paise)}</strong>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {tab === "reconcile" && reconcile ? (
        <section className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Cross-module financial reconciliation</h2>
            <span className={`badge ${reconcile.all_reconciled ? "badge-success" : "badge-warning"}`}>
              {reconcile.all_reconciled ? "All checks reconciled" : "Variance detected"}
            </span>
          </div>
          <div className="grid gap-2 text-xs">
            {reconcile.checks.map((c) => (
              <div key={c.name} className="rounded-lg border border-border p-3 flex flex-wrap justify-between gap-2">
                <div>
                  <strong>{c.name}</strong>
                  <div className="text-muted">
                    Expected: {inr(c.expected_paise)} · Ledger: {inr(c.actual_paise)} · Variance: {inr(c.variance_paise)}
                  </div>
                </div>
                <span className={`badge ${c.reconciled ? "badge-success" : "badge-danger"}`}>
                  {c.reconciled ? "Reconciled" : "Mismatch"}
                </span>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {showNewJe ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form onSubmit={postManualEntry} className="panel w-full max-w-md grid gap-3">
            <h2 className="text-base font-semibold">New manual adjusting entry</h2>
            <label className="grid gap-1 text-xs">
              Entry date
              <input type="date" value={jeDate} onChange={(e) => setJeDate(e.target.value)} required />
            </label>
            <label className="grid gap-1 text-xs">
              Description
              <input value={jeDesc} onChange={(e) => setJeDesc(e.target.value)} required placeholder="Branch electricity accrual" />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="grid gap-1 text-xs">
                Debit account
                <select value={jeDebitCode} onChange={(e) => setJeDebitCode(e.target.value)}>
                  {coa.map((a) => (
                    <option key={a.account_code} value={a.account_code}>
                      {a.account_code} · {a.account_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1 text-xs">
                Credit account
                <select value={jeCreditCode} onChange={(e) => setJeCreditCode(e.target.value)}>
                  {coa.map((a) => (
                    <option key={a.account_code} value={a.account_code}>
                      {a.account_code} · {a.account_name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="grid gap-1 text-xs">
              Amount (₹)
              <input type="number" min="1" value={jeAmountInr} onChange={(e) => setJeAmountInr(e.target.value)} required />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" className="btn-secondary text-xs" onClick={() => setShowNewJe(false)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                Post entry
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
