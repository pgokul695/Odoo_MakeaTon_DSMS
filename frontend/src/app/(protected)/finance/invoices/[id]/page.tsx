"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { CreditCard, ExternalLink, IndianRupee, Receipt } from "lucide-react";
import { useWorkspace } from "../../../../../components/WorkspaceContext";
import { Dialog } from "../../../../../components/ui/Dialog";
import { FormField } from "../../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../../components/ui/RecordWorkspace";
import { StatusBadge } from "../../../../../components/ui/StatusBadge";
import { api } from "../../../../../lib/api";
import {
  openRazorpayCheckout,
  RazorpayCheckoutCancelledError,
} from "../../../../../lib/razorpay";

type PaymentItem = {
  id: string;
  receipt_number: string;
  amount_paise: number;
  allocated_paise: number;
  unapplied_paise: number;
  currency: string;
  method: string;
  source: string;
  external_reference?: string | null;
  gateway_payment_id?: string | null;
  collector_name?: string | null;
  notes?: string | null;
  confirmation_status: string;
  received_at: string;
};

type ReceiptData = {
  payment_id: string;
  receipt_number: string;
  invoice_number: string | null;
  learner_name: string | null;
  amount_paise: number;
  allocated_paise: number;
  unapplied_paise: number;
  method: string;
  source: string;
  confirmation_status: string;
  received_at: string;
  external_reference: string | null;
  gateway_payment_id: string | null;
  collector_name: string | null;
  notes: string | null;
  school_name: string;
  invoice_total_paise: number | null;
  invoice_paid_paise: number | null;
  invoice_outstanding_paise: number | null;
};

type InvoiceDetail = {
  invoice: {
    id: string;
    invoice_number: string;
    learner_id: string;
    learner_name?: string | null;
    billing_category: string;
    payment_status: string;
    issue_date: string;
    due_date: string;
    total_paise: number;
    paid_paise: number;
    outstanding_paise: number;
  };
  payment_policy?: {
    allow_partial_payments: boolean;
    min_installment_paise: number;
    require_full_payment_before_training: boolean;
  };
  line_items: Array<{
    id: string;
    description: string;
    quantity: number;
    total_paise: number;
    is_government_fee: boolean;
  }>;
  payments: PaymentItem[];
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(paise / 100);
}

const SOURCE_LABELS: Record<string, string> = {
  razorpay: "Razorpay Verified",
  instructor_cash: "Instructor Cash",
  manual_office: "Office Recorded",
};

export default function InvoiceWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const perms = new Set(school?.permissions ?? []);

  const [detail, setDetail] = useState<InvoiceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Online Razorpay modal state
  const [showRazorpayDlg, setShowRazorpayDlg] = useState(false);
  const [payMode, setPayMode] = useState<"full" | "custom">("full");
  const [customInr, setCustomInr] = useState("");
  const [onlineErr, setOnlineErr] = useState("");

  // Manual offline collection modal state
  const [showPayDlg, setShowPayDlg] = useState(false);
  const [manualInr, setManualInr] = useState("");

  // Receipt viewer modal state
  const [receipt, setReceipt] = useState<ReceiptData | null>(null);

  const apiBase =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const res = await api<InvoiceDetail>(`/schools/${school.id}/invoices/${id}`);
      setDetail(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [school, id]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  const inv = detail?.invoice;
  const policy = detail?.payment_policy;
  const allowPartial = policy?.allow_partial_payments ?? true;
  const minInstPaise = Math.max(100, policy?.min_installment_paise ?? 100);

  function openOnlineModal() {
    if (!inv) return;
    setPayMode("full");
    setCustomInr(String(inv.outstanding_paise / 100));
    setOnlineErr("");
    setShowRazorpayDlg(true);
  }

  function openManualModal() {
    if (!inv) return;
    setManualInr(String(inv.outstanding_paise / 100));
    setError("");
    setShowPayDlg(true);
  }

  const parsedOnlinePaise = inv
    ? payMode === "full"
      ? inv.outstanding_paise
      : Math.round(Number(customInr || 0) * 100)
    : 0;

  const projectedRemainingPaise = inv
    ? Math.max(0, inv.outstanding_paise - (Number.isFinite(parsedOnlinePaise) ? parsedOnlinePaise : 0))
    : 0;

  async function payWithRazorpay(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail || !inv) return;
    setOnlineErr("");

    if (!Number.isFinite(parsedOnlinePaise) || parsedOnlinePaise < 100) {
      setOnlineErr("Minimum online payment is ₹1.00.");
      return;
    }
    if (parsedOnlinePaise > inv.outstanding_paise) {
      setOnlineErr("Payment amount cannot exceed the outstanding balance.");
      return;
    }
    if (!allowPartial && parsedOnlinePaise !== inv.outstanding_paise) {
      setOnlineErr("School policy requires full payment of the outstanding balance.");
      return;
    }
    if (
      allowPartial &&
      parsedOnlinePaise < inv.outstanding_paise &&
      inv.outstanding_paise >= minInstPaise &&
      parsedOnlinePaise < minInstPaise
    ) {
      setOnlineErr(`Minimum partial payment is ${fmtInr(minInstPaise)}.`);
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await openRazorpayCheckout({
        schoolId: school.id,
        invoiceId: inv.id,
        amountPaise: parsedOnlinePaise,
        invoiceNumber: inv.invoice_number,
        schoolName: school.name,
        learnerName: inv.learner_name,
      });
      setShowRazorpayDlg(false);
      setNotice(
        `Payment verified (${res.receipt_number}, ${fmtInr(res.allocated_paise)}).`,
      );
      await load();
    } catch (err) {
      if (err instanceof RazorpayCheckoutCancelledError) {
        setOnlineErr("Razorpay checkout cancelled. No funds were captured.");
      } else {
        setOnlineErr((err as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  async function recordPayment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    const amountPaise = Math.round(Number(manualInr || 0) * 100);
    const receivedRaw = String(fd.get("received_at") || "").trim();
    try {
      const res = await api<{ receipt_number: string; allocated_paise: number }>(
        `/schools/${school.id}/payments/manual`,
        {
          invoice_id: detail.invoice.id,
          amount_paise: amountPaise,
          method: String(fd.get("method") || "cash"),
          external_reference: String(fd.get("reference") || "").trim() || null,
          received_at: receivedRaw ? new Date(receivedRaw).toISOString() : null,
          notes: String(fd.get("notes") || "").trim() || null,
        },
      );
      setShowPayDlg(false);
      setNotice(
        `Payment recorded (${res.receipt_number}, ${fmtInr(res.allocated_paise)}).`,
      );
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openReceipt(paymentId: string) {
    if (!school) return;
    setError("");
    try {
      const data = await api<ReceiptData>(
        `/schools/${school.id}/payments/${paymentId}/receipt/data`,
      );
      setReceipt(data);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="grid gap-4">
      {notice && <p className="notice">{notice}</p>}
      <RecordWorkspace
        backHref="/finance"
        backLabel="Finance & invoices"
        breadcrumbs={[
          { label: "Finance", href: "/finance" },
          { label: inv?.invoice_number || "Invoice" },
        ]}
        title={inv?.invoice_number || "Invoice"}
        status={inv?.payment_status}
        subtitle={
          inv
            ? `Issued ${inv.issue_date} · Due ${inv.due_date}${inv.learner_name ? ` · ${inv.learner_name}` : ""}`
            : undefined
        }
        primaryAction={
          inv && inv.outstanding_paise > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn-primary text-xs inline-flex items-center gap-1"
                disabled={busy}
                onClick={openOnlineModal}
              >
                <CreditCard size={13} /> Pay online (Razorpay)
              </button>
              {perms.has("finance.collect") && (
                <button
                  type="button"
                  className="btn-secondary text-xs inline-flex items-center gap-1"
                  disabled={busy}
                  onClick={openManualModal}
                >
                  <IndianRupee size={13} /> Record payment
                </button>
              )}
            </div>
          ) : undefined
        }
        secondaryActions={
          inv ? (
            <div className="flex flex-wrap items-center gap-2">
              <a
                href={`${apiBase}/schools/${school.id}/invoices/${inv.id}/document`}
                target="_blank"
                rel="noreferrer"
                className="btn-secondary text-xs inline-flex items-center gap-1"
              >
                <ExternalLink size={13} /> Printable invoice
              </a>
              <Link href={`/learners/${inv.learner_id}`} className="btn-secondary text-xs">
                Open learner
              </Link>
            </div>
          ) : undefined
        }
        summary={
          inv
            ? [
                { label: "Total invoiced", value: fmtInr(inv.total_paise) },
                { label: "Collected", value: fmtInr(inv.paid_paise) },
                { label: "Outstanding", value: fmtInr(inv.outstanding_paise) },
                { label: "Due date", value: inv.due_date },
              ]
            : undefined
        }
        loading={loading}
        error={error}
        onRetry={() => void load()}
      >
        {detail && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <section className="panel grid gap-2 content-start">
              <h2 className="text-base font-semibold">Line items</h2>
              {detail.line_items.map((li) => (
                <div
                  key={li.id}
                  className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm"
                >
                  <div>
                    <span>{li.description}</span>
                    {li.is_government_fee && (
                      <span className="badge ml-2">Govt fee</span>
                    )}
                  </div>
                  <strong>{fmtInr(li.total_paise)}</strong>
                </div>
              ))}
            </section>

            <section className="panel grid gap-2 content-start">
              <h2 className="text-base font-semibold">Payments &amp; receipts</h2>
              {detail.payments.length === 0 ? (
                <p className="text-sm text-muted">
                  No payments allocated to this invoice yet.
                </p>
              ) : (
                detail.payments.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2.5 border-b border-[var(--border)] last:border-0 text-sm"
                  >
                    <div className="grid gap-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-semibold">{p.receipt_number}</span>
                        <span className="text-xs text-muted">
                          · {p.method.replaceAll("_", " ")}
                        </span>
                        <span className="rounded-full border border-border bg-[var(--card-elevated)] px-2 py-0.5 text-[11px]">
                          {SOURCE_LABELS[p.source] || p.source}
                        </span>
                      </div>
                      <div className="text-xs text-muted">
                        {new Date(p.received_at).toLocaleString()}
                        {p.gateway_payment_id ? ` · ${p.gateway_payment_id}` : ""}
                        {p.external_reference ? ` · Ref: ${p.external_reference}` : ""}
                        {p.collector_name ? ` · Collected by ${p.collector_name}` : ""}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <strong>{fmtInr(p.amount_paise)}</strong>
                      <StatusBadge status={p.confirmation_status} />
                      <button
                        type="button"
                        onClick={() => void openReceipt(p.id)}
                        className="btn-secondary text-xs inline-flex items-center gap-1"
                      >
                        <Receipt size={12} /> Receipt
                      </button>
                    </div>
                  </div>
                ))
              )}
            </section>
          </div>
        )}
      </RecordWorkspace>

      {/* Online Razorpay Payment Modal (Full or Custom Partial Amount) */}
      <Dialog
        open={showRazorpayDlg}
        onClose={() => setShowRazorpayDlg(false)}
        title="Pay online via Razorpay"
        description={
          inv
            ? `Invoice ${inv.invoice_number} · Outstanding balance: ${fmtInr(inv.outstanding_paise)}`
            : undefined
        }
      >
        {inv && (
          <form onSubmit={payWithRazorpay} className="grid gap-4">
            {onlineErr && <p role="alert">{onlineErr}</p>}
            {allowPartial && (
              <div className="flex gap-2">
                <button
                  type="button"
                  className={payMode === "full" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                  onClick={() => {
                    setPayMode("full");
                    setCustomInr(String(inv.outstanding_paise / 100));
                    setOnlineErr("");
                  }}
                >
                  Pay full ({fmtInr(inv.outstanding_paise)})
                </button>
                <button
                  type="button"
                  className={payMode === "custom" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                  onClick={() => {
                    setPayMode("custom");
                    setOnlineErr("");
                  }}
                >
                  Pay custom amount
                </button>
              </div>
            )}

            {payMode === "custom" && allowPartial && (
              <div className="grid gap-2">
                <FormField label="Amount to pay (INR)" required>
                  <input
                    type="number"
                    step="0.01"
                    min={1}
                    max={inv.outstanding_paise / 100}
                    required
                    value={customInr}
                    onChange={(e) => {
                      setCustomInr(e.target.value);
                      setOnlineErr("");
                    }}
                  />
                </FormField>
                <div className="flex flex-wrap gap-1.5">
                  {[100000, 200000, Math.round(inv.outstanding_paise / 2)]
                    .filter((p) => p >= minInstPaise && p < inv.outstanding_paise)
                    .map((presetPaise, idx) => (
                      <button
                        key={idx}
                        type="button"
                        className="btn-secondary text-xs"
                        onClick={() => setCustomInr(String(presetPaise / 100))}
                      >
                        {fmtInr(presetPaise)}
                      </button>
                    ))}
                </div>
              </div>
            )}

            <div className="rounded-xl border border-border bg-[var(--card-elevated)] p-3 text-xs grid gap-1">
              <div className="flex justify-between">
                <span className="text-muted">Current outstanding</span>
                <strong>{fmtInr(inv.outstanding_paise)}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Paying now</span>
                <strong>
                  {Number.isFinite(parsedOnlinePaise) && parsedOnlinePaise > 0
                    ? fmtInr(parsedOnlinePaise)
                    : "₹0"}
                </strong>
              </div>
              <div className="flex justify-between border-t border-border pt-1 mt-1">
                <span className="text-muted">Projected remaining balance</span>
                <strong>{fmtInr(projectedRemainingPaise)}</strong>
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => setShowRazorpayDlg(false)}
              >
                Cancel
              </button>
              <button type="submit" className="btn-primary text-xs" disabled={busy}>
                <CreditCard size={13} />
                {busy ? "Opening Razorpay…" : "Proceed to Razorpay"}
              </button>
            </div>
          </form>
        )}
      </Dialog>

      {/* Manual Offline Payment Collection Modal */}
      <Dialog
        open={showPayDlg}
        onClose={() => setShowPayDlg(false)}
        title="Record payment"
        description={
          inv
            ? `Record cash, direct UPI, or bank transfer against ${inv.invoice_number} (outstanding ${fmtInr(inv.outstanding_paise)}).`
            : undefined
        }
      >
        <form onSubmit={recordPayment} className="grid gap-3">
          <FormField label="Amount received (INR)" required>
            <input
              name="amount_inr"
              type="number"
              step="0.01"
              min={1}
              max={inv ? inv.outstanding_paise / 100 : undefined}
              required
              value={manualInr}
              onChange={(e) => setManualInr(e.target.value)}
            />
          </FormField>
          <FormField label="Payment method" required>
            <select name="method" defaultValue="cash">
              <option value="cash">Cash</option>
              <option value="external_upi">Direct UPI transfer (Manual)</option>
              <option value="bank_transfer">Bank transfer (NEFT/IMPS/RTGS)</option>
            </select>
          </FormField>
          <FormField label="Received date & time (optional)">
            <input name="received_at" type="datetime-local" />
          </FormField>
          <FormField label="Transaction reference (optional)">
            <input name="reference" placeholder="UTR / UPI ref / manual receipt #" />
          </FormField>
          <FormField label="Notes (optional)">
            <input name="notes" placeholder="Collector notes" />
          </FormField>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              className="btn-secondary text-xs"
              onClick={() => setShowPayDlg(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              {busy ? "Recording…" : "Save payment"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* Payment Receipt Viewer Modal */}
      <Dialog
        open={Boolean(receipt)}
        onClose={() => setReceipt(null)}
        title={receipt ? `Receipt ${receipt.receipt_number}` : "Payment Receipt"}
        description={receipt?.school_name}
      >
        {receipt && (
          <div className="grid gap-3 text-sm">
            <div className="rounded-xl border border-border bg-[var(--card-elevated)] p-3.5 grid gap-1.5 text-xs">
              <div className="flex justify-between">
                <span className="text-muted">Receipt number</span>
                <strong>{receipt.receipt_number}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Invoice</span>
                <strong>{receipt.invoice_number || "—"}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Learner</span>
                <strong>{receipt.learner_name || "—"}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Amount paid</span>
                <strong className="text-sm">{fmtInr(receipt.amount_paise)}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Method &amp; source</span>
                <span>
                  {receipt.method.replaceAll("_", " ")} (
                  {SOURCE_LABELS[receipt.source] || receipt.source})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Received at</span>
                <span>{new Date(receipt.received_at).toLocaleString()}</span>
              </div>
              {(receipt.gateway_payment_id || receipt.external_reference) && (
                <div className="flex justify-between">
                  <span className="text-muted">Reference</span>
                  <span className="font-mono">
                    {receipt.gateway_payment_id || receipt.external_reference}
                  </span>
                </div>
              )}
              {receipt.collector_name && (
                <div className="flex justify-between">
                  <span className="text-muted">Collected by</span>
                  <span>{receipt.collector_name}</span>
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2">
              <a
                href={`${apiBase}/schools/${school.id}/payments/${receipt.payment_id}/receipt`}
                target="_blank"
                rel="noreferrer"
                className="btn-secondary text-xs inline-flex items-center gap-1"
              >
                <ExternalLink size={12} /> Open printable HTML
              </a>
              <button
                type="button"
                className="btn-primary text-xs"
                onClick={() => setReceipt(null)}
              >
                Close
              </button>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}
