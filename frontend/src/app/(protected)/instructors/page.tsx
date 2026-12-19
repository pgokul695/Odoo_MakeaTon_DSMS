"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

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
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const table = useServerTable<InstructorItem>({
    endpoint: school ? `/schools/${school.id}/instructors/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "name",
    defaultSortDir: "asc",
    initialFilters: { status: "all", category: "all" },
  });
  const [selected, setSelected] = useState<InstructorItem | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canManage = school?.permissions.includes("instructors.manage");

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
      table.refresh();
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
        searchPlaceholder="Search instructor name or email…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        onRowClick={(r) => router.push(`/instructors/${r.id}`)}
        filters={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Status filter"
              value={table.filters.status ?? "all"}
              onChange={(e) => table.setFilter("status", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="on_leave">On leave</option>
              <option value="inactive">Inactive</option>
            </select>
            <select
              aria-label="Category filter"
              value={table.filters.category ?? "all"}
              onChange={(e) => table.setFilter("category", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All categories</option>
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
            </select>
          </div>
        }
        columns={[
          {
            key: "name",
            header: "Instructor",
            sortKey: "name",
            hideable: false,
            cell: (r) => (
              <div>
                <div className="font-medium">{r.name}</div>
                <div className="text-xs text-muted">{r.email}</div>
              </div>
            ),
          },
          {
            key: "categories",
            header: "Vehicle categories",
            cell: (r) =>
              r.vehicle_categories.length ? (
                r.vehicle_categories.join(", ")
              ) : (
                <span className="text-muted">Not set</span>
              ),
          },
          {
            key: "status",
            header: "Status",
            sortKey: "status",
            cell: (r) => <StatusBadge status={r.engagement_status.toUpperCase()} />,
          },
          {
            key: "actions",
            header: "",
            hideable: false,
            cell: (r) =>
              canManage || r.id === school.member ? (
                <div className="flex gap-1.5" onClick={(e) => e.stopPropagation()}>
                  <Link href={`/instructors/${r.id}`} className="btn-secondary text-xs">
                    Workspace
                  </Link>
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    onClick={() => setSelected(r)}
                  >
                    Quick edit
                  </button>
                </div>
              ) : null,
          },
        ]}
      />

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
                defaultValue={(selected.vehicle_categories ?? []).join(", ")}
                placeholder="two_wheeler, lmv"
              />
            </label>
            <label>
              Working days (comma-separated)
              <input
                name="working_days"
                defaultValue={(selected.working_days ?? []).join(", ")}
                placeholder="mon, tue, wed, thu, fri, sat"
              />
            </label>
            <label>
              Preferred shifts (comma-separated)
              <input
                name="preferred_shifts"
                defaultValue={(selected.preferred_shifts ?? []).join(", ")}
                placeholder="morning, evening"
              />
            </label>
            <label>
              Service areas (comma-separated)
              <input
                name="service_areas"
                defaultValue={(selected.service_areas ?? []).join(", ")}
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
