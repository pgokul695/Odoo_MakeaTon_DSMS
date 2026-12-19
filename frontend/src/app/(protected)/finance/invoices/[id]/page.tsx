"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { CreditCard, IndianRupee, Receipt } from "lucide-react";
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
  line_items: Array<{
    id: string;
    description: string;
    quantity: number;
    total_paise: number;
    is_government_fee: boolean;
  }>;
  payments: Array<{
    id: string;
    receipt_number: string;
    amount_paise: number;
    method: string;
    received_at: string;
  }>;
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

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
  const [showPayDlg, setShowPayDlg] = useState(false);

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

  async function recordPayment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/payments/manual`, {
        invoice_id: detail.invoice.id,
        learner_id: detail.invoice.learner_id,
        amount_paise: Math.round(Number(fd.get("amount_inr") || 0) * 100),
        method: String(fd.get("method") || "cash"),
        external_reference: String(fd.get("reference") || "").trim() || null,
      });
      setShowPayDlg(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function payWithRazorpay() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await openRazorpayCheckout({
        schoolId: school.id,
        invoiceId: detail.invoice.id,
        amountPaise: detail.invoice.outstanding_paise,
        invoiceNumber: detail.invoice.invoice_number,
        schoolName: school.name,
        learnerName: detail.invoice.learner_name,
      });
      setNotice(
        `Payment verified (${res.receipt_number}, ${fmtInr(res.allocated_paise)}).`,
      );
      await load();
    } catch (err) {
      if (err instanceof RazorpayCheckoutCancelledError) {
        setNotice("Razorpay checkout cancelled.");
      } else {
        setError((err as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  const inv = detail?.invoice;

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
                onClick={() => void payWithRazorpay()}
              >
                <CreditCard size={13} /> Pay online (Razorpay)
              </button>
              {perms.has("finance.collect") && (
                <button
                  type="button"
                  className="btn-secondary text-xs inline-flex items-center gap-1"
                  disabled={busy}
                  onClick={() => setShowPayDlg(true)}
                >
                  <IndianRupee size={13} /> Record payment
                </button>
              )}
            </div>
          ) : undefined
        }
        secondaryActions={
          inv ? (
            <Link href={`/learners/${inv.learner_id}`} className="btn-secondary text-xs">
              Open learner
            </Link>
          ) : undefined
        }
        summary={
          inv
            ? [
                { label: "Total invoiced", value: fmtInr(inv.total_paise) },
                { label: "Collected", value: fmtInr(inv.paid_paise) },
                { label: "Outstanding", value: fmtInr(inv.outstanding_paise) },
                { label: "Category", value: inv.billing_category.replaceAll("_", " ") },
              ]
            : undefined
        }
        loading={loading}
        error={error}
        onRetry={() => void load()}
      >
        {detail && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <section className="panel grid gap-2">
              <h2 className="text-base font-semibold">Line items</h2>
              {detail.line_items.map((li) => (
                <div key={li.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                  <div>
                    <span>{li.description}</span>
                    {li.is_government_fee && <span className="badge ml-2">Govt fee</span>}
                  </div>
                  <strong>{fmtInr(li.total_paise)}</strong>
                </div>
              ))}
            </section>

            <section className="panel grid gap-2">
              <h2 className="text-base font-semibold">Payments & receipts</h2>
              {detail.payments.length === 0 ? (
                <p className="text-sm text-muted">No payments allocated to this invoice yet.</p>
              ) : (
                detail.payments.map((p) => (
                  <div key={p.id} className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                    <div>
                      <span className="font-medium">{p.receipt_number}</span> · {p.method}
                      <div className="text-xs text-muted">
                        {new Date(p.received_at).toLocaleString()}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <strong>{fmtInr(p.amount_paise)}</strong>
                      <StatusBadge status="paid" />
                      <a
                        href={`/api/v1/schools/${school.id}/payments/${p.id}/receipt`}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-secondary text-xs inline-flex items-center gap-1"
                      >
                        <Receipt size={12} /> Receipt
                      </a>
                    </div>
                  </div>
                ))
              )}
            </section>
          </div>
        )}
      </RecordWorkspace>

      <Dialog open={showPayDlg} title="Record manual payment" onClose={() => setShowPayDlg(false)}>
        {inv && (
          <form onSubmit={recordPayment} className="grid gap-3">
            <FormField label="Amount (INR)" required>
              <input
                name="amount_inr"
                type="number"
                step="0.01"
                required
                defaultValue={(inv.outstanding_paise / 100).toFixed(2)}
              />
            </FormField>
            <FormField label="Payment method" required>
              <select name="method" defaultValue="cash">
                <option value="cash">Cash</option>
                <option value="upi">UPI</option>
                <option value="bank_transfer">Bank transfer</option>
              </select>
            </FormField>
            <FormField label="Reference / UTR">
              <input name="reference" placeholder="Optional reference" />
            </FormField>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary text-sm" onClick={() => setShowPayDlg(false)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-sm" disabled={busy}>
                Record payment
              </button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}
