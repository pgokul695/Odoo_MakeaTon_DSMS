"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { LearnerSummary, api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type EnrollmentRow = {
  id: string;
  enrollment_code: string;
  learner_id: string;
  learner_name: string;
  course_name: string;
  agreed_price_paise: number;
  status: string;
  updated: string;
};

type EnrollmentDetail = {
  id: string;
  enrollment_code: string;
  learner_id: string;
  course_snapshot: {
    name: string;
    code: string;
    version: number;
    practical_lesson_count: number;
    lesson_duration_minutes: number;
    included_services: string[];
  };
  agreed_price_paise: number;
  status: string;
  pickup_required: boolean;
  pickup_address: string | null;
  agreement: {
    id: string;
    agreement_version: string;
    signature_name: string;
    accepted_at: string;
  } | null;
  status_history: Array<{
    id: string;
    from_status: string | null;
    to_status: string;
    note: string | null;
    created: string;
  }>;
};

type CourseOpt = { id: string; name: string; base_price_paise: number };

function formatInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function EnrollmentsPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const table = useServerTable<EnrollmentRow>({
    endpoint: school ? `/schools/${school.id}/enrollments/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "created",
    defaultSortDir: "desc",
    initialFilters: { status: "all" },
  });
  const [detail, setDetail] = useState<EnrollmentDetail | null>(null);
  const [learners, setLearners] = useState<LearnerSummary[]>([]);
  const [courses, setCourses] = useState<CourseOpt[]>([]);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canApprove = school?.permissions.includes("enrollments.approve");
  const selectedParam = searchParams.get("selected");

  const openDetail = useCallback(
    async (id: string) => {
      if (!school) return;
      try {
        const res = await api<EnrollmentDetail>(
          `/schools/${school.id}/enrollments/${id}`,
        );
        setDetail(res);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [school],
  );

  useEffect(() => {
    if (!school) return;
    let alive = true;
    Promise.all([
      api<{ items: LearnerSummary[] }>(`/schools/${school.id}/learners/paged?page=1&page_size=50`),
      api<{ items: CourseOpt[] }>(`/schools/${school.id}/courses/paged?page=1&page_size=50`),
    ])
      .then(([lRes, cRes]) => {
        if (!alive) return;
        setLearners(lRes.items);
        setCourses(cRes.items);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school]);

  useEffect(() => {
    if (selectedParam && school) {
      api<EnrollmentDetail>(`/schools/${school.id}/enrollments/${selectedParam}`)
        .then((res) => setDetail(res))
        .catch(() => {});
    }
  }, [selectedParam, school]);

  if (!school) return null;

  async function createEnrollment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      const res = await api<{ id: string }>(`/schools/${school.id}/enrollments`, {
        learner_id: String(fd.get("learner_id")),
        course_id: String(fd.get("course_id")),
        pickup_required: fd.get("pickup_required") === "on",
        pickup_address: String(fd.get("pickup_address") || "") || null,
      });
      setCreating(false);
      table.refresh();
      await openDetail(res.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function acceptAgreement(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      const tpl = await api<{ agreement_version: string }>(
        `/schools/${school.id}/enrollments/agreement-template`,
      );
      await api(`/schools/${school.id}/enrollments/${detail.id}/agreement`, {
        signature_name: String(fd.get("signature_name") || "").trim(),
        accepted_terms: fd.get("accepted_terms") === "on",
        agreement_version: tpl.agreement_version,
        signer_relationship: "self",
        acknowledgement_method: school.roles.some((r) =>
          ["owner", "admin", "office"].includes(r),
        )
          ? "in_person_recorded"
          : "learner_electronic",
      });
      await openDetail(detail.id);
      table.refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function transition(status: string) {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/enrollments/${detail.id}`,
        { status },
        "PATCH",
      );
      await openDetail(detail.id);
      table.refresh();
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
          <h1>Enrollments</h1>
          <p className="text-sm text-muted mt-1">
            Course enrollments, electronic consent acknowledgements, and
            approvals.
          </p>
        </div>
        <Link href="/enrollments/new" className="btn-primary inline-flex items-center gap-1.5">
          <Plus size={17} aria-hidden />
          New enrollment
        </Link>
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
        searchPlaceholder="Search learner or enrollment code…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        onRowClick={(r) => router.push(`/enrollments/${r.id}`)}
        filters={
          <select
            aria-label="Enrollment status"
            value={table.filters.status ?? "all"}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className="w-auto min-h-10 text-sm"
          >
            <option value="all">All statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="PENDING_APPROVAL">Pending approval</option>
            <option value="COMPLETED">Completed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
        }
        columns={[
          {
            key: "learner",
            header: "Learner",
            sortKey: "learner",
            hideable: false,
            cell: (r) => (
              <div>
                <div className="font-medium">{r.learner_name}</div>
                <div className="text-xs text-muted">{r.enrollment_code}</div>
              </div>
            ),
          },
          {
            key: "course",
            header: "Course",
            cell: (r) => r.course_name || "—",
          },
          {
            key: "fee",
            header: "Agreed fee",
            sortKey: "agreed_price",
            cell: (r) => formatInr(r.agreed_price_paise),
          },
          {
            key: "status",
            header: "Status",
            sortKey: "status",
            cell: (r) => <StatusBadge status={r.status} />,
          },
        ]}
      />

      <Drawer
        open={creating}
        title="New enrollment draft"
        description="Select a learner and course to lock the agreed pricing snapshot."
        onClose={() => setCreating(false)}
      >
        <form onSubmit={createEnrollment} className="grid gap-4">
          <label>
            Learner
            <select required name="learner_id">
              {learners.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Course
            <select required name="course_id">
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({formatInr(c.base_price_paise)})
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              name="pickup_required"
              className="size-4 min-h-0 w-4 mt-0"
            />
            Home pick-up requested
          </label>
          <label>
            Pick-up address (optional)
            <input name="pickup_address" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Create draft
          </button>
        </form>
      </Drawer>

      <Drawer
        open={Boolean(detail)}
        title={detail ? detail.enrollment_code : "Enrollment"}
        description={
          detail
            ? `${detail.course_snapshot.name} · ${formatInr(detail.agreed_price_paise)}`
            : ""
        }
        onClose={() => setDetail(null)}
      >
        {detail && (
          <div className="grid gap-5">
            <div className="rounded-xl border border-border bg-[var(--card-elevated)] p-3.5 text-sm grid gap-1">
              <div className="flex items-center justify-between">
                <strong>{detail.course_snapshot.name}</strong>
                <span className="badge">
                  {detail.status.replaceAll("_", " ")}
                </span>
              </div>
              <p className="text-xs text-muted">
                {detail.course_snapshot.practical_lesson_count} lessons ×{" "}
                {detail.course_snapshot.lesson_duration_minutes} mins · Agreed
                fee: {formatInr(detail.agreed_price_paise)} (billing deferred to
                Finance phase)
              </p>
            </div>

            <div className="border-t border-border pt-4 grid gap-3">
              <h3 className="text-sm font-semibold">
                Enrollment agreement (internal electronic acknowledgement)
              </h3>
              {detail.agreement ? (
                <div className="flex items-start gap-2 rounded-xl border border-border p-3 text-xs">
                  <CheckCircle2
                    size={16}
                    className="text-[var(--accent-2)] shrink-0 mt-0.5"
                  />
                  <div>
                    <strong>
                      Acknowledged by {detail.agreement.signature_name}
                    </strong>
                    <div className="text-muted">
                      Version {detail.agreement.agreement_version} ·{" "}
                      {new Date(detail.agreement.accepted_at).toLocaleString(
                        "en-IN",
                        { timeZone: school.timezone },
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                <form onSubmit={acceptAgreement} className="grid gap-3">
                  <label>
                    Typed full name (acknowledgement)
                    <input
                      required
                      name="signature_name"
                      placeholder="Learner or guardian full name"
                    />
                  </label>
                  <label className="flex items-center gap-2 text-xs font-medium">
                    <input
                      required
                      type="checkbox"
                      name="accepted_terms"
                      className="size-4 min-h-0 w-4 mt-0"
                    />
                    I acknowledge the course terms, lesson count, and agreed fee.
                  </label>
                  <button type="submit" disabled={busy} className="btn">
                    Record acknowledgement
                  </button>
                </form>
              )}
            </div>

            {canApprove && (
              <div className="border-t border-border pt-4 flex flex-wrap gap-2">
                {detail.status === "PENDING_APPROVAL" && (
                  <button
                    type="button"
                    disabled={busy}
                    className="btn"
                    onClick={() => transition("ACTIVE")}
                  >
                    Approve & activate
                  </button>
                )}
                {detail.status === "ACTIVE" && (
                  <button
                    type="button"
                    disabled={busy}
                    className="action px-3 min-h-10"
                    onClick={() => transition("SUSPENDED")}
                  >
                    Suspend
                  </button>
                )}
                {!["COMPLETED", "CANCELLED"].includes(detail.status) && (
                  <button
                    type="button"
                    disabled={busy}
                    className="action px-3 min-h-10 text-[var(--error)]"
                    onClick={() => transition("CANCELLED")}
                  >
                    Cancel enrollment
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
