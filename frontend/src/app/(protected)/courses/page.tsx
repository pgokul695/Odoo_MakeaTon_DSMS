"use client";
import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { api } from "../../../lib/api";

type Course = {
  id: string;
  code: string;
  name: string;
  description: string;
  vehicle_category: "two_wheeler" | "car" | "refresher" | "other";
  pricing_model: "package" | "per_lesson";
  base_price_paise: number;
  extra_lesson_price_paise?: number;
  cancellation_hours?: number;
  practical_lesson_count: number;
  lesson_duration_minutes: number;
  included_services: string[];
  activity_requirements?: Array<{
    id: string;
    activity_type: string;
    session_count: number;
    duration_minutes: number;
  }>;
  active: boolean;
  version: number;
};

function formatInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function CoursesPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Course | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canManage = school?.permissions.includes("courses.manage");

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const res = await api<{ items: Course[] }>(
        `/schools/${school.id}/courses?include_inactive=${canManage ? "true" : "false"}`,
      );
      setCourses(res.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, canManage]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    api<{ items: Course[] }>(
      `/schools/${school.id}/courses?include_inactive=${canManage ? "true" : "false"}`,
    )
      .then((res) => alive && setCourses(res.items))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, canManage]);

  if (!school) return null;

  async function submitCreate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/courses`, {
        code: String(fd.get("code") || ""),
        name: String(fd.get("name") || ""),
        description: String(fd.get("description") || ""),
        vehicle_category: String(fd.get("vehicle_category") || "car"),
        pricing_model: String(fd.get("pricing_model") || "package"),
        base_price_paise: Math.round(Number(fd.get("price_inr") || 0) * 100),
        practical_lesson_count: Number(fd.get("practical_lesson_count") || 1),
        lesson_duration_minutes: Number(fd.get("lesson_duration_minutes") || 45),
        included_services: String(fd.get("services") || "")
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setCreating(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitEdit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !editing) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(
        `/schools/${school.id}/courses/${editing.id}`,
        {
          name: String(fd.get("name") || ""),
          description: String(fd.get("description") || ""),
          base_price_paise: Math.round(Number(fd.get("price_inr") || 0) * 100),
          practical_lesson_count: Number(fd.get("practical_lesson_count") || 1),
          lesson_duration_minutes: Number(
            fd.get("lesson_duration_minutes") || 45,
          ),
          active: fd.get("active") === "on",
        },
        "PATCH",
      );
      setEditing(null);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Courses</h1>
          <p className="text-sm text-muted mt-1">
            Training packages and lesson terms at {school.name}. Historical
            enrollments retain their accepted price snapshot.
          </p>
        </div>
        {canManage && (
          <button
            type="button"
            className="btn"
            onClick={() => setCreating(true)}
          >
            <Plus size={17} aria-hidden />
            New course
          </button>
        )}
      </div>

      {error && <p role="alert">{error}</p>}

      {courses === null ? (
        <p className="text-sm text-muted">Loading courses…</p>
      ) : courses.length === 0 ? (
        <p className="text-sm text-muted">No active courses configured.</p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {courses.map((c) => (
            <article key={c.id} className="panel grid gap-3 content-between">
              <div className="grid gap-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--faint-foreground)]">
                      {c.code} · v{c.version}
                    </span>
                    <h2 className="text-xl mt-0.5">{c.name}</h2>
                  </div>
                  <div className="text-right">
                    <div className="font-heading text-xl font-bold text-primary">
                      {formatInr(c.base_price_paise)}
                    </div>
                    <div className="text-xs text-muted">
                      {c.pricing_model === "per_lesson"
                        ? "per lesson"
                        : "package"}
                    </div>
                  </div>
                </div>
                <p className="text-sm text-muted">{c.description}</p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <span className="badge">
                    {c.practical_lesson_count} × {c.lesson_duration_minutes}m
                  </span>
                  {c.cancellation_hours !== undefined && (
                    <span className="badge off">
                      Cancel {c.cancellation_hours}h prior
                    </span>
                  )}
                  {c.extra_lesson_price_paise !== undefined && (
                    <span className="badge off">
                      Extra {formatInr(c.extra_lesson_price_paise)}
                    </span>
                  )}
                  {c.included_services.map((svc) => (
                    <span key={svc} className="badge off">
                      {svc}
                    </span>
                  ))}
                  {!c.active && <span className="badge off">Inactive</span>}
                </div>
              </div>
              {canManage && (
                <div className="pt-2 border-t border-border flex justify-end">
                  <button
                    type="button"
                    className="action min-h-10 px-2"
                    onClick={() => setEditing(c)}
                  >
                    Edit terms
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>
      )}

      <Drawer
        open={creating}
        title="Create course"
        description="Define a new training package for this school."
        onClose={() => setCreating(false)}
      >
        <form onSubmit={submitCreate} className="grid gap-4">
          <label>
            Course code
            <input required name="code" placeholder="LMV-BASIC" />
          </label>
          <label>
            Course name
            <input required name="name" placeholder="Car Learner" />
          </label>
          <label>
            Description
            <input required name="description" />
          </label>
          <label>
            Vehicle category
            <select name="vehicle_category" defaultValue="car">
              <option value="two_wheeler">Two-wheeler</option>
              <option value="car">Car</option>
              <option value="refresher">Refresher</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label>
            Pricing model
            <select name="pricing_model" defaultValue="package">
              <option value="package">Package</option>
              <option value="per_lesson">Per lesson</option>
            </select>
          </label>
          <label>
            Price (₹)
            <input required type="number" min={0} name="price_inr" defaultValue={7500} />
          </label>
          <label>
            Practical lessons
            <input required type="number" min={1} name="practical_lesson_count" defaultValue={20} />
          </label>
          <label>
            Minutes per lesson
            <input required type="number" min={15} name="lesson_duration_minutes" defaultValue={45} />
          </label>
          <label>
            Included services (comma-separated)
            <input name="services" placeholder="Home pick-up, Theory classes" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Save course
          </button>
        </form>
      </Drawer>

      <Drawer
        open={Boolean(editing)}
        title={editing ? `Edit ${editing.name}` : "Edit course"}
        description="Updating pricing or lesson counts increments the course version without altering existing enrollments."
        onClose={() => setEditing(null)}
      >
        {editing && (
          <form onSubmit={submitEdit} className="grid gap-4">
            <label>
              Course name
              <input required name="name" defaultValue={editing.name} />
            </label>
            <label>
              Description
              <input required name="description" defaultValue={editing.description} />
            </label>
            <label>
              Price (₹)
              <input
                required
                type="number"
                min={0}
                name="price_inr"
                defaultValue={Math.round(editing.base_price_paise / 100)}
              />
            </label>
            <label>
              Practical lessons
              <input
                required
                type="number"
                min={1}
                name="practical_lesson_count"
                defaultValue={editing.practical_lesson_count}
              />
            </label>
            <label>
              Minutes per lesson
              <input
                required
                type="number"
                min={15}
                name="lesson_duration_minutes"
                defaultValue={editing.lesson_duration_minutes}
              />
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                name="active"
                defaultChecked={editing.active}
                className="size-5 min-h-0 w-5 mt-0"
              />
              Active for new enrollments
            </label>
            <button type="submit" disabled={busy} className="btn">
              Update course
            </button>
          </form>
        )}
      </Drawer>
    </div>
  );
}
