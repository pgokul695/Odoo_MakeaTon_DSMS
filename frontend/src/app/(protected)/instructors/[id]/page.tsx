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
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type InstructorItem = {
  id: string;
  name: string;
  phone: string | null;
  email: string;
  engagement_status: "active" | "on_leave" | "inactive";
  vehicle_categories: string[];
  working_days: string[];
  preferred_shifts: string[];
  service_areas: string[];
  licence_number: string | null;
  licence_expiry: string | null;
  notes: string | null;
};

export default function InstructorWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [instructor, setInstructor] = useState<InstructorItem | null>(null);
  const [lessons, setLessons] = useState<Array<{ id: string; lesson_code: string; learner_name?: string; planned_start_at: string; status: string }>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  const canManage = school?.permissions.includes("instructors.manage");
  useUnsavedChanges(dirty);

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const [listRes, lsnRes] = await Promise.all([
        api<{ items: InstructorItem[] }>(`/schools/${school.id}/instructors/paged?page_size=100`),
        api<{ items: typeof lessons }>(`/schools/${school.id}/lessons/paged?instructor_id=${id}&page_size=25`).catch(
          () => ({ items: [] }),
        ),
      ]);
      const found = listRes.items.find((x) => x.id === id) || null;
      if (!found) throw new Error("Instructor not found");
      setInstructor(found);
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

  function switchTab(next: string) {
    setTab(next);
    router.replace(`/instructors/${id}?tab=${next}`, { scroll: false });
  }

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !instructor) return;
    setSaving(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    const splitCsv = (key: string) =>
      String(fd.get(key) || "")
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
    try {
      await api(
        `/schools/${school.id}/instructors/${instructor.id}`,
        {
          display_name: String(fd.get("display_name") || "").trim(),
          phone: String(fd.get("phone") || "").trim() || null,
          engagement_status: String(fd.get("engagement_status") || "active"),
          vehicle_categories: splitCsv("vehicle_categories"),
          working_days: splitCsv("working_days"),
          preferred_shifts: splitCsv("preferred_shifts"),
          service_areas: splitCsv("service_areas"),
          licence_number: String(fd.get("licence_number") || "").trim() || null,
          notes: String(fd.get("notes") || "").trim() || null,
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
      subtitle={instructor ? `${instructor.email}${instructor.phone ? ` · ${instructor.phone}` : ""}` : undefined}
      primaryAction={
        <Link href="/availability" className="btn-primary text-xs">
          Manage shifts & leave
        </Link>
      }
      summary={
        instructor
          ? [
              {
                label: "Vehicle categories",
                value: (instructor.vehicle_categories ?? []).join(", ") || "None",
              },
              {
                label: "Working days",
                value: (instructor.working_days ?? []).join(", ") || "Not set",
              },
              {
                label: "Service areas",
                value: (instructor.service_areas ?? []).join(", ") || "All",
              },
              { label: "Scheduled lessons", value: lessons.length },
            ]
          : undefined
      }
      tabs={[
        { id: "overview", label: "Overview & Qualifications" },
        { id: "schedule", label: "Schedule", count: lessons.length },
      ]}
      activeTab={tab}
      onTabChange={switchTab}
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {notice && <div className="panel text-sm border-[var(--primary)]/40">{notice}</div>}

      {instructor && tab === "overview" && (
        <form onSubmit={save} onChange={() => setDirty(true)} className="grid gap-4">
          <FormSection title="Instructor profile & qualifications">
            <FormField label="Display name" required>
              <input name="display_name" required defaultValue={instructor.name} disabled={!canManage} />
            </FormField>
            <FormField label="Phone">
              <input name="phone" defaultValue={instructor.phone || ""} disabled={!canManage} />
            </FormField>
            <FormField label="Engagement status">
              <select name="engagement_status" defaultValue={instructor.engagement_status} disabled={!canManage}>
                <option value="active">Active</option>
                <option value="on_leave">On leave</option>
                <option value="inactive">Inactive</option>
              </select>
            </FormField>
            <FormField label="Driving licence reference">
              <input name="licence_number" defaultValue={instructor.licence_number || ""} disabled={!canManage} />
            </FormField>
            <FormField label="Vehicle categories (comma-separated)">
              <input
                name="vehicle_categories"
                defaultValue={(instructor.vehicle_categories ?? []).join(", ")}
                placeholder="two_wheeler, lmv"
                disabled={!canManage}
              />
            </FormField>
            <FormField label="Working days (comma-separated)">
              <input
                name="working_days"
                defaultValue={(instructor.working_days ?? []).join(", ")}
                placeholder="mon, tue, wed, thu, fri, sat"
                disabled={!canManage}
              />
            </FormField>
            <FormField label="Preferred shifts (comma-separated)">
              <input
                name="preferred_shifts"
                defaultValue={(instructor.preferred_shifts ?? []).join(", ")}
                placeholder="morning, evening"
                disabled={!canManage}
              />
            </FormField>
            <FormField label="Service areas (comma-separated)">
              <input
                name="service_areas"
                defaultValue={(instructor.service_areas ?? []).join(", ")}
                placeholder="Kakkanad, Edappally"
                disabled={!canManage}
              />
            </FormField>
            <FormField label="Notes" spanFull>
              <textarea name="notes" rows={3} defaultValue={instructor.notes || ""} disabled={!canManage} />
            </FormField>
          </FormSection>
          {canManage && <FormActions submitting={saving} dirty={dirty} submitLabel="Save profile" />}
        </form>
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
              <div key={l.id} className="flex items-center justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <div>
                  <span className="font-medium">{l.lesson_code}</span>
                  <div className="text-xs text-muted">{new Date(l.planned_start_at).toLocaleString()}</div>
                </div>
                <StatusBadge status={l.status} />
              </div>
            ))
          )}
        </div>
      )}
    </RecordWorkspace>
  );
}
