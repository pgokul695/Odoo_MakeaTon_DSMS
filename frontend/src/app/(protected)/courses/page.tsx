"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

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
  const canManage = school?.permissions.includes("courses.manage");
  const table = useServerTable<Course>({
    endpoint: school
      ? `/schools/${school.id}/courses/paged?include_inactive=${canManage ? "true" : "false"}`
      : null,
    schoolId: school?.id,
    defaultSortBy: "price",
    defaultSortDir: "asc",
    initialFilters: { category: "all" },
  });
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Course | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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
      table.refresh();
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
      table.refresh();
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
        searchPlaceholder="Search course name or code…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        filters={
          <select
            aria-label="Vehicle category"
            value={table.filters.category ?? "all"}
            onChange={(e) => table.setFilter("category", e.target.value)}
            className="w-auto min-h-10 text-sm"
          >
            <option value="all">All categories</option>
            <option value="car">Car</option>
            <option value="two_wheeler">Two-wheeler</option>
            <option value="refresher">Refresher</option>
          </select>
        }
        columns={[
          {
            key: "name",
            header: "Course",
            sortKey: "name",
            hideable: false,
            cell: (r) => (
              <div>
                <div className="font-medium">{r.name}</div>
                <div className="text-xs text-muted">{r.code} · v{r.version}</div>
              </div>
            ),
          },
          {
            key: "category",
            header: "Category",
            cell: (r) => r.vehicle_category.replace("_", " "),
          },
          {
            key: "lessons",
            header: "Lessons",
            sortKey: "lessons",
            cell: (r) => `${r.practical_lesson_count} × ${r.lesson_duration_minutes}m`,
          },
          {
            key: "price",
            header: "Fee",
            sortKey: "price",
            cell: (r) => (
              <span className="font-semibold">
                {formatInr(r.base_price_paise)}
                {r.pricing_model === "per_lesson" ? " / lesson" : ""}
              </span>
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: (r) => <StatusBadge status={r.active ? "ACTIVE" : "INACTIVE"} />,
          },
          {
            key: "actions",
            header: "",
            hideable: false,
            cell: (r) =>
              canManage ? (
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => setEditing(r)}
                >
                  Edit
                </button>
              ) : null,
          },
        ]}
      />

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
