"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Plus, Wrench } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable, type DataColumn } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type WorkOrder = {
  id: string;
  work_order_code: string;
  vehicle_id: string;
  vehicle_fleet_code: string | null;
  vehicle_registration: string | null;
  assigned_mechanic_id: string | null;
  assigned_mechanic_name: string | null;
  priority: string;
  status: string;
  reported_problem: string;
  requires_inspection: boolean;
  estimated_cost_paise: number;
};

type PartItem = {
  id: string;
  part_code: string;
  name: string;
  quantity: number;
  unit: string;
  min_quantity: number;
  unit_cost_paise: number;
  low_stock: boolean;
};

export default function GaragePage() {
  const router = useRouter();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = school?.capabilities.includes("garage.work_orders");
  const perms = new Set(school?.permissions ?? []);

  const [tab, setTab] = useState<"work_orders" | "parts">("work_orders");
  const [overview, setOverview] = useState<{
    open_work_orders: number;
    in_progress: number;
    awaiting_inspection: number;
    low_stock_parts: number;
    mechanics: Array<{ member_id: string; name: string; role: string }>;
  } | null>(null);
  const [vehicles, setVehicles] = useState<Array<{ id: string; fleet_code: string; registration_number: string }>>([]);
  const [showCreateWo, setShowCreateWo] = useState(false);
  const [showCreatePart, setShowCreatePart] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const woTable = useServerTable<WorkOrder>({
    schoolId: enabled ? school?.id : undefined,
    endpoint: school && enabled ? `/schools/${school.id}/garage/work-orders/paged` : "",
    defaultSortBy: "created",
    defaultSortDir: "desc",
    defaultPageSize: 25,
    initialFilters: { status: "", priority: "" },
  });

  const partsTable = useServerTable<PartItem>({
    schoolId: enabled && perms.has("garage.inventory.read") ? school?.id : undefined,
    endpoint: school && enabled && perms.has("garage.inventory.read") ? `/schools/${school.id}/garage/parts/paged` : "",
    defaultSortBy: "name",
    defaultSortDir: "asc",
    defaultPageSize: 25,
  });

  const load = useCallback(async () => {
    if (!school || !enabled) return;
    setError("");
    try {
      const [ov, vehs] = await Promise.all([
        api<typeof overview>(`/schools/${school.id}/garage/overview`),
        api<{ items: Array<{ id: string; fleet_code: string; registration_number: string }> }>(
          `/schools/${school.id}/vehicles/paged?page_size=50`,
        ),
      ]);
      setOverview(ov);
      setVehicles(vehs.items);
      woTable.refresh();
      if (perms.has("garage.inventory.read")) partsTable.refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  if (!enabled) {
    return (
      <div className="panel grid gap-3 max-w-xl">
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Wrench size={20} /> Garage extension disabled
        </h1>
        <p className="text-sm text-muted">
          Enable the Garage & Workshop Management extension in school settings to manage work orders and parts inventory.
        </p>
        <Link href="/settings/extensions" className="btn-primary w-fit text-sm">
          Open Extensions
        </Link>
      </div>
    );
  }

  async function transitionWo(woId: string, nextStatus: string, releaseVehicle = false) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/garage/work-orders/${woId}`,
        { status: nextStatus, release_vehicle: releaseVehicle },
        "PATCH",
      );
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitWo(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/garage/work-orders`, {
        vehicle_id: String(fd.get("vehicle_id") || ""),
        assigned_mechanic_id: String(fd.get("assigned_mechanic_id") || "") || null,
        priority: String(fd.get("priority") || "medium"),
        reported_problem: String(fd.get("reported_problem") || ""),
        requires_inspection: fd.get("requires_inspection") === "on",
      });
      setShowCreateWo(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitPart(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/garage/parts`, {
        part_code: String(fd.get("part_code") || ""),
        name: String(fd.get("name") || ""),
        quantity: Number(fd.get("quantity") || 0),
        min_quantity: Number(fd.get("min_quantity") || 2),
        unit_cost_paise: Math.round(Number(fd.get("cost_inr") || 0) * 100),
      });
      setShowCreatePart(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function adjustStock(partId: string, movementType: "IN" | "OUT") {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/garage/parts/${partId}/movements`, {
        movement_type: movementType,
        quantity_delta: 1,
        note: `Quick ${movementType} from garage UI`,
      });
      await load();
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
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Wrench size={22} /> Garage & Workshop
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Work orders, post-repair inspection gates, and spare parts inventory.
          </p>
        </div>
        <div className="flex gap-2">
          {perms.has("garage.inventory.manage") && tab === "parts" && (
            <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={() => setShowCreatePart(true)}>
              <Plus size={15} /> Add part
            </button>
          )}
          {perms.has("garage.work_orders.create") && tab === "work_orders" && (
            <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={() => setShowCreateWo(true)}>
              <Plus size={15} /> New work order
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {overview && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="panel py-3">
            <div className="text-xs text-muted">Open / Assigned</div>
            <div className="text-xl font-semibold">{overview.open_work_orders}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">In Progress</div>
            <div className="text-xl font-semibold">{overview.in_progress}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Awaiting Inspection</div>
            <div className="text-xl font-semibold">{overview.awaiting_inspection}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Low-Stock Parts</div>
            <div className="text-xl font-semibold">{overview.low_stock_parts}</div>
          </div>
        </div>
      )}

      <div className="flex gap-2 border-b border-[var(--border)] pb-2">
        <button
          type="button"
          className={tab === "work_orders" ? "btn-primary text-xs" : "btn-secondary text-xs"}
          onClick={() => setTab("work_orders")}
        >
          Work orders ({woTable.total})
        </button>
        {perms.has("garage.inventory.read") && (
          <button
            type="button"
            className={tab === "parts" ? "btn-primary text-xs" : "btn-secondary text-xs"}
            onClick={() => setTab("parts")}
          >
            Parts inventory ({partsTable.total})
          </button>
        )}
      </div>

      {tab === "work_orders" && (
        <DataTable<WorkOrder>
          rows={woTable.rows}
          rowKey={(wo) => wo.id}
          columns={[
            {
              key: "code",
              header: "Work Order",
              cell: (wo) => (
                <div>
                  <div className="font-semibold">{wo.work_order_code}</div>
                  <div className="text-xs text-muted">{wo.vehicle_fleet_code} ({wo.vehicle_registration})</div>
                </div>
              ),
            },
            {
              key: "problem",
              header: "Problem & Mechanic",
              cell: (wo) => (
                <div>
                  <div className="text-sm">{wo.reported_problem}</div>
                  <div className="text-xs text-muted">
                    Mechanic: {wo.assigned_mechanic_name || "Unassigned"} · Inspection: {wo.requires_inspection ? "Required" : "Optional"}
                  </div>
                </div>
              ),
            },
            {
              key: "priority",
              header: "Priority",
              sortKey: "priority",
              cell: (wo) => <StatusBadge status={wo.priority} />,
            },
            {
              key: "status",
              header: "Status",
              sortKey: "status",
              cell: (wo) => <StatusBadge status={wo.status} />,
            },
            {
              key: "actions",
              header: "Actions",
              cell: (wo) => (
                <div className="flex flex-wrap gap-1.5">
                  {["OPEN", "ASSIGNED", "WAITING_FOR_PARTS"].includes(wo.status) && (
                    <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void transitionWo(wo.id, "IN_PROGRESS")}>
                      Start work
                    </button>
                  )}
                  {wo.status === "IN_PROGRESS" && perms.has("garage.work_orders.complete") && (
                    <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void transitionWo(wo.id, "REPAIR_COMPLETED")}>
                      Complete repair
                    </button>
                  )}
                  {["REPAIR_COMPLETED", "AWAITING_INSPECTION"].includes(wo.status) &&
                    (perms.has("garage.inspections.manage") || perms.has("fleet.restrictions.resolve")) && (
                      <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void transitionWo(wo.id, "CLOSED", true)}>
                        Certify & close
                      </button>
                    )}
                </div>
              ),
            },
          ] satisfies DataColumn<WorkOrder>[]}
          total={woTable.total}
          page={woTable.page}
          pageSize={woTable.pageSize}
          loading={woTable.loading}
          error={woTable.error}
          search={woTable.searchInput}
          onSearchChange={woTable.setSearchInput}
          searchPlaceholder="Search work order code or problem..."
          sortBy={woTable.sortBy}
          sortDir={woTable.sortDir}
          onSort={woTable.toggleSort}
          onPageChange={woTable.setPage}
          onPageSizeChange={woTable.setPageSize}
          onRefresh={() => void load()}
          onRowClick={(wo) => router.push(`/garage/work-orders/${wo.id}`)}
          emptyTitle="No work orders yet."
          filters={
            <>
              <select
                value={woTable.filters.status || ""}
                onChange={(e) => woTable.setFilter("status", e.target.value)}
                className="w-auto"
                aria-label="Filter by work order status"
              >
                <option value="">All statuses</option>
                <option value="OPEN">Open</option>
                <option value="ASSIGNED">Assigned</option>
                <option value="IN_PROGRESS">In progress</option>
                <option value="REPAIR_COMPLETED">Repair completed</option>
                <option value="CLOSED">Closed</option>
              </select>
              <select
                value={woTable.filters.priority || ""}
                onChange={(e) => woTable.setFilter("priority", e.target.value)}
                className="w-auto"
                aria-label="Filter by priority"
              >
                <option value="">All priorities</option>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </>
          }
        />
      )}

      {tab === "parts" && (
        <DataTable<PartItem>
          rows={partsTable.rows}
          rowKey={(p) => p.id}
          columns={[
            {
              key: "part_code",
              header: "Part code",
              sortKey: "part_code",
              cell: (p) => <span className="font-medium">{p.part_code}</span>,
            },
            {
              key: "name",
              header: "Name",
              sortKey: "name",
              cell: (p) => p.name,
            },
            {
              key: "quantity",
              header: "Stock",
              sortKey: "quantity",
              cell: (p) => (
                <span>
                  {p.quantity} {p.unit}{" "}
                  {p.low_stock && <StatusBadge status="low_stock" label="Low stock" />}
                </span>
              ),
            },
            {
              key: "actions",
              header: "Actions",
              cell: (p) =>
                perms.has("garage.inventory.manage") ? (
                  <div className="flex gap-1.5">
                    <button type="button" className="btn-secondary text-xs px-2 py-0.5" disabled={busy} onClick={() => void adjustStock(p.id, "IN")}>
                      +1 In
                    </button>
                    <button type="button" className="btn-secondary text-xs px-2 py-0.5" disabled={busy || p.quantity <= 0} onClick={() => void adjustStock(p.id, "OUT")}>
                      -1 Out
                    </button>
                  </div>
                ) : null,
            },
          ] satisfies DataColumn<PartItem>[]}
          total={partsTable.total}
          page={partsTable.page}
          pageSize={partsTable.pageSize}
          loading={partsTable.loading}
          error={partsTable.error}
          search={partsTable.searchInput}
          onSearchChange={partsTable.setSearchInput}
          searchPlaceholder="Search part code or name..."
          sortBy={partsTable.sortBy}
          sortDir={partsTable.sortDir}
          onSort={partsTable.toggleSort}
          onPageChange={partsTable.setPage}
          onPageSizeChange={partsTable.setPageSize}
          onRefresh={() => void load()}
          emptyTitle="No spare parts yet."
        />
      )}

      <Drawer open={showCreateWo} onClose={() => setShowCreateWo(false)} title="Create work order">
        <form onSubmit={submitWo} className="grid gap-3">
          <label className="grid gap-1 text-sm">
            <span>Vehicle</span>
            <select name="vehicle_id" required>
              {vehicles.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.fleet_code} ({v.registration_number})
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Assign mechanic</span>
            <select name="assigned_mechanic_id" defaultValue="">
              <option value="">Unassigned</option>
              {overview?.mechanics.map((mc) => (
                <option key={mc.member_id} value={mc.member_id}>
                  {mc.name} ({mc.role})
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Priority</span>
            <select name="priority" defaultValue="medium">
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Reported problem</span>
            <textarea name="reported_problem" required rows={3} />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input name="requires_inspection" type="checkbox" defaultChecked className="w-4 min-h-0" />
            Require post-repair safety inspection before closing
          </label>
          <button type="submit" className="btn-primary" disabled={busy}>
            Create work order
          </button>
        </form>
      </Drawer>

      <Drawer open={showCreatePart} onClose={() => setShowCreatePart(false)} title="Add spare part">
        <form onSubmit={submitPart} className="grid gap-3">
          <label className="grid gap-1 text-sm">
            <span>Part code</span>
            <input name="part_code" required placeholder="CLUTCH-02" />
          </label>
          <label className="grid gap-1 text-sm">
            <span>Name</span>
            <input name="name" required placeholder="Clutch Release Bearing" />
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label className="grid gap-1 text-sm">
              <span>Initial qty</span>
              <input name="quantity" type="number" min={0} defaultValue={1} />
            </label>
            <label className="grid gap-1 text-sm">
              <span>Min qty</span>
              <input name="min_quantity" type="number" min={0} defaultValue={2} />
            </label>
            <label className="grid gap-1 text-sm">
              <span>Unit INR</span>
              <input name="cost_inr" type="number" min={0} defaultValue={0} />
            </label>
          </div>
          <button type="submit" className="btn-primary" disabled={busy}>
            Add part
          </button>
        </form>
      </Drawer>
    </div>
  );
}
