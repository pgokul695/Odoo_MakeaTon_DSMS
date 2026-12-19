"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import {
  FormActions,
  FormField,
  FormSection,
  useUnsavedChanges,
} from "../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { LifecycleAuditList, LifecycleDialog } from "../../../../components/ui/LifecycleControls";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";
import {
  INSTRUCTOR_GENDER_OPTIONS,
  INSTRUCTOR_PREFERENCE_OPTIONS,
} from "../../../../lib/preferences";

type LearnerProfile = {
  id: string;
  name: string;
  account_name: string;
  learner_code: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  preferred_contact: string;
  vehicle_interest: string | null;
  learner_licence_status: string;
  driving_licence_status: string;
  pickup_required: boolean;
  pickup_address: string | null;
  gender: string;
  preference_eligible?: boolean;
  preference_review_required?: boolean;
  instructor_preference: string;
  instructor_id: string | null;
  instructor_name: string | null;
  can_edit: boolean;
  can_edit_preference?: boolean;
  can_assign_instructor: boolean;
};

type GuardianRow = {
  id: string;
  parent_id: string;
  parent_name: string;
  relationship_type: string;
  can_view_progress: boolean;
  can_manage_enrollment: boolean;
  can_manage_payments: boolean;
};

type DocRow = {
  id: string;
  category: string;
  original_filename: string;
  review_status: string;
  created: string;
};

export default function LearnerWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [guardians, setGuardians] = useState<GuardianRow[]>([]);
  const [docs, setDocs] = useState<DocRow[]>([]);
  const [lessons, setLessons] = useState<Array<{ id: string; lesson_code: string; activity_type: string; planned_start_at: string; status: string }>>([]);
  const [invoices, setInvoices] = useState<Array<{ id: string; invoice_number: string; total_paise: number; outstanding_paise: number; payment_status: string }>>([]);
  const [instructors, setInstructors] = useState<Array<{ id: string; name: string }>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [genderState, setGenderState] = useState("not_specified");
  const [affectedLessons, setAffectedLessons] = useState<
    Array<{ lesson_id: string; lesson_code: string; planned_start_at: string }>
  >([]);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [lcModal, setLcModal] = useState<{ target: string; isDelete: boolean; title: string } | null>(null);
  const [lcImpact, setLcImpact] = useState<{
    can_delete: boolean;
    blockers: string[];
    upcoming_lessons?: number;
    historical_lessons?: number;
    active_enrollments?: number;
    outstanding_paise?: number;
  } | null>(null);
  const [auditRefresh, setAuditRefresh] = useState(0);

  async function openLifecycleModal(target: string, title: string, isDelete = false) {
    if (!school || !id) return;
    setError("");
    try {
      const imp = await api<typeof lcImpact>(
        `/schools/${school.id}/lifecycle/learners/${id}/impact`,
      );
      setLcImpact(imp);
      setLcModal({ target, isDelete, title });
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useUnsavedChanges(dirty);

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const prof = await api<LearnerProfile>(`/schools/${school.id}/learners/${id}`);
      setProfile(prof);
      setGenderState(prof.gender || "not_specified");
      const [g, d, lsn, inv, inst] = await Promise.all([
        api<GuardianRow[]>(`/schools/${school.id}/learners/${id}/guardians`).catch(() => []),
        api<{ items: DocRow[] }>(`/schools/${school.id}/documents?learner_id=${id}`)
          .then((r) => r.items)
          .catch(() => []),
        api<{ items: typeof lessons }>(`/schools/${school.id}/lessons/paged?learner_id=${id}&page_size=25`)
          .then((r) => r.items)
          .catch(() => []),
        api<{ items: typeof invoices }>(`/schools/${school.id}/invoices/paged?learner_id=${id}&page_size=25`)
          .then((r) => r.items)
          .catch(() => []),
        school.permissions.includes("instructors.read")
          ? api<{ items: Array<{ id: string; name: string }> }>(`/schools/${school.id}/instructors/paged?page_size=50`).then((r) => r.items)
          : Promise.resolve([]),
      ]);
      setGuardians(g);
      setDocs(d);
      setLessons(lsn);
      setInvoices(inv);
      setInstructors(inst);
      setDirty(false);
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
    router.replace(`/learners/${id}?tab=${next}`, { scroll: false });
  }

  async function saveProfile(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setSaving(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    const instId = String(fd.get("instructor_id") || "");
    const pref =
      genderState === "woman"
        ? String(fd.get("instructor_preference") || "no_preference")
        : "no_preference";
    try {
      const payload = profile.can_edit
        ? {
            display_name: String(fd.get("display_name") || "").trim(),
            phone: String(fd.get("phone") || "").trim() || null,
            address: String(fd.get("address") || "").trim() || null,
            preferred_contact: String(fd.get("preferred_contact") || "phone"),
            vehicle_interest: String(fd.get("vehicle_interest") || "") || null,
            pickup_required: fd.get("pickup_required") === "on",
            pickup_address: String(fd.get("pickup_address") || "").trim() || null,
            gender: genderState,
            instructor_preference: pref,
            ...(profile.can_assign_instructor ? { instructor_id: instId || null } : {}),
          }
        : { gender: genderState, instructor_preference: pref };
      const res = await api<{
        ok: boolean;
        affected_future_lessons?: Array<{
          lesson_id: string;
          lesson_code: string;
          planned_start_at: string;
        }>;
      }>(`/schools/${school.id}/learners/${profile.id}`, payload, "PATCH");
      setAffectedLessons(res.affected_future_lessons || []);
      setNotice("Learner profile saved.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const outstandingTotal = invoices.reduce((acc, i) => acc + (i.outstanding_paise || 0), 0);

  return (
    <RecordWorkspace
      backHref="/learners"
      backLabel="All learners"
      breadcrumbs={[
        { label: "Learners", href: "/learners" },
        { label: profile?.name || "Record" },
      ]}
      title={profile?.name || "Learner"}
      identifier={profile?.learner_code}
      subtitle={profile ? `${profile.email || "No email"} · ${profile.phone || "No phone"}` : undefined}
      primaryAction={
        <Link href="/schedule" className="btn-primary text-xs">
          Book lesson
        </Link>
      }
      summary={
        profile
          ? [
              { label: "Instructor", value: profile.instructor_name || "Unassigned" },
              { label: "Scheduled lessons", value: lessons.length },
              {
                label: "Outstanding balance",
                value: new Intl.NumberFormat("en-IN", {
                  style: "currency",
                  currency: "INR",
                  maximumFractionDigits: 0,
                }).format(outstandingTotal / 100),
              },
              {
                label: "Licence status",
                value: `LL: ${profile.learner_licence_status} · DL: ${profile.driving_licence_status}`,
              },
            ]
          : undefined
      }
      tabs={[
        { id: "overview", label: "Overview" },
        { id: "schedule", label: "Schedule", count: lessons.length },
        { id: "payments", label: "Payments", count: invoices.length },
        { id: "documents", label: "Documents", count: docs.length },
        { id: "linked", label: "Linked accounts", count: guardians.length },
        { id: "licence", label: "Licence" },
      ]}
      activeTab={tab}
      onTabChange={switchTab}
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {notice && <div className="panel text-sm border-[var(--primary)]/40">{notice}</div>}
      {affectedLessons.length > 0 && (
        <div role="alert" className="grid gap-1 text-xs">
          <strong>
            {affectedLessons.length} confirmed future lesson(s) do not match your updated
            instructor preference and were not silently modified:
          </strong>
          <div>
            {affectedLessons.map((l) => l.lesson_code).join(", ")}.{" "}
            <Link href="/schedule" className="underline">
              Open Schedule to reschedule
            </Link>
          </div>
        </div>
      )}

      {profile && tab === "overview" && (
        <form onSubmit={saveProfile} onChange={() => setDirty(true)} className="grid gap-4">
          <FormSection title="Learner profile" description="School-scoped contact, pickup, and instructor details.">
            <FormField label="Display name" required>
              <input
                name="display_name"
                required
                defaultValue={profile.name}
                disabled={!profile.can_edit}
              />
            </FormField>
            <FormField label="Phone">
              <input
                name="phone"
                defaultValue={profile.phone || ""}
                disabled={!profile.can_edit}
              />
            </FormField>
            <FormField label="Preferred contact">
              <select
                name="preferred_contact"
                defaultValue={profile.preferred_contact}
                disabled={!profile.can_edit}
              >
                <option value="phone">Phone</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="email">Email</option>
              </select>
            </FormField>
            <FormField label="Vehicle interest">
              <select
                name="vehicle_interest"
                defaultValue={profile.vehicle_interest || ""}
                disabled={!profile.can_edit}
              >
                <option value="">Unspecified</option>
                <option value="car">Car</option>
                <option value="two_wheeler">Two-wheeler</option>
              </select>
            </FormField>
            <FormField label="Gender" hint="Optional self-reported identity.">
              <select
                name="gender"
                value={genderState}
                onChange={(e) => {
                  setGenderState(e.target.value);
                  setDirty(true);
                }}
                disabled={!(profile.can_edit || profile.can_edit_preference)}
              >
                {INSTRUCTOR_GENDER_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </FormField>
            {genderState === "woman" && (
              <FormField
                label="Instructor preference"
                hint="Available for comfort and safety accommodation."
              >
                <select
                  name="instructor_preference"
                  defaultValue={profile.instructor_preference || "no_preference"}
                  disabled={!(profile.can_edit || profile.can_edit_preference)}
                >
                  {INSTRUCTOR_PREFERENCE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </FormField>
            )}
            {profile.can_assign_instructor && (
              <FormField label="Assigned instructor">
                <select name="instructor_id" defaultValue={profile.instructor_id || ""}>
                  <option value="">Unassigned</option>
                  {instructors.map((inst) => (
                    <option key={inst.id} value={inst.id}>
                      {inst.name}
                    </option>
                  ))}
                </select>
              </FormField>
            )}
            <FormField label="Address" spanFull>
              <input
                name="address"
                defaultValue={profile.address || ""}
                disabled={!profile.can_edit}
              />
            </FormField>
            <FormField label="Pickup preference">
              <label className="inline-flex items-center gap-2 text-sm pt-1">
                <input
                  type="checkbox"
                  name="pickup_required"
                  defaultChecked={profile.pickup_required}
                  disabled={!profile.can_edit}
                />
                <span>Home pickup required</span>
              </label>
            </FormField>
            <FormField label="Pickup address">
              <input
                name="pickup_address"
                defaultValue={profile.pickup_address || ""}
                disabled={!profile.can_edit}
              />
            </FormField>
          </FormSection>
          {profile.can_edit && (
            <FormActions submitting={saving} dirty={dirty} submitLabel="Save profile" />
          )}
        </form>
      )}

      {profile && tab === "schedule" && (
        <div className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Lesson schedule</h2>
            <Link href="/schedule" className="btn-secondary text-xs">
              Open scheduler
            </Link>
          </div>
          {lessons.length === 0 ? (
            <p className="text-sm text-muted">No scheduled lessons for this learner.</p>
          ) : (
            lessons.map((l) => (
              <div key={l.id} className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <div>
                  <span className="font-medium">{l.lesson_code}</span> ·{" "}
                  {l.activity_type.replaceAll("_", " ")}
                  <div className="text-xs text-muted">
                    {new Date(l.planned_start_at).toLocaleString()}
                  </div>
                </div>
                <StatusBadge status={l.status} />
              </div>
            ))
          )}
        </div>
      )}

      {profile && tab === "payments" && (
        <div className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Invoices & payments</h2>
            <Link href="/finance" className="btn-secondary text-xs">
              Open finance
            </Link>
          </div>
          {invoices.length === 0 ? (
            <p className="text-sm text-muted">No invoices for this learner.</p>
          ) : (
            invoices.map((inv) => (
              <Link
                key={inv.id}
                href={`/finance/invoices/${inv.id}`}
                className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm hover:bg-[var(--surface-hover)] px-2 rounded"
              >
                <div>
                  <span className="font-medium">{inv.invoice_number}</span>
                  <div className="text-xs text-muted">
                    Total ₹{(inv.total_paise / 100).toLocaleString("en-IN")} · Outstanding ₹
                    {(inv.outstanding_paise / 100).toLocaleString("en-IN")}
                  </div>
                </div>
                <StatusBadge status={inv.payment_status} />
              </Link>
            ))
          )}
        </div>
      )}

      {profile && tab === "documents" && (
        <div className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Uploaded documents</h2>
            <Link href="/documents" className="btn-secondary text-xs">
              Document queue
            </Link>
          </div>
          {docs.length === 0 ? (
            <p className="text-sm text-muted">No documents uploaded yet.</p>
          ) : (
            docs.map((d) => (
              <div key={d.id} className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <div>
                  <span className="font-medium">{d.original_filename}</span>
                  <div className="text-xs text-muted">{d.category.replaceAll("_", " ")}</div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={d.review_status} />
                  <Link href={`/documents/${d.id}`} className="btn-secondary text-xs">
                    Review
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {profile && tab === "linked" && (
        <div className="panel grid gap-3">
          <h2 className="text-base font-semibold">Linked parents & guardians</h2>
          {guardians.length === 0 ? (
            <p className="text-sm text-muted">No linked parent/guardian accounts.</p>
          ) : (
            guardians.map((g) => (
              <div key={g.id} className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <div>
                  <span className="font-medium">{g.parent_name}</span>
                  <div className="text-xs text-muted">{g.relationship_type}</div>
                </div>
                <span className="badge">
                  {[
                    g.can_view_progress && "Progress",
                    g.can_manage_enrollment && "Enrollment",
                    g.can_manage_payments && "Payments",
                  ]
                    .filter(Boolean)
                    .join(" · ") || "Linked"}
                </span>
              </div>
            ))
          )}
        </div>
      )}

      {profile && tab === "licence" && (
        <div className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Licence progress</h2>
            <Link href="/licences" className="btn-secondary text-xs">
              Open licence tracker
            </Link>
          </div>
          <p className="text-sm">
            Learner Licence: <strong>{profile.learner_licence_status}</strong> · Driving Licence:{" "}
            <strong>{profile.driving_licence_status}</strong>
          </p>
        </div>
      )}

      {profile && school && (
        <div className="panel grid gap-3 mt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Learner lifecycle management</h2>
              <p className="text-xs text-muted">
                Suspend, withdraw, archive, reactivate, or permanently delete unused learner profiles while preserving financial and training history.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("suspended", "Suspend learner")}
              >
                Suspend
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("withdrawn", "Withdraw learner")}
              >
                Withdraw
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("archived", "Archive learner")}
              >
                Archive
              </button>
              <button
                type="button"
                className="btn-primary text-xs"
                onClick={() => void openLifecycleModal("active", "Reactivate learner")}
              >
                Reactivate
              </button>
              <button
                type="button"
                className="btn-secondary text-xs text-rose-400"
                onClick={() => void openLifecycleModal("delete", "Delete learner permanently", true)}
              >
                Delete permanently
              </button>
            </div>
          </div>
          <LifecycleAuditList schoolId={school.id} entityId={id} refreshKey={auditRefresh} />
        </div>
      )}

      {lcModal && school ? (
        <LifecycleDialog
          open={Boolean(lcModal)}
          onClose={() => setLcModal(null)}
          title={lcModal.title}
          targetStatus={lcModal.target}
          isDelete={lcModal.isDelete}
          impact={lcImpact}
          showRevokeMembership={!lcModal.isDelete && lcModal.target !== "active"}
          onSubmit={async (payload) => {
            if (lcModal.isDelete) {
              await api(`/schools/${school.id}/lifecycle/learners/${id}`, {}, "DELETE");
              router.push("/learners");
              return;
            }
            await api(`/schools/${school.id}/lifecycle/learners/${id}/transition`, {
              target_status: lcModal.target,
              reason: payload.reason,
              notes: payload.notes || null,
              cancel_upcoming_lessons: true,
              revoke_membership: payload.revoke_membership,
            });
            setAuditRefresh((x) => x + 1);
            await load();
          }}
        />
      ) : null}
    </RecordWorkspace>
  );
}
