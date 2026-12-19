"use client";
import { useCallback, useEffect, useState } from "react";
import { BadgeCheck, FileCheck2 } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type JourneyItem = {
  id: string;
  learner_id: string;
  learner_name: string | null;
  vehicle_category: string;
  journey_type: string;
  stage: string;
  ll_number: string | null;
  ll_issue_date: string | null;
  ll_expiry_date: string | null;
  dl_earliest_eligible_date: string | null;
  ll_expiring_soon: boolean;
  ll_expired: boolean;
  dl_eligible_now: boolean;
  synthetic: boolean;
};

export default function LicencesPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const canManage = school?.permissions.includes("licences.manage");
  const table = useServerTable<JourneyItem>({
    endpoint: school ? `/schools/${school.id}/licence-journeys/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "updated",
    defaultSortDir: "desc",
    initialFilters: { stage: "all", expiring_only: "all" },
  });
  const [analytics, setAnalytics] = useState<{
    total_journeys: number;
    expiring_ll_count: number;
    first_attempt_pass_rate_pct: number | null;
  } | null>(null);
  const [selected, setSelected] = useState<JourneyItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    table.refresh();
    try {
      const an = await api<typeof analytics>(`/schools/${school.id}/licences/analytics`);
      setAnalytics(an);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, table]);

  useEffect(() => {
    if (!school) return;
    api<typeof analytics>(`/schools/${school.id}/licences/analytics`)
      .then(setAnalytics)
      .catch(() => {});
  }, [school]);

  if (!school) return null;

  async function issueCertificate(learnerId: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ id: string; certificate_number: string }>(
        `/schools/${school.id}/certificates`,
        { learner_id: learnerId, certificate_type: "school_completion" },
      );
      setFeedback(`Issued school training certificate ${res.certificate_number}.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function recordTestOutcome(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !selected) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/driving-tests`, {
        journey_id: selected.id,
        test_date: String(fd.get("test_date") || new Date().toISOString().slice(0, 10)),
        outcome: String(fd.get("outcome") || "PASSED"),
        observations: String(fd.get("observations") || "") || null,
        recommended_extra_lessons: Number(fd.get("extra_lessons") || 0),
      });
      setFeedback("Driving test outcome recorded.");
      setSelected(null);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <BadgeCheck size={22} /> Licence Journeys & RTO Coordination
        </h1>
        <p className="text-sm text-muted mt-0.5">
          Learner licence validity, 30-day DL eligibility tracking, test-day vehicles, and school training certificates.
        </p>
      </div>

      {error && <div className="panel border-danger/40 text-danger text-sm">{error}</div>}
      {feedback && <div className="panel text-sm border-[var(--primary)]/40">{feedback}</div>}

      {analytics && (
        <div className="grid grid-cols-3 gap-3">
          <div className="panel py-3"><div className="text-xs text-muted">Active journeys</div><div className="text-xl font-semibold">{analytics.total_journeys}</div></div>
          <div className="panel py-3"><div className="text-xs text-muted">Expiring LL (&le;30d)</div><div className="text-xl font-semibold">{analytics.expiring_ll_count}</div></div>
          <div className="panel py-3"><div className="text-xs text-muted">1st-attempt pass rate</div><div className="text-xl font-semibold">{analytics.first_attempt_pass_rate_pct !== null ? `${analytics.first_attempt_pass_rate_pct}%` : "—"}</div></div>
        </div>
      )}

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
        searchPlaceholder="Search LL number, application, or stage…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        onRowClick={(r) => setSelected(r)}
        filters={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Stage filter"
              value={table.filters.stage ?? "all"}
              onChange={(e) => table.setFilter("stage", e.target.value)}
              className="w-auto min-h-10 text-sm"
            >
              <option value="all">All stages</option>
              <option value="DOCUMENTS_PENDING">Documents pending</option>
              <option value="LL_APPLIED">LL applied</option>
              <option value="LL_ISSUED">LL issued</option>
              <option value="DL_APPLIED">DL applied</option>
              <option value="DL_TEST_SCHEDULED">DL test scheduled</option>
              <option value="DL_PASSED">DL passed</option>
              <option value="DL_FAILED">DL failed</option>
              <option value="DL_ISSUED">DL issued</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                checked={table.filters.expiring_only === "true"}
                onChange={(e) =>
                  table.setFilter("expiring_only", e.target.checked ? "true" : "all")
                }
              />
              Expiring LL (&le;30d)
            </label>
          </div>
        }
        columns={[
          {
            key: "learner",
            header: "Learner",
            hideable: false,
            cell: (r) => <span className="font-medium">{r.learner_name || r.learner_id}</span>,
          },
          {
            key: "category",
            header: "Category",
            cell: (r) => r.vehicle_category.replaceAll("_", " "),
          },
          {
            key: "stage",
            header: "Stage",
            sortKey: "stage",
            cell: (r) => <StatusBadge status={r.stage} />,
          },
          {
            key: "ll",
            header: "LL Number / Expiry",
            sortKey: "ll_expiry",
            cell: (r) => (
              <div className="text-xs">
                <div>{r.ll_number || "Not issued"}</div>
                <div className="text-muted">
                  {r.ll_expiry_date || "—"}
                  {r.ll_expired ? " (Expired)" : r.ll_expiring_soon ? " (Expiring soon)" : ""}
                </div>
              </div>
            ),
          },
          {
            key: "eligible",
            header: "DL Eligible From",
            cell: (r) => <span className="text-xs">{r.dl_earliest_eligible_date || "—"}</span>,
          },
        ]}
      />

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? `${selected.learner_name || "Learner"} · Licence Journey` : "Journey"}
      >
        {selected && (
          <div className="grid gap-4 text-sm">
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div><span className="text-muted">Stage</span><p className="font-medium">{selected.stage.replaceAll("_", " ")}</p></div>
              <div><span className="text-muted">LL Number</span><p>{selected.ll_number || "—"}</p></div>
              <div><span className="text-muted">LL Expiry</span><p>{selected.ll_expiry_date || "—"}</p></div>
              <div><span className="text-muted">DL Earliest Eligible</span><p>{selected.dl_earliest_eligible_date || "—"}</p></div>
            </div>
            {canManage && (
              <>
                <button
                  type="button"
                  className="btn-secondary text-xs w-fit inline-flex items-center gap-1.5"
                  disabled={busy}
                  onClick={() => void issueCertificate(selected.learner_id)}
                >
                  <FileCheck2 size={14} /> Issue school completion certificate
                </button>
                <form onSubmit={recordTestOutcome} className="grid gap-2 border-t border-[var(--border)] pt-3">
                  <h3 className="text-xs font-semibold uppercase text-muted">Record driving test outcome</h3>
                  <div className="grid grid-cols-2 gap-2">
                    <input name="test_date" type="date" defaultValue={new Date().toISOString().slice(0, 10)} required />
                    <select name="outcome" defaultValue="PASSED">
                      <option value="PASSED">Passed</option>
                      <option value="FAILED">Failed</option>
                      <option value="ABSENT">Absent</option>
                    </select>
                  </div>
                  <input name="observations" placeholder="Test observations..." />
                  <input name="extra_lessons" type="number" min={0} defaultValue={0} placeholder="Recommended extra lessons if failed" />
                  <button type="submit" className="btn-primary text-xs" disabled={busy}>
                    Save outcome
                  </button>
                </form>
              </>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
