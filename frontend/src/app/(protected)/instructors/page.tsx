"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import {
  formatGenderLabel,
  INSTRUCTOR_GENDER_OPTIONS,
  TRAINING_CATEGORY_OPTIONS,
} from "../../../lib/preferences";
import { useServerTable } from "../../../lib/useServerTable";

type InstructorItem = {
  id: string;
  name: string;
  phone: string | null;
  email: string;
  engagement_status: "active" | "on_leave" | "inactive";
  gender: string;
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
    initialFilters: { status: "all", category: "all", gender: "all" },
  });

  if (!school) return null;

  return (
    <div className="grid gap-6">
      <div>
        <h1>Instructors</h1>
        <p className="text-sm text-muted mt-1">
          Operational profiles, teaching categories, and shift availability
          inputs for {school.name}.
        </p>
      </div>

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
              <option value="all">All active members</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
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
              {TRAINING_CATEGORY_OPTIONS.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
            <select
              aria-label="Gender filter"
              value={table.filters.gender ?? "all"}
              onChange={(e) => table.setFilter("gender", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All genders</option>
              {INSTRUCTOR_GENDER_OPTIONS.map((g) => (
                <option key={g.value} value={g.value}>
                  {g.label}
                </option>
              ))}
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
            key: "gender",
            header: "Gender",
            cell: (r) => (
              <span className="text-xs">{formatGenderLabel(r.gender)}</span>
            ),
          },
          {
            key: "categories",
            header: "Vehicle categories",
            cell: (r) =>
              r.vehicle_categories.length ? (
                <div className="flex flex-wrap gap-1">
                  {r.vehicle_categories.map((cat) => (
                    <span
                      key={cat}
                      className="rounded-full border border-border bg-[var(--card-elevated)] px-2 py-0.5 text-xs"
                    >
                      {TRAINING_CATEGORY_OPTIONS.find((o) => o.value === cat)?.label || cat}
                    </span>
                  ))}
                </div>
              ) : (
                <span className="text-muted text-xs">Not set</span>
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
            cell: (r) => (
              <div onClick={(e) => e.stopPropagation()}>
                <Link href={`/instructors/${r.id}`} className="btn-secondary text-xs">
                  Workspace
                </Link>
              </div>
            ),
          },
        ]}
      />
    </div>
  );
}
