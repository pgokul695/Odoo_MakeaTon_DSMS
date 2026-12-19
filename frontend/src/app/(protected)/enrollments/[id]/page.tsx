"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { Dialog } from "../../../../components/ui/Dialog";
import { FormField } from "../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type EnrollmentDetail = {
  id: string;
  enrollment_code: string;
  learner_id: string;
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
  agreement: {
    id: string;
    agreement_version: string;
    signature_name: string;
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

  async function submitAgreement(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/enrollments/${detail.id}/agreement`, {
        signature_name: String(fd.get("signature_name") || "").trim(),
        agreement_version: "v1",
      });
      setShowAgreeDlg(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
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
                <p className="text-sm">
                  Signed by <strong>{detail.agreement.signature_name}</strong> on{" "}
                  {new Date(detail.agreement.accepted_at).toLocaleString()}.
                </p>
              ) : (
                <p className="text-sm text-muted">
                  Agreement acknowledgement has not been recorded yet.
                </p>
              )}
              <div className="flex flex-wrap gap-2 mt-2">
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

      <Dialog
        open={showAgreeDlg}
        title="Acknowledge enrollment agreement"
        onClose={() => setShowAgreeDlg(false)}
      >
        <form onSubmit={submitAgreement} className="grid gap-3">
          <FormField label="Signer full name" required>
            <input name="signature_name" required placeholder="Full name" />
          </FormField>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary text-sm"
              onClick={() => setShowAgreeDlg(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Save acknowledgement
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
