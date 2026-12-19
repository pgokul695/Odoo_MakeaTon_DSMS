"use client";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CarFront, Plus, Search, ShieldAlert, Wrench } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { IndeterminateCheckbox, SortableHeader } from "../../../components/ui/DataTableControls";
import { api } from "../../../lib/api";

type Custodian = {
  id: string;
  member_id: string;
  name: string;
  role_type: string;
};

type VehicleRow = {
  id: string;
  fleet_code: string;
  registration_number: string;
  manufacturer: string;
  model: string;
  vehicle_category: string;
  fuel_type: string;
  transmission: string;
  dual_control: boolean;
  odometer_km: number;
  registration_valid_upto: string | null;
  insurance_valid_upto: string | null;
  puc_valid_upto: string | null;
  fitness_valid_upto: string | null;
  operational_status: string;
  compliance_status: string;
  source_type: string;
  synthetic: boolean;
  notes: string | null;
  custodians: Custodian[];
  active_restrictions_count: number;
};

type VehicleDetail = {
  vehicle: VehicleRow;
  inspections: Array<{
    id: string;
    odometer_km: number;
    overall_outcome: string;
    serious_defect: boolean;
    notes: string | null;
    created: string;
  }>;
  incidents: Array<{
    id: string;
    severity: string;
    vehicle_operational: boolean;
    description: string;
    status: string;
    assignment_reason: string | null;
    created: string;
  }>;
  restrictions: Array<{
    id: string;
    reason_code: string;
    reason: string;
    active: boolean;
    start_at: string;
    resolved_at: string | null;
  }>;
  maintenance: Array<{
    id: string;
    title: string;
    status: string;
    planned_date: string | null;
    estimated_cost_paise: number;
    requires_inspection: boolean;
  }>;
  expenses: Array<{
    id: string;
    category: string;
    amount_paise: number;
    odometer_km: number | null;
    occurred_at: string;
    notes: string | null;
  }>;
  challans: Array<{
    id: string;
    challan_number: string;
    offence_description: string;
    amount_paise: number;
    external_status: string;
    investigation_status: string;
    synthetic: boolean;
  }>;
};

function formatInr(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);
}

export default function FleetPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const perms = new Set(school?.permissions ?? []);
  const canManage = perms.has("fleet.manage");
  const canReport = perms.has("fleet.incidents.report");
  const canExpense = perms.has("fleet.expenses.manage");
  const canResolve = perms.has("fleet.restrictions.resolve");

  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [compliance, setCompliance] = useState("");
  const [sortBy, setSortBy] = useState<"fleet_code" | "registration_number" | "odometer_km" | "operational_status">("fleet_code");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<VehicleRow[]>([]);
  const [total, setTotal] = useState(0);
  const [groupCounts, setGroupCounts] = useState<Record<string, number>>({});
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");

  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [detail, setDetail] = useState<VehicleDetail | null>(null);
  const [detailTab, setDetailTab] = useState<"overview" | "inspections" | "incidents" | "expenses" | "challans">("overview");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!school) return;
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({
        q,
        category,
        status,
        compliance_status: compliance,
        sort_by: sortBy,
        sort_dir: sortDir,
        group_by: "operational_status",
        page: String(page),
        page_size: "25",
      });
      const res = await api<{
        items: VehicleRow[];
        total: number;
        group_counts: Record<string, number>;
      }>(`/schools/${school.id}/vehicles/paged?${qs.toString()}`);
      setItems(res.items);
      setTotal(res.total);
      setGroupCounts(res.group_counts || {});
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [school, q, category, status, compliance, sortBy, sortDir, page]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 150);
    return () => clearTimeout(t);
  }, [load]);

  async function openDetail(id: string) {
    if (!school) return;
    setError("");
    try {
      const res = await api<VehicleDetail>(`/schools/${school.id}/vehicles/${id}`);
      setDetail(res);
      setDetailTab("overview");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function handleBulkStatus(nextStatus: string) {
    if (!school || selectedIds.size === 0) return;
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      const res = await api<{ updated: string[]; failed: Array<{ id: string; reason: string }> }>(
        `/schools/${school.id}/vehicles/bulk/status`,
        { vehicle_ids: Array.from(selectedIds), operational_status: nextStatus },
      );
      setFeedback(
        `Updated ${res.updated.length} vehicle(s)` +
          (res.failed.length ? `; ${res.failed.length} skipped (${res.failed[0].reason})` : ""),
      );
      setSelectedIds(new Set());
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitAdd(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/vehicles`, {
        fleet_code: String(fd.get("fleet_code") || ""),
        registration_number: String(fd.get("registration_number") || ""),
        manufacturer: String(fd.get("manufacturer") || ""),
        model: String(fd.get("model") || ""),
        vehicle_category: String(fd.get("vehicle_category") || "car"),
        transmission: String(fd.get("transmission") || "manual"),
        dual_control: fd.get("dual_control") === "on",
        odometer_km: Number(fd.get("odometer_km") || 0),
        insurance_valid_upto: String(fd.get("insurance_valid_upto") || "") || null,
        puc_valid_upto: String(fd.get("puc_valid_upto") || "") || null,
      });
      setShowAdd(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitImport(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/vehicles/import-from-transport`, {
        registration_number: String(fd.get("registration_number") || ""),
        fleet_code: String(fd.get("fleet_code") || ""),
        vehicle_category: String(fd.get("vehicle_category") || "car"),
        dual_control: fd.get("dual_control") === "on",
        odometer_km: Number(fd.get("odometer_km") || 0),
      });
      setShowImport(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitInspection(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/vehicles/${detail.vehicle.id}/inspections`, {
        odometer_km: Number(fd.get("odometer_km") || detail.vehicle.odometer_km),
        overall_outcome: String(fd.get("overall_outcome") || "pass"),
        serious_defect: fd.get("serious_defect") === "on",
        checklist: [{ item: "Brakes & dual-control check", ok: fd.get("serious_defect") !== "on" }],
        notes: String(fd.get("notes") || "") || null,
      });
      await openDetail(detail.vehicle.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitIncident(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/vehicles/${detail.vehicle.id}/incidents`, {
        severity: String(fd.get("severity") || "high"),
        vehicle_operational: fd.get("vehicle_operational") === "on",
        description: String(fd.get("description") || ""),
      });
      await openDetail(detail.vehicle.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitExpense(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/vehicles/${detail.vehicle.id}/expenses`, {
        category: String(fd.get("category") || "fuel"),
        amount_paise: Math.round(Number(fd.get("amount_inr") || 0) * 100),
        odometer_km: Number(fd.get("odometer_km") || detail.vehicle.odometer_km) || null,
        notes: String(fd.get("notes") || "") || null,
      });
      await openDetail(detail.vehicle.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function resolveRestriction(rid: string) {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/restrictions/${rid}/resolve`, {});
      await openDetail(detail.vehicle.id);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function importChallans() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/challans/import-from-transport`, {
        registration_number: detail.vehicle.registration_number,
      });
      await openDetail(detail.vehicle.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;

  const allOnPageSelected = items.length > 0 && items.every((v) => selectedIds.has(v.id));
  const someOnPageSelected = items.some((v) => selectedIds.has(v.id));

  function toggleSort(col: typeof sortBy) {
    if (sortBy === col) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(col);
      setSortDir("asc");
    }
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight">Fleet</h1>
            <span className="badge">{total} vehicles</span>
            <span className="badge badge-success">{groupCounts.available || 0} available</span>
          </div>
          <p className="text-sm text-muted mt-0.5">
            School vehicles, compliance dates, custodianship, inspections, breakdowns, and challans.
          </p>
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="btn-secondary inline-flex items-center gap-1.5"
              onClick={() => setShowImport(true)}
            >
              <CarFront size={15} /> Import via MoRTH
            </button>
            <button
              type="button"
              className="btn-primary inline-flex items-center gap-1.5"
              onClick={() => setShowAdd(true)}
            >
              <Plus size={15} /> Add vehicle
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}
      {feedback && (
        <div className="panel text-sm border-[var(--primary)]/40">{feedback}</div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[220px]">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted pointer-events-none" />
          <input
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            placeholder="Search registration, fleet code, model..."
            style={{ paddingLeft: "2.25rem" }}
          />
        </div>
        <select value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All categories</option>
          <option value="car">Car</option>
          <option value="two_wheeler">Two-wheeler</option>
        </select>
        <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All statuses</option>
          <option value="available">Available</option>
          <option value="temporarily_unavailable">Temporarily unavailable</option>
          <option value="inspection_required">Inspection required</option>
          <option value="under_maintenance">Under maintenance</option>
          <option value="compliance_restricted">Compliance restricted</option>
          <option value="retired">Retired</option>
        </select>
        <select value={compliance} onChange={(e) => { setCompliance(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All compliance</option>
          <option value="compliant">Compliant</option>
          <option value="expiring_soon">Expiring soon</option>
          <option value="expired">Expired</option>
          <option value="incomplete">Incomplete</option>
        </select>
      </div>

      {canManage && selectedIds.size > 0 && (
        <div className="panel py-2.5 px-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-medium">{selectedIds.size} selected</span>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void handleBulkStatus("available")}>
              Mark available
            </button>
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void handleBulkStatus("under_maintenance")}>
              Mark maintenance
            </button>
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => setSelectedIds(new Set())}>
              Clear
            </button>
          </div>
        </div>
      )}

      <div className="panel p-0 overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
              <th className="p-3 w-9">
                <IndeterminateCheckbox
                  checked={allOnPageSelected}
                  indeterminate={someOnPageSelected}
                  label="Select all vehicles"
                  onChange={(checked) => {
                    if (checked) setSelectedIds(new Set(items.map((i) => i.id)));
                    else setSelectedIds(new Set());
                  }}
                />
              </th>
              <th className="p-3">
                <SortableHeader label="Fleet / Reg" active={sortBy === "fleet_code"} direction={sortDir} onSort={() => toggleSort("fleet_code")} />
              </th>
              <th className="p-3">Vehicle</th>
              <th className="p-3">
                <SortableHeader label="Status" active={sortBy === "operational_status"} direction={sortDir} onSort={() => toggleSort("operational_status")} />
              </th>
              <th className="p-3">Compliance</th>
              <th className="p-3">
                <SortableHeader label="Odometer" active={sortBy === "odometer_km"} direction={sortDir} onSort={() => toggleSort("odometer_km")} />
              </th>
              <th className="p-3">Custodian</th>
            </tr>
          </thead>
          <tbody>
            {loading && (
              <tr>
                <td colSpan={7} className="p-6 text-center text-muted">Loading fleet…</td>
              </tr>
            )}
            {!loading && items.length === 0 && (
              <tr>
                <td colSpan={7} className="p-6 text-center text-muted">No matching vehicles.</td>
              </tr>
            )}
            {!loading &&
              items.map((v) => (
                <tr
                  key={v.id}
                  className="border-b border-[var(--border)] last:border-0 hover:bg-[var(--surface-hover)] cursor-pointer"
                  onClick={() => void openDetail(v.id)}
                >
                  <td className="p-3" onClick={(e) => e.stopPropagation()}>
                    <IndeterminateCheckbox
                      checked={selectedIds.has(v.id)}
                      label={`Select ${v.fleet_code}`}
                      onChange={(checked) => {
                        const next = new Set(selectedIds);
                        if (checked) next.add(v.id);
                        else next.delete(v.id);
                        setSelectedIds(next);
                      }}
                    />
                  </td>
                  <td className="p-3">
                    <div className="font-medium">{v.fleet_code}</div>
                    <div className="text-xs text-muted">{v.registration_number}</div>
                  </td>
                  <td className="p-3">
                    <div>{v.manufacturer} {v.model}</div>
                    <div className="text-xs text-muted">
                      {v.vehicle_category.replace("_", " ")} · {v.transmission}
                      {v.dual_control ? " · Dual control" : ""}
                    </div>
                  </td>
                  <td className="p-3">
                    <span className={`badge ${v.operational_status === "available" ? "badge-success" : "badge-warning"}`}>
                      {v.operational_status.replaceAll("_", " ")}
                    </span>
                  </td>
                  <td className="p-3">
                    <span className={`badge ${v.compliance_status === "compliant" ? "badge-success" : "badge-warning"}`}>
                      {v.compliance_status.replaceAll("_", " ")}
                    </span>
                  </td>
                  <td className="p-3">{v.odometer_km.toLocaleString("en-IN")} km</td>
                  <td className="p-3 text-xs text-muted">
                    {v.custodians[0]?.name || "Unassigned"}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>

      <Drawer open={showAdd} onClose={() => setShowAdd(false)} title="Add vehicle">
        <form onSubmit={submitAdd} className="grid gap-3">
          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-1 text-sm">
              <span>Fleet code</span>
              <input name="fleet_code" required placeholder="FG-CAR-13" />
            </label>
            <label className="grid gap-1 text-sm">
              <span>Registration no.</span>
              <input name="registration_number" required placeholder="KL07FG1013" />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-1 text-sm">
              <span>Manufacturer</span>
              <input name="manufacturer" required placeholder="Maruti Suzuki" />
            </label>
            <label className="grid gap-1 text-sm">
              <span>Model</span>
              <input name="model" required placeholder="Swift" />
            </label>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <label className="grid gap-1 text-sm">
              <span>Category</span>
              <select name="vehicle_category" defaultValue="car">
                <option value="car">Car</option>
                <option value="two_wheeler">Two-wheeler</option>
              </select>
            </label>
            <label className="grid gap-1 text-sm">
              <span>Transmission</span>
              <select name="transmission" defaultValue="manual">
                <option value="manual">Manual</option>
                <option value="automatic">Automatic</option>
              </select>
            </label>
            <label className="grid gap-1 text-sm">
              <span>Odometer (km)</span>
              <input name="odometer_km" type="number" min={0} defaultValue={0} />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-1 text-sm">
              <span>Insurance valid upto</span>
              <input name="insurance_valid_upto" type="date" />
            </label>
            <label className="grid gap-1 text-sm">
              <span>PUC valid upto</span>
              <input name="puc_valid_upto" type="date" />
            </label>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input name="dual_control" type="checkbox" defaultChecked className="w-4 min-h-0" />
            Dual-control equipped
          </label>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? "Saving…" : "Create vehicle"}
          </button>
        </form>
      </Drawer>

      <Drawer open={showImport} onClose={() => setShowImport(false)} title="Import from synthetic MoRTH VAHAN">
        <form onSubmit={submitImport} className="grid gap-3">
          <p className="text-xs text-muted">
            Fetches synthetic VAHAN vehicle metadata and validity dates for staff review.
          </p>
          <label className="grid gap-1 text-sm">
            <span>Registration number</span>
            <input name="registration_number" required placeholder="KL07AB1234" />
          </label>
          <label className="grid gap-1 text-sm">
            <span>School fleet code</span>
            <input name="fleet_code" required placeholder="FG-CAR-14" />
          </label>
          <label className="grid gap-1 text-sm">
            <span>Category</span>
            <select name="vehicle_category" defaultValue="car">
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input name="dual_control" type="checkbox" defaultChecked className="w-4 min-h-0" />
            Dual-control equipped
          </label>
          <button type="submit" className="btn-primary" disabled={busy}>
            {busy ? "Importing…" : "Import vehicle"}
          </button>
        </form>
      </Drawer>

      <Drawer
        open={Boolean(detail)}
        onClose={() => setDetail(null)}
        title={detail ? `${detail.vehicle.fleet_code} · ${detail.vehicle.registration_number}` : "Vehicle"}
      >
        {detail && (
          <div className="grid gap-4">
            <div className="flex flex-wrap gap-1.5 border-b border-[var(--border)] pb-2">
              {(["overview", "inspections", "incidents", "expenses", "challans"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setDetailTab(t)}
                  className={detailTab === t ? "btn-primary text-xs px-2.5 py-1" : "btn-secondary text-xs px-2.5 py-1"}
                >
                  {t[0].toUpperCase() + t.slice(1)}
                </button>
              ))}
            </div>

            {detailTab === "overview" && (
              <div className="grid gap-3 text-sm">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <span className="text-xs text-muted">Status</span>
                    <p className="font-medium">{detail.vehicle.operational_status.replaceAll("_", " ")}</p>
                  </div>
                  <div>
                    <span className="text-xs text-muted">Compliance</span>
                    <p className="font-medium">{detail.vehicle.compliance_status.replaceAll("_", " ")}</p>
                  </div>
                  <div>
                    <span className="text-xs text-muted">Insurance valid upto</span>
                    <p>{detail.vehicle.insurance_valid_upto || "Not recorded"}</p>
                  </div>
                  <div>
                    <span className="text-xs text-muted">PUC valid upto</span>
                    <p>{detail.vehicle.puc_valid_upto || "Not recorded"}</p>
                  </div>
                </div>
                {detail.restrictions.some((r) => r.active) && (
                  <div className="grid gap-2 border-t border-[var(--border)] pt-3">
                    <h3 className="text-xs font-semibold uppercase text-muted flex items-center gap-1.5">
                      <ShieldAlert size={14} /> Active restrictions
                    </h3>
                    {detail.restrictions
                      .filter((r) => r.active)
                      .map((r) => (
                        <div key={r.id} className="flex items-center justify-between gap-2 text-xs p-2 rounded border border-[var(--border)]">
                          <div>
                            <div className="font-medium">{r.reason_code}</div>
                            <div className="text-muted">{r.reason}</div>
                          </div>
                          {canResolve && (
                            <button
                              type="button"
                              className="btn-secondary text-xs"
                              disabled={busy}
                              onClick={() => void resolveRestriction(r.id)}
                            >
                              Resolve
                            </button>
                          )}
                        </div>
                      ))}
                  </div>
                )}
              </div>
            )}

            {detailTab === "inspections" && (
              <div className="grid gap-4">
                {canReport && (
                  <form onSubmit={submitInspection} className="grid gap-2.5 border-b border-[var(--border)] pb-4">
                    <h3 className="text-xs font-semibold uppercase text-muted">Record inspection</h3>
                    <div className="grid grid-cols-2 gap-2">
                      <label className="grid gap-1 text-xs">
                        <span>Odometer (km)</span>
                        <input name="odometer_km" type="number" defaultValue={detail.vehicle.odometer_km} min={0} />
                      </label>
                      <label className="grid gap-1 text-xs">
                        <span>Outcome</span>
                        <select name="overall_outcome" defaultValue="pass">
                          <option value="pass">Pass</option>
                          <option value="minor_issue">Minor issue</option>
                          <option value="fail">Fail</option>
                        </select>
                      </label>
                    </div>
                    <label className="flex items-center gap-2 text-xs">
                      <input name="serious_defect" type="checkbox" className="w-4 min-h-0" />
                      Serious safety defect (marks vehicle inspection required)
                    </label>
                    <input name="notes" placeholder="Inspection notes..." />
                    <button type="submit" className="btn-primary text-xs" disabled={busy}>
                      Save inspection
                    </button>
                  </form>
                )}
                <div className="grid gap-2">
                  {detail.inspections.map((i) => (
                    <div key={i.id} className="text-xs p-2.5 rounded border border-[var(--border)]">
                      <div className="flex justify-between font-medium">
                        <span>{i.overall_outcome.toUpperCase()} {i.serious_defect ? "· Serious defect" : ""}</span>
                        <span>{i.odometer_km} km</span>
                      </div>
                      {i.notes && <p className="text-muted mt-1">{i.notes}</p>}
                    </div>
                  ))}
                  {detail.inspections.length === 0 && <p className="text-xs text-muted">No inspections recorded.</p>}
                </div>
              </div>
            )}

            {detailTab === "incidents" && (
              <div className="grid gap-4">
                {canReport && (
                  <form onSubmit={submitIncident} className="grid gap-2.5 border-b border-[var(--border)] pb-4">
                    <h3 className="text-xs font-semibold uppercase text-muted flex items-center gap-1.5">
                      <AlertTriangle size={14} /> Report breakdown / issue
                    </h3>
                    <select name="severity" defaultValue="high">
                      <option value="low">Low</option>
                      <option value="medium">Medium</option>
                      <option value="high">High</option>
                      <option value="critical">Critical</option>
                    </select>
                    <textarea name="description" required rows={2} placeholder="Describe the mechanical or safety issue..." />
                    <label className="flex items-center gap-2 text-xs">
                      <input name="vehicle_operational" type="checkbox" className="w-4 min-h-0" />
                      Vehicle remains safe & operational
                    </label>
                    <button type="submit" className="btn-primary text-xs" disabled={busy}>
                      Report issue
                    </button>
                  </form>
                )}
                <div className="grid gap-2">
                  {detail.incidents.map((inc) => (
                    <div key={inc.id} className="text-xs p-2.5 rounded border border-[var(--border)]">
                      <div className="flex justify-between font-medium">
                        <span>{inc.severity.toUpperCase()} · {inc.status}</span>
                        <span className="text-muted">{inc.assignment_reason?.replaceAll("_", " ")}</span>
                      </div>
                      <p className="mt-1">{inc.description}</p>
                    </div>
                  ))}
                  {detail.incidents.length === 0 && <p className="text-xs text-muted">No incidents reported.</p>}
                </div>
              </div>
            )}

            {detailTab === "expenses" && (
              <div className="grid gap-4">
                {canExpense && (
                  <form onSubmit={submitExpense} className="grid gap-2.5 border-b border-[var(--border)] pb-4">
                    <h3 className="text-xs font-semibold uppercase text-muted flex items-center gap-1.5">
                      <Wrench size={14} /> Record fuel or expense
                    </h3>
                    <div className="grid grid-cols-3 gap-2">
                      <select name="category" defaultValue="fuel">
                        <option value="fuel">Fuel</option>
                        <option value="maintenance">Maintenance</option>
                        <option value="repair">Repair</option>
                        <option value="toll">Toll</option>
                        <option value="other">Other</option>
                      </select>
                      <input name="amount_inr" type="number" min={0} step="1" required placeholder="Amount (INR)" />
                      <input name="odometer_km" type="number" min={0} placeholder="Odometer" />
                    </div>
                    <input name="notes" placeholder="Notes / receipt ref..." />
                    <button type="submit" className="btn-primary text-xs" disabled={busy}>
                      Save expense
                    </button>
                  </form>
                )}
                <div className="grid gap-2">
                  {detail.expenses.map((ex) => (
                    <div key={ex.id} className="text-xs p-2.5 rounded border border-[var(--border)] flex justify-between">
                      <div>
                        <span className="font-medium uppercase">{ex.category}</span>
                        {ex.notes && <span className="text-muted"> · {ex.notes}</span>}
                      </div>
                      <span className="font-semibold">{formatInr(ex.amount_paise)}</span>
                    </div>
                  ))}
                  {detail.expenses.length === 0 && <p className="text-xs text-muted">No expenses recorded.</p>}
                </div>
              </div>
            )}

            {detailTab === "challans" && (
              <div className="grid gap-3">
                {canManage && (
                  <button type="button" className="btn-secondary text-xs w-fit" disabled={busy} onClick={() => void importChallans()}>
                    Sync synthetic eChallan
                  </button>
                )}
                {detail.challans.map((c) => (
                  <div key={c.id} className="text-xs p-2.5 rounded border border-[var(--border)]">
                    <div className="flex justify-between font-medium">
                      <span>{c.challan_number} {c.synthetic ? "(Synthetic)" : ""}</span>
                      <span>{formatInr(c.amount_paise)}</span>
                    </div>
                    <p className="text-muted mt-1">{c.offence_description}</p>
                    <p className="text-muted mt-0.5">
                      External: {c.external_status} · Internal: {c.investigation_status}
                    </p>
                  </div>
                ))}
                {detail.challans.length === 0 && <p className="text-xs text-muted">No challans recorded.</p>}
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
