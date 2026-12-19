"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Plus, X } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import {
  FormActions,
  FormField,
  FormSection,
  useUnsavedChanges,
} from "../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { LifecycleAuditList, LifecycleDialog } from "../../../../components/ui/LifecycleControls";
import { PhoneInput } from "../../../../components/ui/PhoneInput";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";
import {
  formatGenderLabel,
  INSTRUCTOR_GENDER_OPTIONS,
  SHIFT_OPTIONS,
  TRAINING_CATEGORY_OPTIONS,
  WEEKDAY_OPTIONS,
} from "../../../../lib/preferences";

type InstructorDetail = {
  id: string;
  name: string;
  phone: string | null;
  email: string;
  engagement_status: "active" | "on_leave" | "inactive";
  gender: string;
  accommodation_participating: boolean;
  vehicle_categories: string[];
  working_days: string[];
  preferred_shifts: string[];
  service_areas: string[];
  licence_number: string | null;
  licence_expiry: string | null;
  notes: string | null;
  can_edit: boolean;
  qualifications: Array<{
    id: string;
    qualification_code: string;
    label: string;
    status: string;
    valid_from: string | null;
    valid_to: string | null;
    notes: string | null;
  }>;
  shifts: Array<{
    id: string;
    day_of_week: number;
    start_time: string;
    end_time: string;
    shift_label: string | null;
  }>;
};

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function InstructorWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [instructor, setInstructor] = useState<InstructorDetail | null>(null);
  const [lessons, setLessons] = useState<
    Array<{
      id: string;
      lesson_code: string;
      learner_name?: string;
      planned_start_at: string;
      status: string;
    }>
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  // Structured form state (no comma-separated inputs)
  const [displayName, setDisplayName] = useState("");
  const [phone, setPhone] = useState("");
  const [engagementStatus, setEngagementStatus] = useState("active");
  const [gender, setGender] = useState("not_specified");
  const [accommodationParticipating, setAccommodationParticipating] = useState(true);
  const [licenceNumber, setLicenceNumber] = useState("");
  const [notes, setNotes] = useState("");
  const [vehicleCategories, setVehicleCategories] = useState<string[]>([]);
  const [workingDays, setWorkingDays] = useState<string[]>([]);
  const [preferredShifts, setPreferredShifts] = useState<string[]>([]);
  const [serviceAreas, setServiceAreas] = useState<string[]>([]);
  const [areaDraft, setAreaDraft] = useState("");
  const [lcModal, setLcModal] = useState<{ target: string; isDelete: boolean; title: string } | null>(null);
  const [lcImpact, setLcImpact] = useState<{
    can_delete: boolean;
    blockers: string[];
    upcoming_lessons?: number;
    historical_lessons?: number;
    assigned_learners?: number;
    assigned_vehicles?: number;
  } | null>(null);
  const [otherInstructors, setOtherInstructors] = useState<Array<{ id: string; label: string }>>([]);
  const [auditRefresh, setAuditRefresh] = useState(0);

  async function openLifecycleModal(target: string, title: string, isDelete = false) {
    if (!school || !id) return;
    setError("");
    try {
      const [imp, instList] = await Promise.all([
        api<typeof lcImpact>(`/schools/${school.id}/lifecycle/instructors/${id}/impact`),
        api<{ items: Array<{ id: string; name: string; engagement_status: string }> }>(
          `/schools/${school.id}/instructors/paged?status=active&page_size=100`,
        ),
      ]);
      setLcImpact(imp);
      setOtherInstructors(
        instList.items.filter((x) => x.id !== id).map((x) => ({ id: x.id, label: x.name })),
      );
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
      const [detail, lsnRes] = await Promise.all([
        api<InstructorDetail>(`/schools/${school.id}/instructors/${id}`),
        api<{ items: typeof lessons }>(
          `/schools/${school.id}/lessons/paged?instructor_id=${id}&page_size=25`,
        ).catch(() => ({ items: [] })),
      ]);
      setInstructor(detail);
      setDisplayName(detail.name);
      setPhone(detail.phone || "");
      setEngagementStatus(detail.engagement_status);
      setGender(detail.gender || "not_specified");
      setAccommodationParticipating(detail.accommodation_participating ?? true);
      setLicenceNumber(detail.licence_number || "");
      setNotes(detail.notes || "");
      setVehicleCategories(detail.vehicle_categories || []);
      setWorkingDays(detail.working_days || []);
      setPreferredShifts(detail.preferred_shifts || []);
      setServiceAreas(detail.service_areas || []);
      setLessons(lsnRes.items);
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

  const canEdit = Boolean(
    instructor?.can_edit || school.permissions.includes("instructors.manage"),
  );

  function switchTab(next: string) {
    setTab(next);
    router.replace(`/instructors/${id}?tab=${next}`, { scroll: false });
  }

  function toggleItem(list: string[], value: string, setter: (v: string[]) => void) {
    if (!canEdit) return;
    setter(list.includes(value) ? list.filter((x) => x !== value) : [...list, value]);
    setDirty(true);
  }

  function addServiceArea() {
    const trimmed = areaDraft.trim();
    if (!trimmed || !canEdit) return;
    if (!serviceAreas.includes(trimmed)) {
      setServiceAreas([...serviceAreas, trimmed]);
      setDirty(true);
    }
    setAreaDraft("");
  }

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !instructor) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await api(
        `/schools/${school.id}/instructors/${instructor.id}`,
        {
          display_name: displayName.trim(),
          phone: phone.trim() || null,
          engagement_status: engagementStatus,
          gender,
          accommodation_participating: accommodationParticipating,
          vehicle_categories: vehicleCategories,
          working_days: workingDays,
          preferred_shifts: preferredShifts,
          service_areas: serviceAreas,
          licence_number: licenceNumber.trim() || null,
          notes: notes.trim() || null,
        },
        "PATCH",
      );
      setNotice("Instructor profile saved.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <RecordWorkspace
      backHref="/instructors"
      backLabel="All instructors"
      breadcrumbs={[
        { label: "Instructors", href: "/instructors" },
        { label: instructor?.name || "Record" },
      ]}
      title={instructor?.name || "Instructor"}
      status={instructor?.engagement_status}
      subtitle={
        instructor
          ? `${instructor.email}${instructor.phone ? ` · ${instructor.phone}` : ""} · ${formatGenderLabel(instructor.gender)}`
          : undefined
      }
      primaryAction={
        <Link href="/availability" className="btn-primary text-xs">
          Manage shifts &amp; leave
        </Link>
      }
      summary={
        instructor
          ? [
              { label: "Gender", value: formatGenderLabel(instructor.gender) },
              {
                label: "Vehicle categories",
                value: instructor.vehicle_categories.length
                  ? instructor.vehicle_categories
                      .map(
                        (c) =>
                          TRAINING_CATEGORY_OPTIONS.find((o) => o.value === c)?.label || c,
                      )
                      .join(", ")
                  : "None",
              },
              {
                label: "Working days",
                value: instructor.working_days.length
                  ? instructor.working_days.map((d) => d.toUpperCase()).join(", ")
                  : "Not set",
              },
              { label: "Scheduled lessons", value: lessons.length },
            ]
          : undefined
      }
      tabs={[
        { id: "overview", label: "Profile & Capabilities" },
        {
          id: "qualifications",
          label: "Qualifications & Shifts",
          count:
            (instructor?.qualifications.length || 0) + (instructor?.shifts.length || 0),
        },
        { id: "schedule", label: "Schedule", count: lessons.length },
      ]}
      activeTab={tab}
      onTabChange={switchTab}
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {notice && <p className="notice">{notice}</p>}

      {instructor && tab === "overview" && (
        <form onSubmit={save} className="grid gap-4">
          <FormSection title="Identity & profile">
            <FormField label="Display name" required>
              <input
                required
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value);
                  setDirty(true);
                }}
                disabled={!canEdit}
              />
            </FormField>
            <FormField label="Phone">
              <PhoneInput
                value={phone}
                onChange={(val) => {
                  setPhone(val);
                  setDirty(true);
                }}
                disabled={!canEdit}
              />
            </FormField>
            <FormField label="Gender">
              <select
                aria-label="Instructor gender"
                value={gender}
                onChange={(e) => {
                  setGender(e.target.value);
                  setDirty(true);
                }}
                disabled={!canEdit}
              >
                {INSTRUCTOR_GENDER_OPTIONS.map((g) => (
                  <option key={g.value} value={g.value}>
                    {g.label}
                  </option>
                ))}
              </select>
            </FormField>
            {gender === "woman" && (
              <FormField label="Accommodation assignments">
                <label className="inline-flex items-center gap-2 text-xs font-normal pt-2">
                  <input
                    type="checkbox"
                    checked={accommodationParticipating}
                    onChange={(e) => {
                      setAccommodationParticipating(e.target.checked);
                      setDirty(true);
                    }}
                    disabled={!canEdit}
                  />
                  <span>Participate in women-instructor preference assignments</span>
                </label>
              </FormField>
            )}
            <FormField label="Engagement status">
              <select
                value={engagementStatus}
                onChange={(e) => {
                  setEngagementStatus(e.target.value);
                  setDirty(true);
                }}
                disabled={!canEdit}
              >
                <option value="active">Active</option>
                <option value="on_leave">On leave</option>
                <option value="inactive">Inactive</option>
              </select>
            </FormField>
            <FormField label="Driving licence reference">
              <input
                value={licenceNumber}
                onChange={(e) => {
                  setLicenceNumber(e.target.value);
                  setDirty(true);
                }}
                disabled={!canEdit}
              />
            </FormField>
          </FormSection>

          <FormSection title="Structured teaching capabilities">
            <FormField label="Vehicle categories" spanFull>
              <div className="flex flex-wrap gap-2 mt-1">
                {TRAINING_CATEGORY_OPTIONS.map((cat) => {
                  const active = vehicleCategories.includes(cat.value);
                  return (
                    <button
                      key={cat.value}
                      type="button"
                      aria-pressed={active}
                      disabled={!canEdit}
                      onClick={() =>
                        toggleItem(vehicleCategories, cat.value, setVehicleCategories)
                      }
                      className={
                        "rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors " +
                        (active
                          ? "border-primary bg-[var(--selected)] text-[var(--selected-foreground)]"
                          : "border-border bg-[var(--card)] text-muted hover:text-foreground")
                      }
                    >
                      {cat.label}
                    </button>
                  );
                })}
              </div>
            </FormField>

            <FormField label="Working days" spanFull>
              <div className="flex flex-wrap gap-2 mt-1">
                {WEEKDAY_OPTIONS.map((d) => {
                  const active = workingDays.includes(d.value);
                  return (
                    <button
                      key={d.value}
                      type="button"
                      aria-pressed={active}
                      disabled={!canEdit}
                      onClick={() => toggleItem(workingDays, d.value, setWorkingDays)}
                      className={
                        "rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors " +
                        (active
                          ? "border-primary bg-[var(--selected)] text-[var(--selected-foreground)]"
                          : "border-border bg-[var(--card)] text-muted hover:text-foreground")
                      }
                    >
                      {d.label}
                    </button>
                  );
                })}
              </div>
            </FormField>

            <FormField label="Preferred shifts" spanFull>
              <div className="flex flex-wrap gap-2 mt-1">
                {SHIFT_OPTIONS.map((s) => {
                  const active = preferredShifts.includes(s.value);
                  return (
                    <button
                      key={s.value}
                      type="button"
                      aria-pressed={active}
                      disabled={!canEdit}
                      onClick={() =>
                        toggleItem(preferredShifts, s.value, setPreferredShifts)
                      }
                      className={
                        "rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors " +
                        (active
                          ? "border-primary bg-[var(--selected)] text-[var(--selected-foreground)]"
                          : "border-border bg-[var(--card)] text-muted hover:text-foreground")
                      }
                    >
                      {s.label}
                    </button>
                  );
                })}
              </div>
            </FormField>

            <FormField label="Service areas" spanFull>
              <div className="grid gap-2 mt-1">
                <div className="flex flex-wrap gap-1.5">
                  {serviceAreas.map((area) => (
                    <span
                      key={area}
                      className="inline-flex items-center gap-1 rounded-full border border-border bg-[var(--card-elevated)] px-2.5 py-1 text-xs font-medium"
                    >
                      {area}
                      {canEdit && (
                        <button
                          type="button"
                          aria-label={`Remove ${area}`}
                          onClick={() => {
                            setServiceAreas(serviceAreas.filter((a) => a !== area));
                            setDirty(true);
                          }}
                          className="text-muted hover:text-foreground"
                        >
                          <X size={12} />
                        </button>
                      )}
                    </span>
                  ))}
                  {serviceAreas.length === 0 && (
                    <span className="text-xs text-muted">No service areas added yet.</span>
                  )}
                </div>
                {canEdit && (
                  <div className="flex items-center gap-2 max-w-sm">
                    <input
                      value={areaDraft}
                      onChange={(e) => setAreaDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          addServiceArea();
                        }
                      }}
                      placeholder="Add locality (e.g. Kakkanad)"
                      className="min-h-9 text-sm"
                    />
                    <button
                      type="button"
                      className="btn-secondary text-xs shrink-0"
                      onClick={addServiceArea}
                    >
                      <Plus size={14} /> Add
                    </button>
                  </div>
                )}
              </div>
            </FormField>

            <FormField label="Notes" spanFull>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => {
                  setNotes(e.target.value);
                  setDirty(true);
                }}
                disabled={!canEdit}
              />
            </FormField>
          </FormSection>

          {canEdit && (
            <FormActions submitting={saving} dirty={dirty} submitLabel="Save profile" />
          )}
        </form>
      )}

      {instructor && tab === "qualifications" && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="panel grid gap-3 content-start">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Structured qualifications</h2>
              <Link href="/availability" className="btn-secondary text-xs">
                Manage in Availability
              </Link>
            </div>
            {instructor.qualifications.length === 0 ? (
              <p className="text-sm text-muted">No qualification records found.</p>
            ) : (
              instructor.qualifications.map((q) => (
                <div
                  key={q.id}
                  className="flex items-center justify-between gap-2 py-2 border-b border-border last:border-0 text-sm"
                >
                  <div>
                    <div className="font-medium">{q.label}</div>
                    <div className="text-xs text-muted">
                      {q.qualification_code}
                      {q.valid_to ? ` · Valid until ${q.valid_to}` : ""}
                    </div>
                  </div>
                  <StatusBadge status={q.status.toUpperCase()} />
                </div>
              ))
            )}
          </div>

          <div className="panel grid gap-3 content-start">
            <h2 className="text-base font-semibold">Configured shifts</h2>
            {instructor.shifts.length === 0 ? (
              <p className="text-sm text-muted">No weekly shifts configured.</p>
            ) : (
              instructor.shifts.map((s) => (
                <div
                  key={s.id}
                  className="flex items-center justify-between py-2 border-b border-border last:border-0 text-sm"
                >
                  <span className="font-medium">
                    {DAY_NAMES[s.day_of_week] || `Day ${s.day_of_week}`}
                  </span>
                  <span className="text-xs text-muted">
                    {s.start_time} – {s.end_time}
                    {s.shift_label ? ` (${s.shift_label})` : ""}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {instructor && tab === "schedule" && (
        <div className="panel grid gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Assigned lessons</h2>
            <Link href="/schedule" className="btn-secondary text-xs">
              Open scheduler
            </Link>
          </div>
          {lessons.length === 0 ? (
            <p className="text-sm text-muted">No lessons assigned.</p>
          ) : (
            lessons.map((l) => (
              <div
                key={l.id}
                className="flex items-center justify-between py-2 border-b border-border last:border-0 text-sm"
              >
                <div>
                  <span className="font-medium">{l.lesson_code}</span>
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

      {instructor && school && (
        <div className="panel grid gap-3 mt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Lifecycle management</h2>
              <p className="text-xs text-muted">
                Suspend temporarily, deactivate while preserving history, reactivate, or permanently delete unused profiles.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {instructor.engagement_status === "active" ? (
                <>
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    onClick={() => void openLifecycleModal("suspended", "Suspend instructor")}
                  >
                    Suspend
                  </button>
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    onClick={() => void openLifecycleModal("inactive", "Deactivate instructor")}
                  >
                    Deactivate
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="btn-primary text-xs"
                  onClick={() => void openLifecycleModal("active", "Reactivate instructor")}
                >
                  Reactivate
                </button>
              )}
              <button
                type="button"
                className="btn-secondary text-xs text-rose-400"
                onClick={() => void openLifecycleModal("delete", "Delete instructor permanently", true)}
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
          showLessonResolution={!lcModal.isDelete && lcModal.target !== "active"}
          replacementOptions={otherInstructors}
          replacementLabel="Reassign upcoming lessons to"
          showRevokeMembership={!lcModal.isDelete && lcModal.target !== "active"}
          onSubmit={async (payload) => {
            if (lcModal.isDelete) {
              await api(`/schools/${school.id}/lifecycle/instructors/${id}`, {}, "DELETE");
              router.push("/instructors");
              return;
            }
            await api(`/schools/${school.id}/lifecycle/instructors/${id}/transition`, {
              target_status: lcModal.target,
              reason: payload.reason,
              notes: payload.notes || null,
              lesson_action: payload.lesson_action,
              reassign_to_instructor_id:
                payload.lesson_action === "reassign" ? payload.reassign_to_id || null : null,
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
