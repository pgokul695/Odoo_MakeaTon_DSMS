"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../../components/WorkspaceContext";
import { RecordWorkspace } from "../../../../../components/ui/RecordWorkspace";
import { api } from "../../../../../lib/api";

type WorkOrder = {
  id: string;
  work_order_code: string;
  vehicle_id: string;
  vehicle_fleet_code: string | null;
  vehicle_registration: string | null;
  assigned_mechanic_name: string | null;
  priority: string;
  status: string;
  reported_problem: string;
  requires_inspection: boolean;
  estimated_cost_paise: number;
};

export default function WorkOrderWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const perms = new Set(school?.permissions ?? []);

  const [wo, setWo] = useState<WorkOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const res = await api<{ items: WorkOrder[] }>(
        `/schools/${school.id}/garage/work-orders/paged?page_size=100`,
      );
      const found = res.items.find((x) => x.id === id) || null;
      if (!found) throw new Error("Work order not found");
      setWo(found);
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

  async function transition(nextStatus: string, certify = false) {
    if (!school || !wo) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/garage/work-orders/${wo.id}`,
        { status: nextStatus, ...(certify ? { inspection_passed: true } : {}) },
        "PATCH",
      );
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <RecordWorkspace
      backHref="/garage"
      backLabel="All work orders"
      breadcrumbs={[
        { label: "Garage", href: "/garage" },
        { label: wo?.work_order_code || "Work order" },
      ]}
      title={wo?.work_order_code || "Work order"}
      status={wo?.status}
      subtitle={
        wo ? `${wo.vehicle_fleet_code} (${wo.vehicle_registration}) · Priority: ${wo.priority}` : undefined
      }
      primaryAction={
        wo &&
        ["REPAIR_COMPLETED", "AWAITING_INSPECTION"].includes(wo.status) &&
        (perms.has("garage.inspections.manage") || perms.has("fleet.restrictions.resolve")) ? (
          <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void transition("CLOSED", true)}>
            Certify & close
          </button>
        ) : undefined
      }
      secondaryActions={
        wo ? (
          <Link href={`/fleet/${wo.vehicle_id}`} className="btn-secondary text-xs">
            Open vehicle workspace
          </Link>
        ) : undefined
      }
      summary={
        wo
          ? [
              { label: "Assigned mechanic", value: wo.assigned_mechanic_name || "Unassigned" },
              { label: "Post-repair inspection", value: wo.requires_inspection ? "Required" : "Optional" },
              { label: "Estimated cost", value: `₹${(wo.estimated_cost_paise / 100).toLocaleString("en-IN")}` },
              { label: "Priority", value: wo.priority },
            ]
          : undefined
      }
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {wo && (
        <section className="panel grid gap-4">
          <div>
            <h2 className="text-base font-semibold">Reported problem</h2>
            <p className="text-sm mt-1">{wo.reported_problem}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {["OPEN", "ASSIGNED", "WAITING_FOR_PARTS"].includes(wo.status) && (
              <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void transition("IN_PROGRESS")}>
                Start work
              </button>
            )}
            {wo.status === "IN_PROGRESS" && perms.has("garage.work_orders.complete") && (
              <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void transition("REPAIR_COMPLETED")}>
                Complete repair
              </button>
            )}
          </div>
        </section>
      )}
    </RecordWorkspace>
  );
}
