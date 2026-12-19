"use client";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ExternalLink, RefreshCw } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable, type DataColumn } from "../../../components/ui/DataTable";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type TransportRecord = {
  id: string;
  record_type: string;
  external_key: string;
  learner_id: string | null;
  source_type: string;
  source_provider: string;
  synthetic: boolean;
  normalized_data: Record<string, unknown>;
  last_synced_at: string;
  review_status: string;
};

type HealthStatus = {
  available: boolean;
  source_type: string;
  provider: string;
  synthetic: boolean;
  error?: string;
};

const PORTAL_LINKS = [
  { label: "Parivahan Sewa", href: "https://parivahan.gov.in/" },
  { label: "SARATHI DL Services", href: "https://sarathi.parivahan.gov.in/" },
  { label: "eChallan Portal", href: "https://echallan.parivahan.gov.in/" },
  { label: "DigiLocker", href: "https://www.digilocker.gov.in/" },
];

export default function TransportPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [tab, setTab] = useState<"vahan" | "sarathi" | "echallan">("vahan");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const allowed = school?.permissions.includes("transport.read");

  const table = useServerTable<TransportRecord>({
    schoolId: allowed ? school?.id : undefined,
    endpoint: school && allowed ? `/schools/${school.id}/transport/records/paged` : "",
    defaultSortBy: "last_synced_at",
    defaultSortDir: "desc",
    defaultPageSize: 25,
    initialFilters: { record_type: "", review_status: "" },
  });

  const loadRecords = useCallback(async () => {
    if (!school || !allowed) return;
    try {
      const h = await api<HealthStatus>(`/schools/${school.id}/transport/health`);
      setHealth(h);
      table.refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, allowed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    api<HealthStatus>(`/schools/${school.id}/transport/health`)
      .then((h) => {
        if (!alive) return;
        setHealth(h);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, allowed]);

  if (!school) return null;
  if (!allowed) {
    return (
      <div className="panel">
        <h1>Transport & MoRTH</h1>
        <p role="alert" className="mt-4">
          Transport integration access requires staff authorization.
        </p>
      </div>
    );
  }

  async function lookupVehicle(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    const reg = String(new FormData(e.currentTarget).get("reg") || "");
    try {
      const res = await api<{ outcome: string }>(
        `/schools/${school.id}/transport/vahan/lookup`,
        { registration_number: reg },
      );
      setNotice(`VAHAN lookup ${res.outcome.toLowerCase()} (synthetic mock data).`);
      await loadRecords();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function lookupSarathi(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    const fd = new FormData(e.currentTarget);
    const kind = String(fd.get("kind") || "dl");
    try {
      const res = await api<{ outcome: string }>(
        `/schools/${school.id}/transport/sarathi/${kind}-lookup`,
        {
          licence_number: String(fd.get("licence_number") || ""),
          date_of_birth: String(fd.get("dob") || ""),
        },
      );
      setNotice(`SARATHI lookup ${res.outcome.toLowerCase()} (synthetic mock data).`);
      await loadRecords();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function syncChallans(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    const reg = String(new FormData(e.currentTarget).get("reg") || "");
    try {
      const res = await api<{ count: number }>(
        `/schools/${school.id}/transport/echallan/sync`,
        { registration_number: reg },
      );
      setNotice(`Synced ${res.count} synthetic challan record(s).`);
      await loadRecords();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reviewRecord(id: string, status: "ACCEPTED" | "REJECTED") {
    if (!school) return;
    setBusy(true);
    try {
      await api(`/schools/${school.id}/transport/records/${id}/review`, {
        status,
        apply_to_learner: true,
      });
      await loadRecords();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1>Transport & MoRTH integration</h1>
            <span className="badge off">
              Synthetic Mock Mode · Not Official Verification
            </span>
          </div>
          <p className="text-sm text-muted mt-1">
            Staging interface for VAHAN, SARATHI, and eChallan lookups via the
            local synthetic MoRTH service.
          </p>
        </div>
        {health && (
          <span className={health.available ? "badge" : "badge off"}>
            {health.available
              ? `Connected (${health.provider})`
              : `Unavailable (${health.error || "offline"})`}
          </span>
        )}
      </div>

      <div className="flex items-start gap-2.5 rounded-xl border border-[var(--warning)]/40 bg-[var(--card)] px-4 py-3 text-xs">
        <AlertTriangle size={16} className="text-[var(--warning)] shrink-0 mt-0.5" />
        <div>
          <strong>Simulation notice:</strong> All responses below come from the
          synthetic demonstration service (`MOCK_MORTH`). Official Parivahan /
          NAPIX access requires government authorization. Use official portals
          below for real statutory actions:
          <div className="flex flex-wrap gap-3 mt-1.5">
            {PORTAL_LINKS.map((p) => (
              <a
                key={p.href}
                href={p.href}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-semibold"
              >
                {p.label}
                <ExternalLink size={12} aria-hidden />
              </a>
            ))}
          </div>
        </div>
      </div>

      <div className="flex gap-2 border-b border-border">
        {(
          [
            ["vahan", "VAHAN Vehicle"],
            ["sarathi", "SARATHI Licence"],
            ["echallan", "eChallan Sync"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={
              "px-4 py-2 text-sm font-semibold border-b-2 -mb-px " +
              (tab === k
                ? "border-primary text-primary"
                : "border-transparent text-muted")
            }
          >
            {label}
          </button>
        ))}
      </div>

      {error && <p role="alert">{error}</p>}
      {notice && <p className="notice">{notice}</p>}

      {tab === "vahan" && (
        <form onSubmit={lookupVehicle} className="panel flex flex-wrap gap-3 items-end">
          <label className="flex-1 min-w-48">
            Synthetic registration number
            <input required name="reg" defaultValue="ZZ00XX0001" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            <RefreshCw size={16} aria-hidden />
            Lookup vehicle
          </button>
        </form>
      )}

      {tab === "sarathi" && (
        <form onSubmit={lookupSarathi} className="panel flex flex-wrap gap-3 items-end">
          <label>
            Type
            <select name="kind" defaultValue="dl">
              <option value="dl">Driving licence (DL)</option>
              <option value="ll">Learner licence (LL)</option>
            </select>
          </label>
          <label className="flex-1 min-w-44">
            Synthetic licence number
            <input required name="licence_number" defaultValue="SYN-DL-2022-0001" />
          </label>
          <label>
            Date of birth
            <input required name="dob" defaultValue="1998-05-14" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Lookup licence
          </button>
        </form>
      )}

      {tab === "echallan" && (
        <form onSubmit={syncChallans} className="panel flex flex-wrap gap-3 items-end">
          <label className="flex-1 min-w-48">
            Synthetic registration number
            <input required name="reg" defaultValue="ZZ00XX0002" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Sync challans
          </button>
        </form>
      )}

      <section className="grid gap-3">
        <h2 className="text-base font-semibold">Imported & reconciled records</h2>
        <DataTable<TransportRecord>
          rows={table.rows}
          rowKey={(rec) => rec.id}
          columns={[
            {
              key: "external_key",
              header: "Key / Type",
              sortKey: "external_key",
              cell: (rec) => (
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{rec.external_key}</span>
                    <span className="badge off">{rec.record_type.replaceAll("_", " ")}</span>
                    {rec.synthetic && <span className="badge off">Synthetic</span>}
                  </div>
                  <div className="text-xs text-muted mt-0.5">
                    Source: {rec.source_type}
                  </div>
                </div>
              ),
            },
            {
              key: "review_status",
              header: "Review status",
              sortKey: "review_status",
              cell: (rec) => <StatusBadge status={rec.review_status} />,
            },
            {
              key: "last_synced_at",
              header: "Synced",
              sortKey: "last_synced_at",
              cell: (rec) => (
                <span className="text-xs text-muted">
                  {new Date(rec.last_synced_at).toLocaleString("en-IN", { timeZone: school.timezone })}
                </span>
              ),
            },
            {
              key: "actions",
              header: "Actions",
              cell: (rec) =>
                rec.review_status === "PENDING_REVIEW" ? (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      className="btn-secondary text-xs"
                      onClick={() => reviewRecord(rec.id, "ACCEPTED")}
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      className="btn-secondary text-xs text-[var(--error)]"
                      onClick={() => reviewRecord(rec.id, "REJECTED")}
                    >
                      Reject
                    </button>
                  </div>
                ) : null,
            },
          ] satisfies DataColumn<TransportRecord>[]}
          total={table.total}
          page={table.page}
          pageSize={table.pageSize}
          loading={table.loading}
          error={table.error}
          search={table.searchInput}
          onSearchChange={table.setSearchInput}
          searchPlaceholder="Search registration, DL, or challan key..."
          sortBy={table.sortBy}
          sortDir={table.sortDir}
          onSort={table.toggleSort}
          onPageChange={table.setPage}
          onPageSizeChange={table.setPageSize}
          onRefresh={table.refresh}
          emptyTitle="No transport records imported yet. Run a lookup above."
          filters={
            <>
              <select
                value={table.filters.record_type || ""}
                onChange={(e) => table.setFilter("record_type", e.target.value)}
                className="w-auto"
                aria-label="Filter by record type"
              >
                <option value="">All types</option>
                <option value="vahan_vehicle">VAHAN vehicle</option>
                <option value="sarathi_licence">SARATHI licence</option>
                <option value="echallan">eChallan</option>
              </select>
              <select
                value={table.filters.review_status || ""}
                onChange={(e) => table.setFilter("review_status", e.target.value)}
                className="w-auto"
                aria-label="Filter by review status"
              >
                <option value="">All statuses</option>
                <option value="PENDING_REVIEW">Pending review</option>
                <option value="ACCEPTED">Accepted</option>
                <option value="REJECTED">Rejected</option>
              </select>
            </>
          }
        />
      </section>
    </div>
  );
}
