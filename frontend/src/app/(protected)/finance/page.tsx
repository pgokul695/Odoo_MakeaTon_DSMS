"use client";
import { useCallback, useEffect, useState } from "react";
import { CreditCard, IndianRupee, Receipt, Search } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { api } from "../../../lib/api";

type InvoiceItem = {
  id: string;
  invoice_number: string;
  learner_id: string;
  learner_name: string | null;
  billing_category: string;
  payment_status: string;
  issue_date: string;
  due_date: string;
  total_paise: number;
  paid_paise: number;
  outstanding_paise: number;
  govt_fee_paise: number;
};

type PaymentItem = {
  id: string;
  receipt_number: string;
  amount_paise: number;
  allocated_paise: number;
  unapplied_paise: number;
  method: string;
  source: string;
  confirmation_status: string;
  received_at: string;
};

type CustodySummary = {
  cash_held_paise: number;
  awaiting_confirmation_paise: number;
  reconciled_paise: number;
  unhanded_payments: Array<{ id: string; receipt_number: string; amount_paise: number }>;
  handovers: Array<{
    id: string;
    expected_paise: number;
    actual_paise: number | null;
    difference_paise: number | null;
    status: string;
  }>;
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function FinancePage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const roles = new Set(school?.roles ?? []);
  const perms = new Set(school?.permissions ?? []);
  const isStaff = roles.has("owner") || roles.has("admin") || roles.has("office");
  const isInstructor = roles.has("instructor") && !isStaff;

  const [tab, setTab] = useState<"invoices" | "payments" | "cash" | "compensation" | "costs" | "reports">("invoices");
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [payments, setPayments] = useState<PaymentItem[]>([]);
  const [custody, setCustody] = useState<CustodySummary | null>(null);
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [vehicleCosts, setVehicleCosts] = useState<Array<{
    vehicle_id: string;
    fleet_code: string;
    fuel_paise: number;
    maintenance_paise: number;
    total_cost_paise: number;
    completed_lessons: number;
    cost_per_lesson_paise: number | null;
  }>>([]);
  const [earnings, setEarnings] = useState<Array<{
    id: string;
    activity_type: string;
    planned_minutes: number;
    amount_paise: number;
    status: string;
  }>>([]);

  const [detail, setDetail] = useState<{
    invoice: InvoiceItem;
    line_items: Array<{ id: string; description: string; quantity: number; total_paise: number; is_government_fee: boolean }>;
    payments: PaymentItem[];
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const qs = new URLSearchParams({ q, payment_status: statusFilter, page_size: "50" });
      const [invRes, pmtRes] = await Promise.all([
        api<{ items: InvoiceItem[] }>(`/schools/${school.id}/invoices/paged?${qs.toString()}`),
        api<{ items: PaymentItem[] }>(`/schools/${school.id}/payments`),
      ]);
      setInvoices(invRes.items);
      setPayments(pmtRes.items);

      if (perms.has("finance.collect")) {
        const cust = await api<CustodySummary>(`/schools/${school.id}/cash-custody`);
        setCustody(cust);
      }
      if (isStaff) {
        const [rep, vc, er] = await Promise.all([
          api<Record<string, unknown>>(`/schools/${school.id}/finance/reports?period=month`),
          api<{ items: typeof vehicleCosts }>(`/schools/${school.id}/finance/vehicle-costs`),
          api<{ items: typeof earnings }>(`/schools/${school.id}/compensation/earnings`),
        ]);
        setReport(rep);
        setVehicleCosts(vc.items);
        setEarnings(er.items);
      } else if (isInstructor) {
        const er = await api<{ items: typeof earnings }>(`/schools/${school.id}/compensation/earnings`);
        setEarnings(er.items);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, q, statusFilter, isStaff, isInstructor]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 100);
    return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  async function openInvoice(id: string) {
    if (!school) return;
    try {
      const res = await api<typeof detail>(`/schools/${school.id}/invoices/${id}`);
      setDetail(res);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function recordManualPayment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setFeedback("");
    const fd = new FormData(e.currentTarget);
    try {
      const res = await api<{ receipt_number: string }>(
        `/schools/${school.id}/payments/manual`,
        {
          invoice_id: detail.invoice.id,
          amount_paise: Math.round(Number(fd.get("amount_inr") || 0) * 100),
          method: String(fd.get("method") || "cash"),
          external_reference: String(fd.get("external_reference") || "") || null,
          notes: String(fd.get("notes") || "") || null,
        },
      );
      setFeedback(`Recorded payment (${res.receipt_number}).`);
      await openInvoice(detail.invoice.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function startRazorpayCheckout(inv: InvoiceItem) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const ord = await api<{
        attempt_id: string;
        order_id: string;
        amount_paise: number;
        key_id: string | null;
      }>(`/schools/${school.id}/invoices/${inv.id}/razorpay-order`, {
        amount_paise: inv.outstanding_paise,
      });
      setFeedback(`Razorpay order ${ord.order_id} created (${fmtInr(ord.amount_paise)}).`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitHandover() {
    if (!school || !custody || custody.unhanded_payments.length === 0) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/cash-handovers`, {
        payment_ids: custody.unhanded_payments.map((p) => p.id),
        remarks: "Submitted via finance workspace",
      });
      setFeedback("Cash handover submitted to office.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reconcileHandover(hoId: string, expectedPaise: number) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/cash-handovers/${hoId}/reconcile`, {
        actual_paise: expectedPaise,
      });
      setFeedback("Cash handover reconciled.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <IndianRupee size={22} /> Finance & Payments
          </h1>
          <p className="text-sm text-muted mt-0.5">
            {isInstructor
              ? "Record learner cash collections, track cash custody, and view earnings."
              : isStaff
                ? "Invoices, Razorpay & manual payments, cash reconciliation, compensation, and vehicle costs."
                : "View your invoices, installment schedule, online payments, and receipts."}
          </p>
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}
      {feedback && <div className="panel text-sm border-[var(--primary)]/40">{feedback}</div>}

      {report && isStaff && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="panel py-3">
            <div className="text-xs text-muted">Invoiced (Month)</div>
            <div className="text-xl font-semibold">{fmtInr(Number(report.total_invoiced_paise || 0))}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Collected (Month)</div>
            <div className="text-xl font-semibold">{fmtInr(Number(report.total_collected_paise || 0))}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Receivables</div>
            <div className="text-xl font-semibold">{fmtInr(Number(report.outstanding_receivables_paise || 0))}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Cash awaiting handover</div>
            <div className="text-xl font-semibold">{fmtInr(Number(report.cash_awaiting_handover_paise || 0))}</div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b border-[var(--border)] pb-2">
        <button type="button" className={tab === "invoices" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("invoices")}>
          Invoices ({invoices.length})
        </button>
        <button type="button" className={tab === "payments" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("payments")}>
          Payments ({payments.length})
        </button>
        {perms.has("finance.collect") && (
          <button type="button" className={tab === "cash" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("cash")}>
            Cash custody
          </button>
        )}
        {(isStaff || isInstructor) && (
          <button type="button" className={tab === "compensation" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("compensation")}>
            Earnings ({earnings.length})
          </button>
        )}
        {isStaff && (
          <button type="button" className={tab === "costs" ? "btn-primary text-xs" : "btn-secondary text-xs"} onClick={() => setTab("costs")}>
            Vehicle costs
          </button>
        )}
      </div>

      {tab === "invoices" && (
        <div className="grid gap-3">
          <div className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted pointer-events-none" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search invoice number..." style={{ paddingLeft: "2.25rem" }} />
            </div>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-auto">
              <option value="">All statuses</option>
              <option value="unpaid">Unpaid</option>
              <option value="partially_paid">Partially paid</option>
              <option value="paid">Paid</option>
              <option value="overdue">Overdue</option>
            </select>
          </div>
          <div className="panel p-0 overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                  <th className="p-3">Invoice</th>
                  <th className="p-3">Learner</th>
                  <th className="p-3">Total</th>
                  <th className="p-3">Outstanding</th>
                  <th className="p-3">Status</th>
                </tr>
              </thead>
              <tbody>
                {invoices.map((inv) => (
                  <tr
                    key={inv.id}
                    className="border-b border-[var(--border)] last:border-0 hover:bg-[var(--surface-hover)] cursor-pointer"
                    onClick={() => void openInvoice(inv.id)}
                  >
                    <td className="p-3 font-medium">{inv.invoice_number}</td>
                    <td className="p-3">{inv.learner_name || inv.learner_id}</td>
                    <td className="p-3">{fmtInr(inv.total_paise)}</td>
                    <td className="p-3 font-semibold">{fmtInr(inv.outstanding_paise)}</td>
                    <td className="p-3">
                      <span className={`badge ${inv.payment_status === "paid" ? "badge-success" : "badge-warning"}`}>
                        {inv.payment_status.replaceAll("_", " ")}
                      </span>
                    </td>
                  </tr>
                ))}
                {invoices.length === 0 && (
                  <tr>
                    <td colSpan={5} className="p-6 text-center text-muted">No invoices found.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "payments" && (
        <div className="panel p-0 overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                <th className="p-3">Receipt</th>
                <th className="p-3">Amount</th>
                <th className="p-3">Method</th>
                <th className="p-3">Status</th>
                <th className="p-3">Document</th>
              </tr>
            </thead>
            <tbody>
              {payments.map((p) => (
                <tr key={p.id} className="border-b border-[var(--border)] last:border-0">
                  <td className="p-3 font-medium">{p.receipt_number}</td>
                  <td className="p-3">{fmtInr(p.amount_paise)}</td>
                  <td className="p-3">{p.method.replaceAll("_", " ")}</td>
                  <td className="p-3"><span className="badge">{p.confirmation_status}</span></td>
                  <td className="p-3">
                    <a href={`/api/v1/schools/${school.id}/payments/${p.id}/receipt`} target="_blank" rel="noreferrer" className="text-xs inline-flex items-center gap-1">
                      <Receipt size={13} /> Receipt
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "cash" && custody && (
        <div className="grid gap-4">
          <div className="grid grid-cols-3 gap-3">
            <div className="panel py-3">
              <div className="text-xs text-muted">Cash held</div>
              <div className="text-xl font-semibold">{fmtInr(custody.cash_held_paise)}</div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Awaiting office</div>
              <div className="text-xl font-semibold">{fmtInr(custody.awaiting_confirmation_paise)}</div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Reconciled</div>
              <div className="text-xl font-semibold">{fmtInr(custody.reconciled_paise)}</div>
            </div>
          </div>
          {custody.unhanded_payments.length > 0 && (
            <button type="button" className="btn-primary w-fit text-xs" disabled={busy} onClick={() => void submitHandover()}>
              Submit {custody.unhanded_payments.length} cash collection(s) for handover
            </button>
          )}
          {custody.handovers.map((ho) => (
            <div key={ho.id} className="panel flex items-center justify-between text-sm">
              <div>
                Expected: <strong>{fmtInr(ho.expected_paise)}</strong> · <span className="badge">{ho.status}</span>
              </div>
              {isStaff && ho.status === "SUBMITTED" && (
                <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void reconcileHandover(ho.id, ho.expected_paise)}>
                  Confirm received
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === "compensation" && (
        <div className="grid gap-2">
          {earnings.map((e) => (
            <div key={e.id} className="panel flex items-center justify-between text-sm">
              <div>
                <span className="font-medium">{e.activity_type.replaceAll("_", " ")}</span> · {e.planned_minutes}m
              </div>
              <div className="flex items-center gap-2">
                <span className="font-semibold">{fmtInr(e.amount_paise)}</span>
                <span className="badge">{e.status}</span>
              </div>
            </div>
          ))}
          {earnings.length === 0 && <p className="text-sm text-muted">No instructor earnings calculated yet.</p>}
        </div>
      )}

      {tab === "costs" && (
        <div className="panel p-0 overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                <th className="p-3">Vehicle</th>
                <th className="p-3">Fuel</th>
                <th className="p-3">Maintenance</th>
                <th className="p-3">Total cost</th>
                <th className="p-3">Lessons</th>
                <th className="p-3">Cost / lesson</th>
              </tr>
            </thead>
            <tbody>
              {vehicleCosts.map((vc) => (
                <tr key={vc.vehicle_id} className="border-b border-[var(--border)] last:border-0">
                  <td className="p-3 font-medium">{vc.fleet_code}</td>
                  <td className="p-3">{fmtInr(vc.fuel_paise)}</td>
                  <td className="p-3">{fmtInr(vc.maintenance_paise)}</td>
                  <td className="p-3 font-semibold">{fmtInr(vc.total_cost_paise)}</td>
                  <td className="p-3">{vc.completed_lessons}</td>
                  <td className="p-3">{vc.cost_per_lesson_paise !== null ? fmtInr(vc.cost_per_lesson_paise) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Drawer
        open={Boolean(detail)}
        onClose={() => setDetail(null)}
        title={detail ? `Invoice ${detail.invoice.invoice_number}` : "Invoice"}
      >
        {detail && (
          <div className="grid gap-4 text-sm">
            <div className="grid grid-cols-3 gap-2">
              <div><span className="text-xs text-muted">Total</span><p className="font-semibold">{fmtInr(detail.invoice.total_paise)}</p></div>
              <div><span className="text-xs text-muted">Paid</span><p className="font-semibold">{fmtInr(detail.invoice.paid_paise)}</p></div>
              <div><span className="text-xs text-muted">Outstanding</span><p className="font-semibold">{fmtInr(detail.invoice.outstanding_paise)}</p></div>
            </div>
            <div className="grid gap-1.5 border-t border-[var(--border)] pt-3">
              {detail.line_items.map((li) => (
                <div key={li.id} className="flex justify-between text-xs">
                  <span>{li.description} {li.is_government_fee ? "(Govt fee)" : ""}</span>
                  <span>{fmtInr(li.total_paise)}</span>
                </div>
              ))}
            </div>
            {detail.invoice.outstanding_paise > 0 && (
              <button
                type="button"
                className="btn-secondary text-xs inline-flex items-center justify-center gap-1.5"
                disabled={busy}
                onClick={() => void startRazorpayCheckout(detail.invoice)}
              >
                <CreditCard size={14} /> Pay online (Razorpay)
              </button>
            )}
            {perms.has("finance.collect") && detail.invoice.outstanding_paise > 0 && (
              <form onSubmit={recordManualPayment} className="grid gap-2 border-t border-[var(--border)] pt-3">
                <h3 className="text-xs font-semibold uppercase text-muted">Record offline payment</h3>
                <div className="grid grid-cols-2 gap-2">
                  <input name="amount_inr" type="number" min={1} defaultValue={Math.round(detail.invoice.outstanding_paise / 100)} required />
                  <select name="method" defaultValue="cash">
                    <option value="cash">Cash</option>
                    <option value="external_upi">External UPI</option>
                    <option value="bank_transfer">Bank transfer</option>
                  </select>
                </div>
                <input name="external_reference" placeholder="Reference / UTR (optional)" />
                <button type="submit" className="btn-primary text-xs" disabled={busy}>
                  Record payment
                </button>
              </form>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
