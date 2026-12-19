"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, Check, Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { InterestFormsManager } from "../../../components/crm/InterestFormsManager";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { PhoneInput } from "../../../components/ui/PhoneInput";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { LearnerSummary, api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type EnquiryRow = {
  id: string;
  enquiry_code: string;
  name: string;
  phone: string | null;
  email: string | null;
  source: string;
  vehicle_interest: string | null;
  status: string;
  next_followup_at: string | null;
  updated: string;
};

type DuplicateHint = {
  enquiries: Array<{ id: string; enquiry_code: string; name: string; status: string }>;
  learners: Array<{ id: string; name: string; phone: string | null }>;
};

type EnquiryDetail = EnquiryRow & {
  preferred_contact: string;
  course_id: string | null;
  notes: string | null;
  status_history: Array<{ id: string; from_status: string | null; to_status: string; note: string | null; created: string }>;
  follow_ups: Array<{ id: string; due_at: string; contact_method: string; outcome: string | null; notes: string | null; completed: boolean }>;
  trial_requests: Array<{ id: string; lesson_type: string; preferred_date: string | null; preferred_time_range: string | null; status: string; outcome: string | null }>;
  potential_duplicates: DuplicateHint;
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

export default function EnquiriesPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [tab, setTab] = useState<"enquiries" | "forms">(
    searchParams.get("tab") === "forms" ? "forms" : "enquiries",
  );
  const table = useServerTable<EnquiryRow>({
    endpoint: school ? `/schools/${school.id}/enquiries` : null,
    schoolId: school?.id,
    defaultSortBy: "updated",
    defaultSortDir: "desc",
    initialFilters: {
      status: "all",
      source: "all",
      campaign_name: "",
      overdue_only: searchParams.get("overdue") === "1" ? "true" : "all",
    },
  });
  const [creating, setCreating] = useState(false);
  const [newEnqPhone, setNewEnqPhone] = useState("");
  const [newEnqGender, setNewEnqGender] = useState("not_specified");
  const [dupes, setDupes] = useState<DuplicateHint | null>(null);
  const [detail, setDetail] = useState<EnquiryDetail | null>(null);
  const [courses, setCourses] = useState<CourseOpt[]>([]);
  const [learners, setLearners] = useState<LearnerSummary[]>([]);
  const [convertLearnerId, setConvertLearnerId] = useState("");
  const [convertCourseId, setConvertCourseId] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const selectedParam = searchParams.get("selected");

  const loadList = useCallback(async () => {
    table.refresh();
  }, [table]);

  const openDetail = useCallback(
    async (id: string) => {
      if (!school) return;
      try {
        const res = await api<EnquiryDetail>(
          `/schools/${school.id}/enquiries/${id}`,
        );
        setDetail(res);
        setConvertCourseId(res.course_id || courses[0]?.id || "");
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [school, courses],
  );

  useEffect(() => {
    if (!school) return;
    let alive = true;
    Promise.all([
      api<{ items: CourseOpt[] }>(`/schools/${school.id}/courses/paged?page=1&page_size=50`),
      api<{ items: LearnerSummary[] }>(`/schools/${school.id}/learners/paged?page=1&page_size=50`),
    ])
      .then(([cRes, lRes]) => {
        if (!alive) return;
        setCourses(cRes.items);
        setLearners(lRes.items);
        if (lRes.items[0]) setConvertLearnerId(lRes.items[0].id);
        if (cRes.items[0]) setConvertCourseId(cRes.items[0].id);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [school]);

  useEffect(() => {
    if (selectedParam && school) {
      api<EnquiryDetail>(`/schools/${school.id}/enquiries/${selectedParam}`)
        .then((res) => setDetail(res))
        .catch(() => {});
    }
  }, [selectedParam, school]);

  if (!school) return null;

  async function checkDuplicatePreview(phone: string, email: string, name: string) {
    if (!school || (!phone && !email && name.length < 3)) {
      setDupes(null);
      return;
    }
    const p = new URLSearchParams();
    if (phone) p.set("phone", phone);
    if (email) p.set("email", email);
    if (name) p.set("name", name);
    try {
      const res = await api<DuplicateHint>(
        `/schools/${school.id}/enquiries/duplicates?${p.toString()}`,
      );
      setDupes(res);
    } catch {
      setDupes(null);
    }
  }

  async function submitCreate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const refCode = String(fd.get("referral_code") || "").trim();
    const courseId = String(fd.get("course_id") || "").trim();
    try {
      await api(`/schools/${school.id}/enquiries`, {
        name: String(fd.get("name") || ""),
        phone: newEnqPhone.trim() || null,
        email: String(fd.get("email") || "") || null,
        source: String(fd.get("source") || "office"),
        preferred_contact: String(fd.get("preferred_contact") || "phone"),
        course_id: courseId || null,
        gender: newEnqGender,
        instructor_preference:
          newEnqGender === "woman"
            ? String(fd.get("instructor_preference") || "no_preference")
            : "no_preference",
        referral_code: refCode || null,
        notes: String(fd.get("notes") || "") || null,
      });
      setCreating(false);
      setNewEnqPhone("");
      setNewEnqGender("not_specified");
      setDupes(null);
      await loadList();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function changeStatus(nextStatus: string) {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/enquiries/${detail.id}`,
        { status: nextStatus },
        "PATCH",
      );
      await openDetail(detail.id);
      await loadList();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function addFollowUp(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/enquiries/${detail.id}/follow-ups`, {
        due_at: new Date(String(fd.get("due_at"))).toISOString(),
        contact_method: String(fd.get("contact_method") || "phone"),
        notes: String(fd.get("notes") || "") || null,
      });
      e.currentTarget.reset();
      await openDetail(detail.id);
      await loadList();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function completeFollowUp(fid: string) {
    if (!school || !detail) return;
    setBusy(true);
    try {
      await api(
        `/schools/${school.id}/follow-ups/${fid}`,
        { completed: true, outcome: "Contacted" },
        "PATCH",
      );
      await openDetail(detail.id);
      await loadList();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function requestTrial(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/enquiries/${detail.id}/trial-requests`, {
        lesson_type: String(fd.get("lesson_type") || "Car trial"),
        preferred_date: String(fd.get("preferred_date") || "") || null,
        preferred_time_range:
          String(fd.get("preferred_time_range") || "") || null,
      });
      e.currentTarget.reset();
      await openDetail(detail.id);
      await loadList();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function convertEnquiry() {
    if (!school || !detail || !convertLearnerId || !convertCourseId) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ id: string }>(`/schools/${school.id}/enrollments`, {
        learner_id: convertLearnerId,
        course_id: convertCourseId,
        enquiry_id: detail.id,
      });
      setDetail(null);
      router.push(`/enrollments?selected=${res.id}`);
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
          <h1>Enquiries ({table.total})</h1>
          <p className="text-sm text-muted mt-1">
            Leads, public interest forms, follow-ups, trial requests, and conversions.
          </p>
        </div>
        {tab === "enquiries" && (
          <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
            <Plus size={17} aria-hidden />
            New enquiry
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-2 border-b border-[var(--border)] pb-2">
        <button
          type="button"
          className={tab === "enquiries" ? "btn-primary text-xs" : "btn-secondary text-xs"}
          onClick={() => setTab("enquiries")}
        >
          Enquiries ({table.total})
        </button>
        <button
          type="button"
          className={tab === "forms" ? "btn-primary text-xs" : "btn-secondary text-xs"}
          onClick={() => setTab("forms")}
        >
          Interest forms
        </button>
      </div>

      {error && <p role="alert">{error}</p>}

      {tab === "forms" ? (
        <InterestFormsManager />
      ) : (
        <DataTable
          rows={table.rows}
          rowKey={(r) => r.id}
          total={table.total}
          page={table.page}
          pageSize={table.pageSize}
          onPageChange={table.setPage}
          onPageSizeChange={table.setPageSize}
          search={table.searchInput}
          onSearchChange={table.setSearchInput}
          searchPlaceholder="Search name, phone, email, or code…"
          loading={table.loading}
          error={table.error}
          onRetry={table.refresh}
          onRefresh={table.refresh}
          onRowClick={(r) => router.push(`/enquiries/${r.id}`)}
          filters={
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Filter by status"
                value={table.filters.status ?? "all"}
                onChange={(e) => table.setFilter("status", e.target.value)}
                className="w-auto min-h-10 text-sm"
              >
                <option value="all">All statuses</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s.replaceAll("_", " ")}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by source"
                value={table.filters.source ?? "all"}
                onChange={(e) => table.setFilter("source", e.target.value)}
                className="w-auto min-h-10 text-sm"
              >
                <option value="all">All sources</option>
                <option value="public_interest_form">Public interest form</option>
                <option value="walk_in">Walk-in</option>
                <option value="phone">Phone</option>
                <option value="referral">Referral</option>
                <option value="office">Office</option>
              </select>
              <input
                aria-label="Filter by campaign"
                value={table.filters.campaign_name ?? ""}
                onChange={(e) => table.setFilter("campaign_name", e.target.value)}
                placeholder="Campaign…"
                className="w-36 min-h-10 text-sm"
              />
              <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
                <input
                  type="checkbox"
                  checked={table.filters.overdue_only === "true"}
                  onChange={(e) =>
                    table.setFilter("overdue_only", e.target.checked ? "true" : "all")
                  }
                />
                Overdue follow-ups
              </label>
            </div>
          }
          columns={[
            {
              key: "name",
              header: "Prospect",
              hideable: false,
              cell: (r) => (
                <div>
                  <div className="font-medium">{r.name}</div>
                  <div className="text-xs text-muted">{r.enquiry_code}</div>
                </div>
              ),
            },
            {
              key: "contact",
              header: "Contact",
              cell: (r) => r.phone || r.email || <span className="text-muted">None</span>,
            },
            {
              key: "source",
              header: "Source",
              cell: (r) => r.source.replaceAll("_", " "),
            },
            {
              key: "followup",
              header: "Next follow-up",
              cell: (r) =>
                r.next_followup_at ? (
                  <span className="text-xs">
                    {new Date(r.next_followup_at).toLocaleDateString()}
                  </span>
                ) : (
                  <span className="text-muted">—</span>
                ),
            },
            {
              key: "status",
              header: "Status",
              cell: (r) => <StatusBadge status={r.status} />,
            },
          ]}
        />
      )}

      <Drawer
        open={creating}
        title="New enquiry"
        description="Only name is required initially. Duplicate matches are checked automatically."
        onClose={() => {
          setCreating(false);
          setDupes(null);
        }}
      >
        <form
          onSubmit={submitCreate}
          onChange={(e) => {
            const fd = new FormData(e.currentTarget);
            checkDuplicatePreview(
              String(fd.get("phone") || ""),
              String(fd.get("email") || ""),
              String(fd.get("name") || ""),
            );
          }}
          className="grid gap-4"
        >
          {dupes &&
            (dupes.enquiries.length > 0 || dupes.learners.length > 0) && (
              <div className="rounded-xl border border-[var(--warning)]/40 bg-[var(--card-elevated)] p-3 text-xs grid gap-1">
                <strong className="flex items-center gap-1.5 text-[var(--warning)]">
                  <AlertTriangle size={14} /> Potential duplicate records found
                </strong>
                {dupes.enquiries.map((d) => (
                  <div key={d.id}>
                    Enquiry: {d.name} ({d.enquiry_code}, {d.status})
                  </div>
                ))}
                {dupes.learners.map((l) => (
                  <div key={l.id}>Learner: {l.name}</div>
                ))}
              </div>
            )}
          <label>
            Full name
            <input required name="name" />
          </label>
          <div className="grid gap-1">
            <span className="text-sm font-semibold">Phone</span>
            <PhoneInput value={newEnqPhone} onChange={setNewEnqPhone} />
          </div>
          <label>
            Email
            <input type="email" name="email" />
          </label>
          <label>
            Source
            <select name="source" defaultValue="phone">
              <option value="phone">Phone call</option>
              <option value="walk_in">Walk-in</option>
              <option value="whatsapp">WhatsApp (manual)</option>
              <option value="website">Website</option>
              <option value="instructor_referral">Instructor referral</option>
              <option value="student_referral">Student referral</option>
              <option value="parent_referral">Parent referral</option>
              <option value="office">Office staff</option>
              <option value="campaign">Campaign</option>
            </select>
          </label>
          <label>
            Interested course
            <select name="course_id" defaultValue="">
              <option value="">Undecided</option>
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Referral code (optional)
            <input name="referral_code" placeholder="FIRSTGEAR-ISHA" />
          </label>
          <label>
            Learner gender (optional)
            <select
              name="gender"
              value={newEnqGender}
              onChange={(e) => setNewEnqGender(e.target.value)}
            >
              <option value="not_specified">Not specified</option>
              <option value="woman">Woman</option>
              <option value="man">Man</option>
              <option value="non_binary">Non-binary</option>
              <option value="another_identity">Another identity</option>
              <option value="prefer_not_to_disclose">Prefer not to disclose</option>
            </select>
          </label>
          {newEnqGender === "woman" && (
            <label>
              Instructor preference
              <select name="instructor_preference" defaultValue="no_preference">
                <option value="no_preference">No preference</option>
                <option value="prefer_woman">Prefer a woman instructor</option>
                <option value="woman_only">Woman instructor only</option>
              </select>
            </label>
          )}
          <label>
            Notes
            <input name="notes" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Save enquiry
          </button>
        </form>
      </Drawer>

      <Drawer
        open={Boolean(detail)}
        title={detail ? `${detail.name} (${detail.enquiry_code})` : "Enquiry"}
        description={
          detail ? `Current status: ${detail.status.replaceAll("_", " ")}` : ""
        }
        onClose={() => setDetail(null)}
      >
        {detail && (
          <div className="grid gap-6">
            <div className="grid gap-2">
              <label className="text-xs font-semibold text-muted">
                Update status
              </label>
              <div className="flex flex-wrap gap-2">
                {["CONTACTED", "INTERESTED", "ENROLLMENT_IN_PROGRESS", "CLOSED"]
                  .filter((s) => s !== detail.status)
                  .map((s) => (
                    <button
                      key={s}
                      type="button"
                      disabled={busy || detail.status === "CONVERTED"}
                      className="action text-xs px-2.5 py-1.5 rounded-full border border-border"
                      onClick={() => changeStatus(s)}
                    >
                      Mark {s.replaceAll("_", " ").toLowerCase()}
                    </button>
                  ))}
              </div>
            </div>

            {detail.status !== "CONVERTED" && learners.length > 0 && (
              <div className="grid gap-3 border-t border-border pt-4">
                <h3 className="text-sm font-semibold">Convert to enrollment</h3>
                <select
                  aria-label="Select learner"
                  value={convertLearnerId}
                  onChange={(e) => setConvertLearnerId(e.target.value)}
                >
                  {learners.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Select course"
                  value={convertCourseId}
                  onChange={(e) => setConvertCourseId(e.target.value)}
                >
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={busy}
                  className="btn"
                  onClick={convertEnquiry}
                >
                  Convert & create enrollment
                </button>
              </div>
            )}

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-sm font-semibold">Follow-ups</h3>
              {detail.follow_ups.map((f) => (
                <div
                  key={f.id}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-border bg-[var(--card-elevated)] text-xs"
                >
                  <div>
                    <div className="font-semibold">
                      {new Date(f.due_at).toLocaleString("en-IN", {
                        timeZone: school.timezone,
                      })}
                    </div>
                    <div className="text-muted">
                      {f.contact_method} {f.notes ? `· ${f.notes}` : ""}
                    </div>
                  </div>
                  {f.completed ? (
                    <span className="badge">Done</span>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      className="action flex items-center gap-1"
                      onClick={() => completeFollowUp(f.id)}
                    >
                      <Check size={14} /> Complete
                    </button>
                  )}
                </div>
              ))}
              <form onSubmit={addFollowUp} className="grid gap-2">
                <input
                  required
                  type="datetime-local"
                  name="due_at"
                  aria-label="Follow-up due date"
                />
                <select name="contact_method" defaultValue="phone">
                  <option value="phone">Phone</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="email">Email</option>
                  <option value="in_person">In person</option>
                </select>
                <input name="notes" placeholder="Follow-up note" />
                <button type="submit" disabled={busy} className="action text-left">
                  + Schedule follow-up
                </button>
              </form>
            </div>

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-sm font-semibold">Trial lesson requests</h3>
              {detail.trial_requests.map((tr) => (
                <div
                  key={tr.id}
                  className="p-2.5 rounded-xl border border-border text-xs"
                >
                  <strong>{tr.lesson_type}</strong> · {tr.status}
                  {tr.preferred_date && (
                    <span className="block text-muted">
                      Preferred: {tr.preferred_date} {tr.preferred_time_range || ""}
                    </span>
                  )}
                </div>
              ))}
              <form onSubmit={requestTrial} className="grid gap-2">
                <input
                  required
                  name="lesson_type"
                  defaultValue="Car trial"
                  placeholder="Lesson type"
                />
                <input type="date" name="preferred_date" />
                <input name="preferred_time_range" placeholder="Morning 8–10am" />
                <button type="submit" disabled={busy} className="action text-left">
                  + Request trial lesson
                </button>
              </form>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
