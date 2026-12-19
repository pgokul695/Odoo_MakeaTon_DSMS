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
          detail && canApprove && detail.status === "PENDING_REVIEW" ? (
            <button
              type="button"
              className="btn-primary text-xs inline-flex items-center gap-1"
              disabled={busy}
              onClick={() => void updateStatus("ACTIVE")}
            >
              <CheckCircle2 size={14} /> Activate enrollment
            </button>
          ) : detail ? (
            <Link href={`/learners/${detail.learner_id}`} className="btn-secondary text-xs">
              Open learner workspace
            </Link>
          ) : undefined
        }
        secondaryActions={
          detail && !detail.agreement ? (
            <button
              type="button"
              className="btn-secondary text-xs"
              onClick={() => setShowAgreeDlg(true)}
            >
              Acknowledge agreement
            </button>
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
          onSuccess={load}
        />
      ) : null}
    </div>
  );
}
