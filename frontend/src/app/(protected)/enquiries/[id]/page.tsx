"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { CalendarPlus, Check, GraduationCap, MessageSquarePlus } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { Dialog } from "../../../../components/ui/Dialog";
import {
  FormActions,
  FormField,
  FormSection,
  useUnsavedChanges,
} from "../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type EnquiryDetail = {
  id: string;
  enquiry_code: string;
  name: string;
  phone: string | null;
  email: string | null;
  preferred_contact: string;
  source: string;
  vehicle_interest: string | null;
  course_id: string | null;
  preferred_timings: string | null;
  pickup_required: boolean;
  pickup_address: string | null;
  assigned_member_id: string | null;
  referral_code_id: string | null;
  interest_form_id?: string | null;
  campaign_name?: string | null;
  status: string;
  next_followup_at: string | null;
  notes: string | null;
  updated: string;
  status_history: Array<{
    id: string;
    from_status: string | null;
    to_status: string;
    note: string | null;
    created: string;
  }>;
  follow_ups: Array<{
    id: string;
    due_at: string;
    contact_method: string;
    outcome: string | null;
    notes: string | null;
    completed: boolean;
  }>;
  trial_requests: Array<{
    id: string;
    lesson_type: string;
    preferred_date: string | null;
    preferred_time_range: string | null;
    status: string;
    outcome: string | null;
  }>;
  potential_duplicates: {
    enquiries: Array<{ id: string; enquiry_code: string; name: string; status: string }>;
    learners: Array<{ id: string; name: string; phone: string | null }>;
  };
};

type CourseOpt = { id: string; name: string; base_price_paise: number };

const STATUSES = [
  "NEW",
  "CONTACTED",
  "INTERESTED",
  "TRIAL_REQUESTED",
  "TRIAL_COMPLETED",
  "ENROLLMENT_IN_PROGRESS",
  "CONVERTED",
  "NOT_INTERESTED",
  "CLOSED",
];

export default function EnquiryWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [detail, setDetail] = useState<EnquiryDetail | null>(null);
  const [courses, setCourses] = useState<CourseOpt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);

  const [showStatusDlg, setShowStatusDlg] = useState(false);
  const [showFollowupDlg, setShowFollowupDlg] = useState(false);
  const [showTrialDlg, setShowTrialDlg] = useState(false);

  useUnsavedChanges(dirty);

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const [enq, crs] = await Promise.all([
        api<EnquiryDetail>(`/schools/${school.id}/enquiries/${id}`),
        api<{ items: CourseOpt[] }>(`/schools/${school.id}/courses/paged?page_size=100`).then(
          (r) => r.items,
        ),
      ]);
      setDetail(enq);
      setCourses(crs);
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
    router.replace(`/enquiries/${id}?tab=${next}`, { scroll: false });
  }

  async function saveOverview(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(
        `/schools/${school.id}/enquiries/${detail.id}`,
        {
          name: String(fd.get("name") || "").trim(),
          phone: String(fd.get("phone") || "").trim() || null,
          email: String(fd.get("email") || "").trim() || null,
          preferred_contact: String(fd.get("preferred_contact") || "phone"),
          vehicle_interest: String(fd.get("vehicle_interest") || "") || null,
          course_id: String(fd.get("course_id") || "") || null,
          preferred_timings: String(fd.get("preferred_timings") || "").trim() || null,
          notes: String(fd.get("notes") || "").trim() || null,
        },
        "PATCH",
      );
      setNotice("Prospect details updated.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitStatus(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(
        `/schools/${school.id}/enquiries/${detail.id}`,
        {
          status: String(fd.get("status")),
          status_note: String(fd.get("note") || "").trim() || null,
        },
        "PATCH",
      );
      setShowStatusDlg(false);
      setNotice("Enquiry status updated.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitFollowup(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/enquiries/${detail.id}/follow-ups`, {
        due_at: new Date(String(fd.get("due_at"))).toISOString(),
        contact_method: String(fd.get("contact_method") || "phone"),
        notes: String(fd.get("notes") || "").trim() || null,
      });
      setShowFollowupDlg(false);
      setNotice("Follow-up scheduled.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function completeFollowup(fid: string) {
    if (!school) return;
    setBusy(true);
    try {
      await api(
        `/schools/${school.id}/follow-ups/${fid}`,
        { completed: true, outcome: "Contacted prospect" },
        "PATCH",
      );
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitTrial(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/enquiries/${detail.id}/trial-requests`, {
        lesson_type: String(fd.get("lesson_type") || "car"),
        preferred_date: String(fd.get("preferred_date") || "") || null,
        preferred_time_range: String(fd.get("preferred_time_range") || "").trim() || null,
      });
      setShowTrialDlg(false);
      setNotice("Trial lesson request recorded.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const canConvert =
    detail && !["CONVERTED", "CLOSED", "NOT_INTERESTED"].includes(detail.status);

  return (
    <div className="grid gap-4">
      <RecordWorkspace
        backHref="/enquiries"
        backLabel="All enquiries"
        breadcrumbs={[
          { label: "Enquiries", href: "/enquiries" },
          { label: detail?.enquiry_code || "Record" },
        ]}
        title={detail?.name || "Enquiry"}
        identifier={detail?.enquiry_code}
        status={detail?.status}
        subtitle={
          detail
            ? `Source: ${detail.source.replaceAll("_", " ")}${detail.campaign_name ? ` · Campaign: ${detail.campaign_name}` : ""}`
            : undefined
        }
        primaryAction={
          canConvert ? (
            <Link
              href={`/enrollments/new?enquiry_id=${detail.id}`}
              className="btn-primary text-xs inline-flex items-center gap-1.5"
            >
              <GraduationCap size={14} /> Convert to enrollment
            </Link>
          ) : undefined
        }
        secondaryActions={
          detail ? (
            <>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => setShowStatusDlg(true)}
              >
                Update status
              </button>
              <button
                type="button"
                className="btn-secondary text-xs inline-flex items-center gap-1"
                onClick={() => setShowFollowupDlg(true)}
              >
                <MessageSquarePlus size={13} /> Schedule follow-up
              </button>
              <button
                type="button"
                className="btn-secondary text-xs inline-flex items-center gap-1"
                onClick={() => setShowTrialDlg(true)}
              >
                <CalendarPlus size={13} /> Trial request
              </button>
            </>
          ) : undefined
        }
        summary={
          detail
            ? [
                { label: "Phone", value: detail.phone || "—" },
                { label: "Email", value: detail.email || "—" },
                {
                  label: "Next follow-up",
                  value: detail.next_followup_at
                    ? new Date(detail.next_followup_at).toLocaleString()
                    : "None scheduled",
                },
                {
                  label: "Interested category",
                  value: detail.vehicle_interest
                    ? detail.vehicle_interest.replaceAll("_", " ")
                    : "Any",
                },
              ]
            : undefined
        }
        tabs={[
          { id: "overview", label: "Overview" },
          { id: "followups", label: "Follow-ups", count: detail?.follow_ups.length },
          { id: "trials", label: "Trial lessons", count: detail?.trial_requests.length },
          { id: "activity", label: "Activity", count: detail?.status_history.length },
        ]}
        activeTab={tab}
        onTabChange={switchTab}
        loading={loading}
        error={error}
        onRetry={() => void load()}
      >
        {notice && (
          <div className="panel text-sm border-[var(--primary)]/40">{notice}</div>
        )}

        {detail &&
          (detail.potential_duplicates.enquiries.length > 0 ||
            detail.potential_duplicates.learners.length > 0) && (
            <div className="panel border-warning/40 text-sm grid gap-1">
              <strong className="text-xs uppercase text-muted">
                Potential matching records in school
              </strong>
              <div className="flex flex-wrap gap-2">
                {detail.potential_duplicates.enquiries.map((e) => (
                  <Link
                    key={e.id}
                    href={`/enquiries/${e.id}`}
                    className="badge hover:underline"
                  >
                    {e.enquiry_code} · {e.name} ({e.status})
                  </Link>
                ))}
                {detail.potential_duplicates.learners.map((l) => (
                  <Link
                    key={l.id}
                    href={`/learners/${l.id}`}
                    className="badge hover:underline"
                  >
                    Learner: {l.name}
                  </Link>
                ))}
              </div>
            </div>
          )}

        {detail && tab === "overview" && (
          <form onSubmit={saveOverview} onChange={() => setDirty(true)} className="grid gap-4">
            <FormSection title="Prospect details" description="Contact information and course preference.">
              <FormField label="Prospect name" required>
                <input name="name" required defaultValue={detail.name} />
              </FormField>
              <FormField label="Phone">
                <input name="phone" defaultValue={detail.phone || ""} />
              </FormField>
              <FormField label="Email">
                <input name="email" type="email" defaultValue={detail.email || ""} />
              </FormField>
              <FormField label="Preferred contact">
                <select name="preferred_contact" defaultValue={detail.preferred_contact}>
                  <option value="phone">Phone</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="email">Email</option>
                </select>
              </FormField>
              <FormField label="Course interest">
                <select name="course_id" defaultValue={detail.course_id || ""}>
                  <option value="">Undecided</option>
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </FormField>
              <FormField label="Vehicle category">
                <select name="vehicle_interest" defaultValue={detail.vehicle_interest || ""}>
                  <option value="">Any</option>
                  <option value="car">Car</option>
                  <option value="two_wheeler">Two-wheeler</option>
                </select>
              </FormField>
              <FormField label="Preferred timings">
                <input
                  name="preferred_timings"
                  defaultValue={detail.preferred_timings || ""}
                  placeholder="Morning 7–9 AM"
                />
              </FormField>
              <FormField label="Notes" spanFull>
                <textarea name="notes" rows={3} defaultValue={detail.notes || ""} />
              </FormField>
            </FormSection>
            <FormActions submitting={busy} dirty={dirty} submitLabel="Save prospect details" />
          </form>
        )}

        {detail && tab === "followups" && (
          <div className="panel grid gap-3">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Follow-up schedule</h2>
              <button
                type="button"
                className="btn-primary text-xs"
                onClick={() => setShowFollowupDlg(true)}
              >
                Schedule follow-up
              </button>
            </div>
            {detail.follow_ups.length === 0 ? (
              <p className="text-sm text-muted">No follow-ups recorded yet.</p>
            ) : (
              detail.follow_ups.map((f) => (
                <div
                  key={f.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-2.5 border-b border-[var(--border)] last:border-0"
                >
                  <div>
                    <div className="text-sm font-medium">
                      {new Date(f.due_at).toLocaleString()} · {f.contact_method}
                    </div>
                    {f.notes && <div className="text-xs text-muted">{f.notes}</div>}
                    {f.outcome && <div className="text-xs text-success">{f.outcome}</div>}
                  </div>
                  {f.completed ? (
                    <StatusBadge status="completed" />
                  ) : (
                    <button
                      type="button"
                      className="btn-secondary text-xs inline-flex items-center gap-1"
                      disabled={busy}
                      onClick={() => void completeFollowup(f.id)}
                    >
                      <Check size={13} /> Mark done
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {detail && tab === "trials" && (
          <div className="panel grid gap-3">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Trial lesson requests</h2>
              <button
                type="button"
                className="btn-primary text-xs"
                onClick={() => setShowTrialDlg(true)}
              >
                Request trial lesson
              </button>
            </div>
            {detail.trial_requests.length === 0 ? (
              <p className="text-sm text-muted">No trial lesson requests yet.</p>
            ) : (
              detail.trial_requests.map((t) => (
                <div
                  key={t.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-2.5 border-b border-[var(--border)] last:border-0"
                >
                  <div>
                    <div className="text-sm font-medium">
                      {t.lesson_type.replaceAll("_", " ")} ·{" "}
                      {t.preferred_date || "Flexible date"} {t.preferred_time_range || ""}
                    </div>
                    {t.outcome && <div className="text-xs text-muted">{t.outcome}</div>}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={t.status} />
                    <Link href="/schedule" className="btn-secondary text-xs">
                      Open scheduler
                    </Link>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {detail && tab === "activity" && (
          <div className="panel grid gap-3">
            <h2 className="text-base font-semibold">Activity history</h2>
            {detail.status_history.length === 0 ? (
              <p className="text-sm text-muted">No status activity recorded yet.</p>
            ) : (
              detail.status_history.map((h) => (
                <div
                  key={h.id}
                  className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-[var(--border)] last:border-0 text-sm"
                >
                  <div>
                    <span>
                      {h.from_status
                        ? `Changed from ${h.from_status.replaceAll("_", " ")} to ${h.to_status.replaceAll("_", " ")}`
                        : `Enquiry created (${h.to_status.replaceAll("_", " ")})`}
                    </span>
                    {h.note && <div className="text-xs text-muted mt-0.5">{h.note}</div>}
                  </div>
                  <span className="text-xs text-muted">
                    {new Date(h.created).toLocaleString()}
                  </span>
                </div>
              ))
            )}
          </div>
        )}
      </RecordWorkspace>

      <Dialog
        open={showStatusDlg}
        title="Update enquiry status"
        onClose={() => setShowStatusDlg(false)}
      >
        {detail && (
          <form onSubmit={submitStatus} className="grid gap-3">
            <FormField label="New status" required>
              <select name="status" defaultValue={detail.status}>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s.replaceAll("_", " ")}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField label="Note">
              <textarea name="note" rows={2} placeholder="Reason or summary..." />
            </FormField>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-secondary text-sm"
                onClick={() => setShowStatusDlg(false)}
              >
                Cancel
              </button>
              <button type="submit" className="btn-primary text-sm" disabled={busy}>
                Save status
              </button>
            </div>
          </form>
        )}
      </Dialog>

      <Dialog
        open={showFollowupDlg}
        title="Schedule follow-up"
        onClose={() => setShowFollowupDlg(false)}
      >
        <form onSubmit={submitFollowup} className="grid gap-3">
          <FormField label="Due date & time" required>
            <input name="due_at" type="datetime-local" required />
          </FormField>
          <FormField label="Contact method">
            <select name="contact_method" defaultValue="phone">
              <option value="phone">Phone call</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="email">Email</option>
            </select>
          </FormField>
          <FormField label="Notes">
            <textarea name="notes" rows={2} placeholder="Follow-up topic..." />
          </FormField>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary text-sm"
              onClick={() => setShowFollowupDlg(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Schedule
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={showTrialDlg}
        title="Request trial lesson"
        onClose={() => setShowTrialDlg(false)}
      >
        <form onSubmit={submitTrial} className="grid gap-3">
          <FormField label="Vehicle / lesson type" required>
            <select name="lesson_type" defaultValue={detail?.vehicle_interest || "car"}>
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
            </select>
          </FormField>
          <FormField label="Preferred date">
            <input name="preferred_date" type="date" />
          </FormField>
          <FormField label="Preferred time window">
            <input name="preferred_time_range" placeholder="8:00 AM - 10:00 AM" />
          </FormField>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary text-sm"
              onClick={() => setShowTrialDlg(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Record trial request
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
