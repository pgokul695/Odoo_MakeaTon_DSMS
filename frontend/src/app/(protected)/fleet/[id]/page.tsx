"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Wrench } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { Dialog } from "../../../../components/ui/Dialog";
import { FormField } from "../../../../components/ui/FormLayout";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { LifecycleAuditList, LifecycleDialog } from "../../../../components/ui/LifecycleControls";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

type VehicleDetail = {
  vehicle: {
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
    custodians: Array<{ id: string; name: string; role_type: string }>;
  };
  inspections: Array<{ id: string; odometer_km: number; overall_outcome: string; serious_defect: boolean; notes: string | null; created: string }>;
  incidents: Array<{ id: string; severity: string; vehicle_operational: boolean; description: string; status: string; created: string }>;
  restrictions: Array<{ id: string; reason_code: string; reason: string; active: boolean; start_at: string; resolved_at: string | null }>;
  maintenance: Array<{ id: string; title: string; status: string; planned_date: string | null; estimated_cost_paise: number }>;
  expenses: Array<{ id: string; category: string; amount_paise: number; odometer_km: number | null; occurred_at: string; notes: string | null }>;
  challans: Array<{ id: string; challan_number: string; offence_description: string; amount_paise: number; external_status: string; investigation_status: string }>;
};

export default function VehicleWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [lcModal, setLcModal] = useState<{ target: string; isDelete: boolean; title: string } | null>(null);
  const [lcImpact, setLcImpact] = useState<{
    can_delete: boolean;
    blockers: string[];
    upcoming_lessons?: number;
    historical_lessons?: number;
    active_work_orders?: number;
    active_restrictions?: number;
  } | null>(null);
  const [otherVehicles, setOtherVehicles] = useState<Array<{ id: string; label: string }>>([]);
  const [auditRefresh, setAuditRefresh] = useState(0);
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const perms = new Set(school?.permissions ?? []);

  const [tab, setTab] = useState(searchParams.get("tab") || "overview");
  const [detail, setDetail] = useState<VehicleDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showDefectDlg, setShowDefectDlg] = useState(false);
  const [showExpenseDlg, setShowExpenseDlg] = useState(false);

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const res = await api<VehicleDetail>(`/schools/${school.id}/vehicles/${id}`);
      setDetail(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [school, id]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  function switchTab(next: string) {
    setTab(next);
    router.replace(`/fleet/${id}?tab=${next}`, { scroll: false });
  }

  async function openLifecycleModal(target: string, title: string, isDelete = false) {
    if (!school || !id) return;
    setError("");
    try {
      const [imp, vList] = await Promise.all([
        api<typeof lcImpact>(`/schools/${school.id}/lifecycle/vehicles/${id}/impact`),
        api<{ items: Array<{ id: string; fleet_code: string; registration_number: string }> }>(
          `/schools/${school.id}/vehicles/paged?status=available&page_size=100`,
        ),
      ]);
      setLcImpact(imp);
      setOtherVehicles(
        vList.items
          .filter((x) => x.id !== id)
          .map((x) => ({ id: x.id, label: `${x.fleet_code} · ${x.registration_number}` })),
      );
      setLcModal({ target, isDelete, title });
    } catch (e) {
      setError((e as Error).message);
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
        severity: String(fd.get("severity") || "major"),
        vehicle_operational: fd.get("vehicle_operational") === "on",
        description: String(fd.get("description") || "").trim(),
      });
      setShowDefectDlg(false);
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
        notes: String(fd.get("notes") || "").trim() || null,
      });
      setShowExpenseDlg(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function resolveRestriction(rid: string) {
    if (!school) return;
    setBusy(true);
    try {
      await api(`/schools/${school.id}/restrictions/${rid}/resolve`, {});
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const v = detail?.vehicle;

  return (
    <div className="grid gap-4">
      <RecordWorkspace
        backHref="/fleet"
        backLabel="All vehicles"
        breadcrumbs={[
          { label: "Fleet", href: "/fleet" },
          { label: v?.fleet_code || "Vehicle" },
        ]}
        title={v ? `${v.manufacturer} ${v.model}` : "Vehicle"}
        identifier={v?.fleet_code}
        status={v?.operational_status}
        subtitle={
          v
            ? `${v.registration_number} · ${v.vehicle_category.replace("_", " ")} · ${v.transmission}${v.dual_control ? " · Dual control" : ""}`
            : undefined
        }
        primaryAction={
          perms.has("fleet.incidents.report") ? (
            <button
              type="button"
              className="btn-primary text-xs inline-flex items-center gap-1"
              onClick={() => setShowDefectDlg(true)}
            >
              <AlertTriangle size={14} /> Report defect / breakdown
            </button>
          ) : undefined
        }
        secondaryActions={
          <>
            {perms.has("fleet.expenses.manage") && (
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => setShowExpenseDlg(true)}
              >
                Log expense
              </button>
            )}
            <Link href="/garage" className="btn-secondary text-xs inline-flex items-center gap-1">
              <Wrench size={13} /> Garage
            </Link>
          </>
        }
        summary={
          v
            ? [
                { label: "Odometer", value: `${v.odometer_km.toLocaleString("en-IN")} km` },
                { label: "Compliance", value: <StatusBadge status={v.compliance_status} /> },
                { label: "Custodian", value: v.custodians[0]?.name || "Unassigned" },
                {
                  label: "Active restrictions",
                  value: detail?.restrictions.filter((r) => r.active).length ?? 0,
                },
              ]
            : undefined
        }
        tabs={[
          { id: "overview", label: "Overview" },
          { id: "compliance", label: "Compliance" },
          { id: "inspections", label: "Inspections", count: detail?.inspections.length },
          { id: "maintenance", label: "Maintenance & Incidents", count: (detail?.incidents.length ?? 0) + (detail?.maintenance.length ?? 0) },
          { id: "expenses", label: "Expenses", count: detail?.expenses.length },
          { id: "challans", label: "Challans", count: detail?.challans.length },
        ]}
        activeTab={tab}
        onTabChange={switchTab}
        loading={loading}
        error={error}
        onRetry={() => void load()}
      >
        {detail && v && tab === "overview" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <section className="panel grid gap-2">
              <h2 className="text-base font-semibold">Active availability restrictions</h2>
              {detail.restrictions.filter((r) => r.active).length === 0 ? (
                <p className="text-sm text-muted">No active restrictions.</p>
              ) : (
                detail.restrictions
                  .filter((r) => r.active)
                  .map((r) => (
                    <div key={r.id} className="flex items-center justify-between gap-2 py-2 border-b border-[var(--border)] last:border-0 text-sm">
                      <div>
                        <div className="font-medium">{r.reason_code.replaceAll("_", " ")}</div>
                        <div className="text-xs text-muted">{r.reason}</div>
                      </div>
                      {perms.has("fleet.restrictions.resolve") && (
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
                  ))
              )}
            </section>
            <section className="panel grid gap-2 text-sm">
              <h2 className="text-base font-semibold">Custodianship</h2>
              {v.custodians.length === 0 ? (
                <p className="text-muted">No assigned custodians.</p>
              ) : (
                v.custodians.map((c) => (
                  <div key={c.id} className="flex justify-between py-1">
                    <span>{c.name}</span>
                    <span className="badge">{c.role_type}</span>
                  </div>
                ))
              )}
            </section>
          </div>
        )}

        {detail && v && tab === "compliance" && (
          <div className="panel grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
            <div><span className="text-xs text-muted block">Registration valid</span><strong>{v.registration_valid_upto || "—"}</strong></div>
            <div><span className="text-xs text-muted block">Insurance valid</span><strong>{v.insurance_valid_upto || "—"}</strong></div>
            <div><span className="text-xs text-muted block">PUC valid</span><strong>{v.puc_valid_upto || "—"}</strong></div>
            <div><span className="text-xs text-muted block">Fitness valid</span><strong>{v.fitness_valid_upto || "—"}</strong></div>
          </div>
        )}

        {detail && tab === "inspections" && (
          <div className="panel grid gap-2">
            {detail.inspections.length === 0 ? (
              <p className="text-sm text-muted">No inspections recorded.</p>
            ) : (
              detail.inspections.map((ins) => (
                <div key={ins.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                  <div>
                    <span className="font-medium">{ins.odometer_km.toLocaleString("en-IN")} km</span>
                    {ins.notes && <div className="text-xs text-muted">{ins.notes}</div>}
                  </div>
                  <StatusBadge status={ins.overall_outcome} />
                </div>
              ))
            )}
          </div>
        )}

        {detail && tab === "maintenance" && (
          <div className="panel grid gap-3">
            <h2 className="text-base font-semibold">Incidents & maintenance</h2>
            {detail.incidents.map((inc) => (
              <div key={inc.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <div>
                  <span className="font-medium">{inc.description}</span>
                  <div className="text-xs text-muted">Severity: {inc.severity}</div>
                </div>
                <StatusBadge status={inc.status} />
              </div>
            ))}
            {detail.maintenance.map((m) => (
              <div key={m.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                <span>{m.title}</span>
                <StatusBadge status={m.status} />
              </div>
            ))}
            {detail.incidents.length === 0 && detail.maintenance.length === 0 && (
              <p className="text-sm text-muted">No incidents or maintenance records.</p>
            )}
          </div>
        )}

        {detail && tab === "expenses" && (
          <div className="panel grid gap-2">
            {detail.expenses.length === 0 ? (
              <p className="text-sm text-muted">No expenses logged.</p>
            ) : (
              detail.expenses.map((ex) => (
                <div key={ex.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                  <div>
                    <span className="font-medium">{ex.category}</span>
                    {ex.notes && <div className="text-xs text-muted">{ex.notes}</div>}
                  </div>
                  <strong>₹{(ex.amount_paise / 100).toLocaleString("en-IN")}</strong>
                </div>
              ))
            )}
          </div>
        )}

        {detail && tab === "challans" && (
          <div className="panel grid gap-2">
            {detail.challans.length === 0 ? (
              <p className="text-sm text-muted">No traffic challans recorded.</p>
            ) : (
              detail.challans.map((ch) => (
                <div key={ch.id} className="flex justify-between py-2 border-b border-[var(--border)] last:border-0 text-sm">
                  <div>
                    <span className="font-medium">{ch.challan_number}</span> · {ch.offence_description}
                  </div>
                  <StatusBadge status={ch.investigation_status} />
                </div>
              ))
            )}
          </div>
        )}
      </RecordWorkspace>

      <Dialog open={showDefectDlg} title="Report defect or breakdown" onClose={() => setShowDefectDlg(false)}>
        <form onSubmit={submitIncident} className="grid gap-3">
          <FormField label="Severity" required>
            <select name="severity" defaultValue="major">
              <option value="minor">Minor</option>
              <option value="major">Major</option>
              <option value="critical">Critical breakdown</option>
            </select>
          </FormField>
          <FormField label="Description" required>
            <textarea name="description" required rows={3} placeholder="Describe the issue..." />
          </FormField>
          <label className="inline-flex items-center gap-2 text-sm">
            <input type="checkbox" name="vehicle_operational" />
            <span>Vehicle remains operational</span>
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-sm" onClick={() => setShowDefectDlg(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Submit report
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog open={showExpenseDlg} title="Log vehicle expense" onClose={() => setShowExpenseDlg(false)}>
        <form onSubmit={submitExpense} className="grid gap-3">
          <FormField label="Category" required>
            <select name="category" defaultValue="fuel">
              <option value="fuel">Fuel</option>
              <option value="maintenance">Maintenance</option>
              <option value="insurance">Insurance</option>
              <option value="other">Other</option>
            </select>
          </FormField>
          <FormField label="Amount (INR)" required>
            <input name="amount_inr" type="number" step="0.01" required />
          </FormField>
          <FormField label="Odometer (km)">
            <input name="odometer_km" type="number" defaultValue={v?.odometer_km} />
          </FormField>
          <FormField label="Notes">
            <input name="notes" placeholder="Receipt or station" />
          </FormField>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-sm" onClick={() => setShowExpenseDlg(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Save expense
            </button>
          </div>
        </form>
      </Dialog>

      {v && school ? (
        <div className="panel grid gap-3 mt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Fleet lifecycle management</h2>
              <p className="text-xs text-muted">
                Mark unavailable, retire, record disposal/sale, archive, return to service, or permanently delete unused vehicle records.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {v.operational_status !== "available" ? (
                <button
                  type="button"
                  className="btn-primary text-xs"
                  onClick={() => void openLifecycleModal("available", "Return vehicle to service")}
                >
                  Return to service
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => void openLifecycleModal("unavailable", "Mark vehicle unavailable")}
                >
                  Mark unavailable
                </button>
              )}
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("out_of_service", "Mark out of service")}
              >
                Out of service
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("retired", "Retire vehicle")}
              >
                Retire
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("disposed", "Record vehicle disposal / sale")}
              >
                Record disposal
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => void openLifecycleModal("archived", "Archive vehicle")}
              >
                Archive
              </button>
              <button
                type="button"
                className="btn-secondary text-xs text-rose-400"
                onClick={() => void openLifecycleModal("delete", "Delete vehicle permanently", true)}
              >
                Delete permanently
              </button>
            </div>
          </div>
          <LifecycleAuditList schoolId={school.id} entityId={id} refreshKey={auditRefresh} />
        </div>
      ) : null}

      {lcModal && school ? (
        <LifecycleDialog
          open={Boolean(lcModal)}
          onClose={() => setLcModal(null)}
          title={lcModal.title}
          targetStatus={lcModal.target}
          isDelete={lcModal.isDelete}
          impact={lcImpact}
          showLessonResolution={!lcModal.isDelete && lcModal.target !== "available"}
          replacementOptions={otherVehicles}
          replacementLabel="Reassign upcoming lessons to"
          showDisposalFields={!lcModal.isDelete && lcModal.target === "disposed"}
          onSubmit={async (payload) => {
            if (lcModal.isDelete) {
              await api(`/schools/${school.id}/lifecycle/vehicles/${id}`, {}, "DELETE");
              router.push("/fleet");
              return;
            }
            await api(`/schools/${school.id}/lifecycle/vehicles/${id}/transition`, {
              target_status: lcModal.target,
              reason: payload.reason,
              notes: payload.notes || null,
              disposal_date: lcModal.target === "disposed" ? payload.disposal_date || null : null,
              disposal_notes: lcModal.target === "disposed" ? payload.disposal_notes || null : null,
              lesson_action: payload.lesson_action,
              reassign_to_vehicle_id:
                payload.lesson_action === "reassign" ? payload.reassign_to_id || null : null,
            });
            setAuditRefresh((x) => x + 1);
            await load();
          }}
        />
      ) : null}
    </div>
  );
}
