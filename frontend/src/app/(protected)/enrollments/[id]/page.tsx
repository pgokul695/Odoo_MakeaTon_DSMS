"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import {
  AgreementAcknowledgementDialog,
  type ApplicableAgreement,
} from "../../../../components/enrollments/AgreementAcknowledgementDialog";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { Dialog } from "../../../../components/ui/Dialog";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type EnrollmentDetail = {
  id: string;
  enrollment_code: string;
  learner_id: string;
  learner_name?: string | null;
  course_snapshot: {
    name: string;
    code: string;
    version: number;
    practical_lesson_count: number;
    lesson_duration_minutes: number;
    included_services: string[];
  };
  agreed_price_paise: number;
  status: string;
  pickup_required: boolean;
  pickup_address: string | null;
  effective_instructor_preference?: string | null;
  activation_status?: {
    ready_for_activation: boolean;
    blocking_reasons: string[];
    next_action: { key: string; label: string } | null;
    documents_count: number;
    invoice: {
      id: string;
      invoice_number: string;
      total_paise: number;
      paid_paise: number;
      outstanding_paise: number;
      document_status: string;
    } | null;
    payment_policy: {
      enrollment_approval_policy: string;
      require_full_payment_before_training: boolean;
      min_activation_payment_paise: number;
    };
  };
  applicable_agreement?: ApplicableAgreement;
  agreement: {
    id: string;
    agreement_version: string;
    signature_name: string;
    signer_relationship?: string | null;
    acknowledgement_method?: string | null;
    recorded_by_name?: string | null;
    notes?: string | null;
    accepted_at: string;
  } | null;
  status_history: Array<{
    id: string;
    from_status: string | null;
    to_status: string;
    note: string | null;
    created: string;
  }>;
};

type EntitlementRow = {
  id: string;
  activity_type: string;
  total_units: number;
  reserved_units: number;
  consumed_units: number;
  remaining_units: number;
};

function fmtInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function EnrollmentWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [detail, setDetail] = useState<EnrollmentDetail | null>(null);
  const [entitlements, setEntitlements] = useState<EntitlementRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showAgreeDlg, setShowAgreeDlg] = useState(false);
  const [showApproveDlg, setShowApproveDlg] = useState(false);
  const [showRejectDlg, setShowRejectDlg] = useState(false);
  const [showInfoDlg, setShowInfoDlg] = useState(false);
  const [actionReason, setActionReason] = useState("");
  const [emailNotice, setEmailNotice] = useState("");

  const canApprove = school?.permissions.includes("enrollments.approve");

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const [enr, ent] = await Promise.all([
        api<EnrollmentDetail>(`/schools/${school.id}/enrollments/${id}`),
        api<{ items: EntitlementRow[] }>(
          `/schools/${school.id}/enrollments/${id}/entitlements`,
        )
          .then((r) => r.items)
          .catch(() => []),
      ]);
      setDetail(enr);
      setEntitlements(ent);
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
    async function runApprove() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}/approve`, {
        note: actionReason.trim() || null,
      });
      setActionReason("");
      setShowApproveDlg(false);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runRejectOrInfo(kind: "reject" | "request-info") {
    if (!school || !detail) return;
    if (actionReason.trim().length < 3) {
      setError("Please enter a brief reason (at least 3 characters).");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}/${kind}`, {
        reason: actionReason.trim(),
      });
      setActionReason("");
      setShowRejectDlg(false);
      setShowInfoDlg(false);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function resendAgreementEmail() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setEmailNotice("");
    try {
      const res = await api<{ status: string; error_message?: string | null }>(
        `/schools/${school.id}/enrollments/${detail.id}/agreement/resend`,
        {},
      );
      setEmailNotice(
        res.status === "FAILED"
          ? `Email failed: ${res.error_message || "provider error"}`
          : "Acknowledgement confirmation email queued/sent.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  function switchTab(next: string) {
    setTab(next);
    router.replace(`/enrollments/${id}?tab=${next}`, { scroll: false });
  }

  async function updateStatus(status: string) {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}`, { status }, "PATCH");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runApprove() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}/approve`, {
        note: actionReason.trim() || null,
      });
      setActionReason("");
      setShowApproveDlg(false);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runRejectOrInfo(kind: "reject" | "request-info") {
    if (!school || !detail) return;
    if (actionReason.trim().length < 3) {
      setError("Please enter a brief reason (at least 3 characters).");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}/${kind}`, {
        reason: actionReason.trim(),
      });
      setActionReason("");
      setShowRejectDlg(false);
      setShowInfoDlg(false);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function resendAgreementEmail() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setEmailNotice("");
    try {
      const res = await api<{ status: string; error_message?: string | null }>(
        `/schools/${school.id}/enrollments/${detail.id}/agreement/resend`,
        {},
      );
      setEmailNotice(
        res.status === "FAILED"
          ? `Email failed: ${res.error_message || "provider error"}`
          : "Acknowledgement confirmation email queued/sent.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4">
      <RecordWorkspace
        backHref="/enrollments"
        backLabel="All enrollments"
        breadcrumbs={[
          { label: "Enrollments", href: "/enrollments" },
          { label: detail?.enrollment_code || "Record" },
        ]}
        title={detail?.course_snapshot.name || "Enrollment"}
        identifier={detail?.enrollment_code}
        status={detail?.status}
        primaryAction={
          detail && canApprove && detail.status === "PENDING_APPROVAL" ? (
            <button
              type="button"
              className="btn-primary text-xs inline-flex items-center gap-1"
              disabled={busy}
              onClick={() => {
                setActionReason("");
                setShowApproveDlg(true);
              }}
            >
              <CheckCircle2 size={14} /> Approve enrollment
            </button>
          ) : detail && canApprove && detail.status === "APPROVED" ? (
            detail.activation_status?.ready_for_activation ? (
              <button
                type="button"
                className="btn-primary text-xs inline-flex items-center gap-1"
                disabled={busy}
                onClick={() => void updateStatus("ACTIVE")}
              >
                <CheckCircle2 size={14} /> Activate enrollment
              </button>
            ) : detail.activation_status?.invoice ? (
              <Link
                href={`/finance/invoices/${detail.activation_status.invoice.id}`}
                className="btn-primary text-xs"
              >
                Collect payment
              </Link>
            ) : (
              <Link href="/finance" className="btn-primary text-xs">
                Open finance
              </Link>
            )
          ) : detail ? (
            <Link href={`/learners/${detail.learner_id}`} className="btn-secondary text-xs">
              Open learner workspace
            </Link>
          ) : undefined
        }
        secondaryActions={
          detail ? (
            <>
              {!detail.agreement ? (
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => setShowAgreeDlg(true)}
                >
                  Acknowledge agreement
                </button>
              ) : null}
              {canApprove && detail.status === "PENDING_APPROVAL" ? (
                <>
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    disabled={busy}
                    onClick={() => {
                      setActionReason("");
                      setShowInfoDlg(true);
                    }}
                  >
                    Request info
                  </button>
                  <button
                    type="button"
                    className="btn-secondary text-xs text-danger"
                    disabled={busy}
                    onClick={() => {
                      setActionReason("");
                      setShowRejectDlg(true);
                    }}
                  >
                    Reject
                  </button>
                </>
              ) : null}
            </>
          ) : undefined
        }
        summary={
          detail
            ? [
                { label: "Agreed price", value: fmtInr(detail.agreed_price_paise) },
                {
                  label: "Practical lessons",
                  value: `${detail.course_snapshot.practical_lesson_count} × ${detail.course_snapshot.lesson_duration_minutes}m`,
                },
                {
                  label: "Home pickup",
                  value: detail.pickup_required ? detail.pickup_address || "Yes" : "No",
                },
                {
                  label: "Agreement",
                  value: detail.agreement ? `Signed by ${detail.agreement.signature_name}` : "Pending",
                },
              ]
            : undefined
        }
        tabs={[
          { id: "overview", label: "Overview" },
          { id: "entitlements", label: "Lesson entitlements", count: entitlements.length },
          { id: "activity", label: "Activity", count: detail?.status_history.length },
        ]}
        activeTab={tab}
        onTabChange={switchTab}
        loading={loading}
        error={error}
        onRetry={() => void load()}
      >
        {detail && tab === "overview" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {detail.activation_status &&
            !["ACTIVE", "COMPLETED", "CANCELLED", "REJECTED"].includes(detail.status) ? (
              <section className="panel md:col-span-2 grid gap-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold">Activation requirements</h2>
                  <StatusBadge
                    status={
                      detail.activation_status.ready_for_activation
                        ? "READY"
                        : detail.status
                    }
                  />
                </div>
                {detail.activation_status.blocking_reasons.length > 0 ? (
                  <ul className="list-disc pl-5 text-sm text-muted grid gap-1">
                    {detail.activation_status.blocking_reasons.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-muted">
                    All prerequisites are satisfied. Ready for activation.
                  </p>
                )}
                {detail.activation_status.invoice ? (
                  <p className="text-xs text-muted">
                    Invoice {detail.activation_status.invoice.invoice_number}: paid{" "}
                    {fmtInr(detail.activation_status.invoice.paid_paise)} of{" "}
                    {fmtInr(detail.activation_status.invoice.total_paise)} (outstanding{" "}
                    {fmtInr(detail.activation_status.invoice.outstanding_paise)}).
                  </p>
                ) : null}
              </section>
            ) : null}
            <section className="panel grid gap-2">
              <h2 className="text-base font-semibold">Course snapshot</h2>
              <p className="text-sm text-muted">
                {detail.course_snapshot.code} (v{detail.course_snapshot.version})
              </p>
              {detail.course_snapshot.included_services?.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-1">
                  {detail.course_snapshot.included_services.map((s) => (
                    <span key={s} className="badge">
                      {s}
                    </span>
                  ))}
                </div>
              )}
            </section>

            <section className="panel grid gap-2">
              <h2 className="text-base font-semibold">Agreement & status</h2>
              {detail.agreement ? (
                <div className="grid gap-1 text-sm">
                  <p>
                    Signed by <strong>{detail.agreement.signature_name}</strong>
                    {detail.agreement.signer_relationship
                      ? ` (${detail.agreement.signer_relationship})`
                      : ""}{" "}
                    on {new Date(detail.agreement.accepted_at).toLocaleString()}.
                  </p>
                  <p className="text-xs text-muted">
                    Version {detail.agreement.agreement_version}
                    {detail.agreement.acknowledgement_method
                      ? ` · ${detail.agreement.acknowledgement_method.replace(/_/g, " ")}`
                      : ""}
                    {detail.agreement.recorded_by_name
                      ? ` · Recorded by ${detail.agreement.recorded_by_name}`
                      : ""}
                  </p>
                  {detail.agreement.notes ? (
                    <p className="text-xs text-muted">
                      Notes: {detail.agreement.notes}
                    </p>
                  ) : null}
                </div>
              ) : (
                <p className="text-sm text-muted">
                  Agreement acknowledgement has not been recorded yet.
                </p>
              )}
              {emailNotice ? (
                <p className="text-xs text-muted">{emailNotice}</p>
              ) : null}
              <div className="flex flex-wrap gap-2 mt-2">
                {detail.agreement ? (
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    disabled={busy}
                    onClick={resendAgreementEmail}
                  >
                    Resend acknowledgement email
                  </button>
                ) : null}
                <Link href="/finance" className="btn-secondary text-xs">
                  View invoices & payments
                </Link>
                <Link href="/schedule" className="btn-secondary text-xs">
                  Schedule lessons
                </Link>
              </div>
            </section>
          </div>
        )}

        {detail && tab === "entitlements" && (
          <div className="panel grid gap-3">
            <h2 className="text-base font-semibold">Lesson credit entitlements</h2>
            {entitlements.length === 0 ? (
              <p className="text-sm text-muted">No entitlement ledger entries found.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                      <th className="p-2.5">Activity</th>
                      <th className="p-2.5">Total</th>
                      <th className="p-2.5">Reserved</th>
                      <th className="p-2.5">Consumed</th>
                      <th className="p-2.5">Remaining</th>
                    </tr>
                  </thead>
                  <tbody>
                    {entitlements.map((ent) => (
                      <tr key={ent.id} className="border-b border-[var(--border)] last:border-0">
                        <td className="p-2.5 font-medium">
                          {ent.activity_type.replaceAll("_", " ")}
                        </td>
                        <td className="p-2.5">{ent.total_units}</td>
                        <td className="p-2.5">{ent.reserved_units}</td>
                        <td className="p-2.5">{ent.consumed_units}</td>
                        <td className="p-2.5 font-semibold">{ent.remaining_units}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {detail && tab === "activity" && (
          <div className="panel grid gap-2">
            <h2 className="text-base font-semibold">Status history</h2>
            {detail.status_history.map((h) => (
              <div
                key={h.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-[var(--border)] last:border-0 text-sm"
              >
                <div className="flex items-center gap-2">
                  <StatusBadge status={h.to_status} />
                  {h.note && <span className="text-xs text-muted">{h.note}</span>}
                </div>
                <span className="text-xs text-muted">
                  {new Date(h.created).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </RecordWorkspace>

      {school && detail && detail.applicable_agreement ? (
        <AgreementAcknowledgementDialog
          open={showAgreeDlg}
          onClose={() => setShowAgreeDlg(false)}
          schoolId={school.id}
          enrollmentId={detail.id}
          learnerName={detail.learner_name || "Learner"}
          courseName={detail.course_snapshot?.name || "Driving Course"}
          agreedPricePaise={detail.agreed_price_paise}
          applicableAgreement={detail.applicable_agreement}
          userRoles={school.roles ?? []}
          canApprove={Boolean(canApprove)}
          onSuccess={load}
        />
      ) : null}

      {detail ? (
        <>
          <Dialog
            open={showApproveDlg}
            onClose={() => setShowApproveDlg(false)}
            title="Approve enrollment"
            description="Review the enrollment summary before approving."
          >
            <div className="grid gap-3 text-sm">
              <div className="rounded-xl border border-border bg-[var(--bg)] p-3 grid gap-1.5 text-xs">
                <div className="flex justify-between">
                  <span className="text-muted">Learner</span>
                  <strong>{detail.learner_name || "Learner"}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Course</span>
                  <strong>{detail.course_snapshot.name}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Agreed fee</span>
                  <strong>{fmtInr(detail.agreed_price_paise)}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Agreement</span>
                  <strong>
                    {detail.agreement
                      ? `Signed by ${detail.agreement.signature_name}`
                      : "Pending"}
                  </strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Learner documents</span>
                  <strong>{detail.activation_status?.documents_count ?? 0} uploaded</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Instructor preference</span>
                  <strong>
                    {(detail.effective_instructor_preference || "no_preference").replace(
                      /_/g,
                      " ",
                    )}
                  </strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted">Payment policy</span>
                  <strong>
                    {detail.activation_status?.payment_policy
                      .require_full_payment_before_training
                      ? "Full payment required before training"
                      : (detail.activation_status?.payment_policy
                            .min_activation_payment_paise || 0) > 0
                        ? `Minimum ${fmtInr(
                            detail.activation_status!.payment_policy
                              .min_activation_payment_paise,
                          )} before activation`
                        : "Training permitted before full payment"}
                  </strong>
                </div>
              </div>
              <label className="grid gap-1 text-xs">
                Approval note (optional)
                <input
                  value={actionReason}
                  onChange={(e) => setActionReason(e.target.value)}
                  placeholder="Optional note for enrollment history"
                />
              </label>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => setShowApproveDlg(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary text-xs"
                  disabled={busy}
                  onClick={() => void runApprove()}
                >
                  {busy ? "Approving…" : "Confirm approval"}
                </button>
              </div>
            </div>
          </Dialog>

          <Dialog
            open={showRejectDlg}
            onClose={() => setShowRejectDlg(false)}
            title="Reject enrollment"
            description="Provide a clear reason for rejecting this enrollment."
          >
            <div className="grid gap-3 text-sm">
              <label className="grid gap-1 text-xs">
                Rejection reason
                <textarea
                  rows={3}
                  value={actionReason}
                  onChange={(e) => setActionReason(e.target.value)}
                  placeholder="Explain why this enrollment cannot be approved"
                />
              </label>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => setShowRejectDlg(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary text-xs"
                  disabled={busy || actionReason.trim().length < 3}
                  onClick={() => void runRejectOrInfo("reject")}
                >
                  {busy ? "Saving…" : "Reject enrollment"}
                </button>
              </div>
            </div>
          </Dialog>

          <Dialog
            open={showInfoDlg}
            onClose={() => setShowInfoDlg(false)}
            title="Request additional information"
            description="Move enrollment back to Pending Documents and notify the learner."
          >
            <div className="grid gap-3 text-sm">
              <label className="grid gap-1 text-xs">
                Information required
                <textarea
                  rows={3}
                  value={actionReason}
                  onChange={(e) => setActionReason(e.target.value)}
                  placeholder="Describe the documents or details needed"
                />
              </label>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => setShowInfoDlg(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary text-xs"
                  disabled={busy || actionReason.trim().length < 3}
                  onClick={() => void runRejectOrInfo("request-info")}
                >
                  {busy ? "Sending…" : "Send request"}
                </button>
              </div>
            </div>
          </Dialog>
        </>
      ) : null}
    </div>
  );
}
