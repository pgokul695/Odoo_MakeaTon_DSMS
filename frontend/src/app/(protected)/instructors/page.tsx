"use client";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { api } from "../../../lib/api";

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

export default function InstructorsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [items, setItems] = useState<InstructorItem[] | null>(null);
  const [selected, setSelected] = useState<InstructorItem | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canManage = school?.permissions.includes("instructors.manage");

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const rows = await api<InstructorItem[]>(
        `/schools/${school.id}/instructors`,
      );
      setItems(rows);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    api<InstructorItem[]>(`/schools/${school.id}/instructors`)
      .then((rows) => alive && setItems(rows))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school]);

  if (!school) return null;

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !selected) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const splitCsv = (key: string) =>
      String(fd.get(key) || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    try {
      await api(
        `/schools/${school.id}/instructors/${selected.id}`,
        {
          display_name: String(fd.get("display_name") || "") || undefined,
          phone: String(fd.get("phone") || "") || null,
          engagement_status: String(fd.get("engagement_status") || "active"),
          vehicle_categories: splitCsv("vehicle_categories"),
          working_days: splitCsv("working_days"),
          preferred_shifts: splitCsv("preferred_shifts"),
          service_areas: splitCsv("service_areas"),
          licence_number: String(fd.get("licence_number") || "") || null,
          notes: String(fd.get("notes") || "") || null,
        },
        "PATCH",
      );
      setSelected(null);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-6">
      <div>
        <h1>Instructors</h1>
        <p className="text-sm text-muted mt-1">
          Operational profiles, teaching categories, and shift availability
          inputs for {school.name}.
        </p>
      </div>

      {error && <p role="alert">{error}</p>}

      <section className="panel">
        {items === null ? (
          <p className="text-sm text-muted">Loading instructors…</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">No active instructors found.</p>
        ) : (
          items.map((inst) => (
            <div key={inst.id} className="row first:border-t-0 first:mt-0">
              <div className="flex-1 min-w-44">
                <div className="flex items-center gap-2">
                  <strong>{inst.name}</strong>
                  <span
                    className={
                      inst.engagement_status === "active"
                        ? "badge"
                        : "badge off"
                    }
                  >
                    {inst.engagement_status.replace("_", " ")}
                  </span>
                </div>
                <p className="text-sm text-muted">
                  {inst.email}
                  {inst.phone ? ` · ${inst.phone}` : ""}
                </p>
                <p className="text-xs text-[var(--faint-foreground)] mt-1">
                  Categories:{" "}
                  {inst.vehicle_categories.length
                    ? inst.vehicle_categories.join(", ")
                    : "Not set"}{" "}
                  · Shifts:{" "}
                  {inst.preferred_shifts.length
                    ? inst.preferred_shifts.join(", ")
                    : "Not set"}
                </p>
              </div>
              {(canManage || inst.id === school.member) && (
                <button
                  type="button"
                  className="action min-h-10 px-3"
                  onClick={() => setSelected(inst)}
                >
                  Edit profile
                </button>
              )}
            </div>
          ))
        )}
      </section>

      <Drawer
        open={Boolean(selected)}
        title={selected?.name || "Instructor profile"}
        description="Update availability, vehicle categories, and operational notes."
        onClose={() => setSelected(null)}
      >
        {selected && (
          <form onSubmit={save} className="grid gap-4">
            <label>
              Display name
              <input
                required
                name="display_name"
                defaultValue={selected.name}
              />
            </label>
            <label>
              Phone
              <input name="phone" defaultValue={selected.phone || ""} />
            </label>
            <label>
              Engagement status
              <select
                name="engagement_status"
                defaultValue={selected.engagement_status}
              >
                <option value="active">Active</option>
                <option value="on_leave">On leave</option>
                <option value="inactive">Inactive</option>
              </select>
            </label>
            <label>
              Vehicle categories (comma-separated)
              <input
                name="vehicle_categories"
                defaultValue={selected.vehicle_categories.join(", ")}
                placeholder="two_wheeler, lmv"
              />
            </label>
            <label>
              Working days (comma-separated)
              <input
                name="working_days"
                defaultValue={selected.working_days.join(", ")}
                placeholder="mon, tue, wed, thu, fri, sat"
              />
            </label>
            <label>
              Preferred shifts (comma-separated)
              <input
                name="preferred_shifts"
                defaultValue={selected.preferred_shifts.join(", ")}
                placeholder="morning, evening"
              />
            </label>
            <label>
              Service areas (comma-separated)
              <input
                name="service_areas"
                defaultValue={selected.service_areas.join(", ")}
                placeholder="Kakkanad, Edappally"
              />
            </label>
            <label>
              Driving licence reference
              <input
                name="licence_number"
                defaultValue={selected.licence_number || ""}
              />
            </label>
            <label>
              Notes
              <input name="notes" defaultValue={selected.notes || ""} />
            </label>
            <button type="submit" disabled={busy} className="btn">
              Save profile
            </button>
          </form>
        )}
      </Drawer>
    </div>
  );
}
