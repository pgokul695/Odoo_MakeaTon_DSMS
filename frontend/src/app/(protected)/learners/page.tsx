"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { FileUp, Plus, UserCheck } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Dialog } from "../../../components/ui/Dialog";
import { Drawer } from "../../../components/ui/Drawer";
import { PhoneInput } from "../../../components/ui/PhoneInput";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { Member, api } from "../../../lib/api";
import {
  INSTRUCTOR_GENDER_OPTIONS,
  INSTRUCTOR_PREFERENCE_OPTIONS,
} from "../../../lib/preferences";
import { useServerTable } from "../../../lib/useServerTable";
import {
  parseStructuredError,
  validateEmail,
  validatePhone,
} from "../../../lib/validation";

type LearnerDirectoryRow = {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;
  course_name: string | null;
  training_category: string | null;
  instructor_id: string | null;
  instructor_name: string | null;
  completed_lessons: number;
  enrollment_status: string;
  outstanding_paise: number;
  payment_status: string;
  joined_at: string;
  can_edit: boolean;
};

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
  instructor_id: string | null;
  notes: string | null;
  can_edit: boolean;
  can_assign_instructor: boolean;
};

type GuardianRow = {
  parent_id: string;
  name: string;
  email: string;
  relationship_type: string;
  can_view_documents: boolean;
};

type DocRow = {
  id: string;
  category: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  review_status: string;
  review_remarks: string | null;
};

type InstructorOpt = { id: string; name: string };

export default function LearnersPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const table = useServerTable<LearnerDirectoryRow>({
    endpoint: school ? `/schools/${school.id}/learners/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "name",
    defaultSortDir: "asc",
    initialFilters: { status: "all", lifecycle_status: "active", instructor_id: "all" },
  });
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [guardians, setGuardians] = useState<GuardianRow[]>([]);
  const [docs, setDocs] = useState<DocRow[]>([]);
  const [instructors, setInstructors] = useState<InstructorOpt[]>([]);
  const [parentCandidates, setParentCandidates] = useState<Member[]>([]);
  const [docCategory, setDocCategory] = useState("identity_proof");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newGender, setNewGender] = useState("not_specified");
  const [newPref, setNewPref] = useState("no_preference");
  const [sendInvite, setSendInvite] = useState(false);
  const [createErrors, setCreateErrors] = useState<Record<string, string>>({});

  const canCreate = Boolean(
    school?.roles.some((r) => ["owner", "admin", "office"].includes(r)),
  );

  const selectedParam = searchParams.get("selected");
  const canReviewDocs = school?.permissions.includes("documents.review");
  const canManageGuardians =
    school?.permissions.includes("guardians.manage.any") ||
    school?.permissions.includes("guardians.manage.self");

  const openDrawer = useCallback(
    async (learnerId: string, schoolId: string) => {
      setError("");
      try {
        const prof = await api<LearnerProfile>(
          `/schools/${schoolId}/learners/${learnerId}`,
        );
        setProfile(prof);
        const [g, d] = await Promise.all([
          api<GuardianRow[]>(
            `/schools/${schoolId}/learners/${learnerId}/guardians`,
          ).catch(() => []),
          api<{ items: DocRow[] }>(
            `/schools/${schoolId}/documents?learner_id=${learnerId}`,
          )
            .then((r) => r.items)
            .catch(() => []),
        ]);
        setGuardians(g);
        setDocs(d);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [],
  );

  useEffect(() => {
    if (!school) return;
    let alive = true;
    const t = selectedParam
      ? setTimeout(() => {
          if (alive) void openDrawer(selectedParam, school.id);
        }, 0)
      : undefined;

    if (school.permissions.includes("instructors.read")) {
      api<{ items: InstructorOpt[] }>(`/schools/${school.id}/instructors/paged?page=1&page_size=50`)
        .then((res) => alive && setInstructors(res.items))
        .catch(() => {});
    }
    if (school.permissions.includes("members.manage")) {
      api<{ items: Member[] }>(`/schools/${school.id}/members/paged?role=parent&page=1&page_size=50`)
        .then((res) => alive && setParentCandidates(res.items))
        .catch(() => {});
    }
    return () => {
      alive = false;
    };
  }, [school, selectedParam, openDrawer]);

  if (!school) return null;

  async function saveProfile(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setSaving(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const instId = String(fd.get("instructor_id") || "").trim();
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}`,
        {
          display_name: String(fd.get("display_name") || profile.name),
          phone: String(fd.get("phone") || "") || null,
          vehicle_interest: String(fd.get("vehicle_interest") || "") || null,
          learner_licence_status: String(
            fd.get("learner_licence_status") || "none",
          ),
          pickup_required: fd.get("pickup_required") === "on",
          pickup_address: String(fd.get("pickup_address") || "") || null,
          ...(profile.can_assign_instructor
            ? { instructor_id: instId || null }
            : {}),
        },
        "PATCH",
      );
      table.refresh();
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function linkParent(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setSaving(true);
    const fd = new FormData(e.currentTarget);
    const parentId = String(fd.get("parent_id") || "");
    if (!parentId) return;
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}/guardians/${parentId}`,
        {
          active: true,
          relationship_type: String(fd.get("relationship_type") || "parent"),
          can_view_documents: fd.get("can_view_documents") === "on",
        },
        "PUT",
      );
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function revokeParent(parentId: string) {
    if (!school || !profile) return;
    setSaving(true);
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}/guardians/${parentId}`,
        { active: false },
        "PUT",
      );
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function uploadFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !school || !profile) return;
    setSaving(true);
    setError("");
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      await api(`/schools/${school.id}/documents`, {
        learner_id: profile.id,
        category: docCategory,
        filename: file.name,
        mime_type: file.type || "application/octet-stream",
        content_base64: btoa(binary),
      });
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
      e.target.value = "";
    }
  }

  async function reviewDoc(docId: string, status: string) {
    if (!school || !profile) return;
    setSaving(true);
    try {
      await api(`/schools/${school.id}/documents/${docId}/review`, {
        status,
      });
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function createLearner(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || saving) return;
    setError("");
    const nextErrs: Record<string, string> = {};
    if (!newName.trim()) nextErrs.name = "Full name is required.";
    const pErr = validatePhone(newPhone, !newEmail.trim());
    if (pErr) nextErrs.phone = pErr;
    const eErr = validateEmail(newEmail, sendInvite);
    if (eErr) nextErrs.email = eErr;
    if (Object.keys(nextErrs).length > 0) {
      setCreateErrors(nextErrs);
      return;
    }

    setSaving(true);
    try {
      await api(`/schools/${school.id}/learners`, {
        name: newName.trim(),
        phone: newPhone.trim() || null,
        email: newEmail.trim() || null,
        gender: newGender,
        instructor_preference: newGender === "woman" ? newPref : "no_preference",
        send_invitation: sendInvite,
      });
      setShowCreate(false);
      setNewName("");
      setNewPhone("");
      setNewEmail("");
      setNewGender("not_specified");
      setNewPref("no_preference");
      setSendInvite(false);
      setCreateErrors({});
      table.refresh();
    } catch (err) {
      const parsed = parseStructuredError(err);
      setCreateErrors((prev) => ({
        ...prev,
        [parsed.field || "form"]: parsed.message,
      }));
    } finally {
      setSaving(false);
    }
  }

  const apiBase =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Learners</h1>
          <p className="text-sm text-muted mt-1">
            {table.total} learner{table.total === 1 ? "" : "s"} at {school.name}
          </p>
        </div>
        {canCreate && (
          <button
            type="button"
            className="btn-primary text-xs"
            onClick={() => {
              setCreateErrors({});
              setShowCreate(true);
            }}
          >
            <Plus size={15} /> New learner
          </button>
        )}
      </div>

      {error && <p role="alert">{error}</p>}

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
        searchPlaceholder="Search name, phone, or email…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        onRowClick={(r) => router.push(`/learners/${r.id}`)}
        filters={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Learner lifecycle filter"
              value={table.filters.lifecycle_status ?? "active"}
              onChange={(e) => table.setFilter("lifecycle_status", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="active">Active learners</option>
              <option value="suspended">Suspended</option>
              <option value="withdrawn">Withdrawn</option>
              <option value="archived">Archived</option>
              <option value="all">All learners</option>
            </select>
            <select
              aria-label="Enrollment status filter"
              value={table.filters.status ?? "all"}
              onChange={(e) => table.setFilter("status", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All enrollments</option>
              <option value="ACTIVE">Active</option>
              <option value="COMPLETED">Completed</option>
              <option value="NONE">Not enrolled</option>
            </select>
            {instructors.length > 0 && (
              <select
                aria-label="Instructor filter"
                value={table.filters.instructor_id ?? "all"}
                onChange={(e) => table.setFilter("instructor_id", e.target.value)}
                className="w-auto min-h-10 text-sm"
              >
                <option value="all">All instructors</option>
                {instructors.map((inst) => (
                  <option key={inst.id} value={inst.id}>
                    {inst.name}
                  </option>
                ))}
              </select>
            )}
          </div>
        }
        emptyAction={
          (table.debouncedSearch || table.filters.status !== "all" || table.filters.instructor_id !== "all") ? (
            <button type="button" className="btn-secondary text-xs" onClick={table.resetFilters}>
              Clear filters
            </button>
          ) : undefined
        }
        columns={[
          {
            key: "name",
            header: "Learner",
            sortKey: "name",
            hideable: false,
            cell: (r) => (
              <div>
                <div className="font-medium">{r.name}</div>
                {(r.phone || r.email) && (
                  <div className="text-xs text-muted">{r.phone || r.email}</div>
                )}
              </div>
            ),
          },
          {
            key: "course",
            header: "Course",
            cell: (r) => r.course_name || <span className="text-muted">—</span>,
          },
          {
            key: "instructor",
            header: "Instructor",
            cell: (r) => r.instructor_name || <span className="text-muted">Unassigned</span>,
          },
          {
            key: "lessons",
            header: "Lessons",
            cell: (r) => r.completed_lessons,
          },
          {
            key: "enrollment_status",
            header: "Enrollment",
            sortKey: "status",
            cell: (r) => <StatusBadge status={r.enrollment_status} />,
          },
          {
            key: "payment_status",
            header: "Payment",
            cell: (r) =>
              r.outstanding_paise > 0 ? (
                <StatusBadge
                  status="PENDING"
                  label={`₹${Math.round(r.outstanding_paise / 100).toLocaleString("en-IN")} due`}
                />
              ) : (
                <StatusBadge status={r.payment_status} />
              ),
          },
          {
            key: "joined",
            header: "Joined",
            sortKey: "joined",
            cell: (r) => (
              <span className="text-xs text-muted">
                {new Date(r.joined_at).toLocaleDateString()}
              </span>
            ),
          },
        ]}
      />

      <Drawer
        open={Boolean(profile)}
        title={profile?.name || "Learner profile"}
        description={
          profile?.learner_code
            ? `ID: ${profile.learner_code}`
            : "Scoped learner details, guardians, and documents"
        }
        onClose={() => setProfile(null)}
      >
        {profile && (
          <div className="grid gap-6">
            <form onSubmit={saveProfile} className="grid gap-3">
              <label>
                Display name
                <input
                  required
                  name="display_name"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.name}
                />
              </label>
              <label>
                Phone
                <input
                  name="phone"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.phone || ""}
                />
              </label>
              <label>
                Vehicle interest
                <input
                  name="vehicle_interest"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.vehicle_interest || ""}
                  placeholder="car / two_wheeler"
                />
              </label>
              <label>
                Learner licence status
                <select
                  name="learner_licence_status"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.learner_licence_status}
                >
                  <option value="none">None</option>
                  <option value="applied">Applied</option>
                  <option value="active">Active</option>
                  <option value="expired">Expired</option>
                </select>
              </label>
              {profile.can_assign_instructor && instructors.length > 0 && (
                <label>
                  Assigned instructor
                  <select
                    name="instructor_id"
                    disabled={saving}
                    defaultValue={profile.instructor_id || ""}
                  >
                    <option value="">Unassigned</option>
                    {instructors.map((inst) => (
                      <option key={inst.id} value={inst.id}>
                        {inst.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  name="pickup_required"
                  disabled={!profile.can_edit || saving}
                  defaultChecked={profile.pickup_required}
                  className="size-4 min-h-0 w-4 mt-0"
                />
                Pick-up required
              </label>
              <label>
                Pick-up address
                <input
                  name="pickup_address"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.pickup_address || ""}
                />
              </label>
              {profile.can_edit && (
                <button type="submit" disabled={saving} className="btn">
                  Save profile
                </button>
              )}
            </form>

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-base">Linked guardians</h3>
              {guardians.length === 0 ? (
                <p className="text-sm text-muted">
                  No active guardian links for this learner.
                </p>
              ) : (
                guardians.map((g) => (
                  <div
                    key={g.parent_id}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-[var(--card-elevated)] border border-border"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <UserCheck
                        size={16}
                        className="text-primary shrink-0"
                        aria-hidden
                      />
                      <div className="min-w-0">
                        <div className="text-sm font-medium truncate">
                          {g.name} ({g.relationship_type})
                        </div>
                        <div className="text-xs text-muted">
                          Docs: {g.can_view_documents ? "Allowed" : "Restricted"}
                        </div>
                      </div>
                    </div>
                    {canManageGuardians && (
                      <button
                        type="button"
                        disabled={saving}
                        className="action text-xs text-[var(--error)]"
                        onClick={() => revokeParent(g.parent_id)}
                      >
                        Revoke
                      </button>
                    )}
                  </div>
                ))
              )}

              {canManageGuardians && parentCandidates.length > 0 && (
                <form onSubmit={linkParent} className="grid gap-2 pt-1">
                  <select name="parent_id" required>
                    <option value="">Select parent account…</option>
                    {parentCandidates.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.email})
                      </option>
                    ))}
                  </select>
                  <select name="relationship_type" defaultValue="parent">
                    <option value="parent">Parent</option>
                    <option value="guardian">Guardian</option>
                    <option value="sponsor">Sponsor</option>
                    <option value="representative">Representative</option>
                  </select>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      name="can_view_documents"
                      className="size-4 min-h-0 w-4 mt-0"
                    />
                    Allow document access
                  </label>
                  <button type="submit" disabled={saving} className="action text-left">
                    + Link parent / guardian
                  </button>
                </form>
              )}
            </div>

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-base">Documents</h3>
              {docs.map((d) => (
                <div
                  key={d.id}
                  className="grid gap-2 p-2.5 rounded-xl border border-border text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong className="truncate">{d.original_filename}</strong>
                    <span className="badge">
                      {d.review_status.replaceAll("_", " ")}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <a
                      href={`${apiBase}/schools/${school.id}/documents/${d.id}/download`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Download
                    </a>
                    {canReviewDocs && d.review_status === "PENDING" && (
                      <>
                        <button
                          type="button"
                          className="action text-xs"
                          onClick={() => reviewDoc(d.id, "ACCEPTED")}
                        >
                          Accept
                        </button>
                        <button
                          type="button"
                          className="action text-xs text-[var(--warning)]"
                          onClick={() =>
                            reviewDoc(d.id, "REPLACEMENT_REQUESTED")
                          }
                        >
                          Request replacement
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
              <div className="grid gap-2">
                <select
                  aria-label="Document category"
                  value={docCategory}
                  onChange={(e) => setDocCategory(e.target.value)}
                >
                  <option value="identity_proof">Identity proof</option>
                  <option value="address_proof">Address proof</option>
                  <option value="photograph">Photograph</option>
                  <option value="learner_licence">Learner licence</option>
                  <option value="driving_licence">Driving licence</option>
                  <option value="other">Other</option>
                </select>
                <label className="inline-flex items-center gap-2 action cursor-pointer">
                  <FileUp size={15} aria-hidden />
                  Upload PDF or image (max 5 MB)
                  <input
                    type="file"
                    accept="application/pdf,image/jpeg,image/png,image/webp"
                    disabled={saving}
                    onChange={uploadFile}
                    className="sr-only"
                  />
                </label>
              </div>
            </div>
          </div>
        )}
      </Drawer>

      <Dialog
        open={showCreate}
        title="New learner"
        description="Create a learner profile. Provide at least a phone number or email address."
        onClose={() => setShowCreate(false)}
      >
        <form onSubmit={createLearner} className="grid gap-3">
          {createErrors.form && <p role="alert">{createErrors.form}</p>}
          <label className="grid gap-1 text-sm">
            <span>Full name *</span>
            <input
              required
              value={newName}
              onChange={(e) => {
                setNewName(e.target.value);
                setCreateErrors((p) => ({ ...p, name: "" }));
              }}
              placeholder="Learner full name"
            />
            {createErrors.name && (
              <span className="text-xs text-[var(--error)]">{createErrors.name}</span>
            )}
          </label>
          <div className="grid gap-1 text-sm">
            <span className="font-semibold">Phone</span>
            <PhoneInput
              value={newPhone}
              onChange={(val) => {
                setNewPhone(val);
                setCreateErrors((p) => ({ ...p, phone: "" }));
              }}
              error={createErrors.phone}
            />
          </div>
          <label className="grid gap-1 text-sm">
            <span>Email {sendInvite ? "*" : "(optional)"}</span>
            <input
              type="email"
              required={sendInvite}
              value={newEmail}
              onChange={(e) => {
                setNewEmail(e.target.value);
                setCreateErrors((p) => ({ ...p, email: "" }));
              }}
              onBlur={() => {
                const msg = validateEmail(newEmail, sendInvite);
                if (msg) setCreateErrors((p) => ({ ...p, email: msg }));
              }}
              placeholder="learner@example.com"
            />
            {createErrors.email && (
              <span className="text-xs text-[var(--error)]">{createErrors.email}</span>
            )}
          </label>
          <label className="grid gap-1 text-sm">
            <span>Gender (optional)</span>
            <select
              value={newGender}
              onChange={(e) => {
                const g = e.target.value;
                setNewGender(g);
                if (g !== "woman") setNewPref("no_preference");
              }}
            >
              {INSTRUCTOR_GENDER_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          {newGender === "woman" && (
            <label className="grid gap-1 text-sm">
              <span>Instructor preference</span>
              <select value={newPref} onChange={(e) => setNewPref(e.target.value)}>
                {INSTRUCTOR_PREFERENCE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="inline-flex items-center gap-2 text-xs font-normal">
            <input
              type="checkbox"
              checked={sendInvite}
              onChange={(e) => setSendInvite(e.target.checked)}
            />
            <span>Send account invitation email now</span>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              className="btn-secondary text-xs"
              onClick={() => setShowCreate(false)}
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={saving}>
              {saving ? "Creating…" : "Create learner"}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
