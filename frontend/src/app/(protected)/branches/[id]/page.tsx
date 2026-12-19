"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { api } from "../../../../lib/api";

type BranchDetail = {
  branch: {
    id: string;
    code: string;
    name: string;
    is_primary: boolean;
    address: string | null;
    lat: number | null;
    lon: number | null;
    phone: string | null;
    email: string | null;
    operating_hours: Record<string, string>;
    service_areas: string[];
    available_categories: string[];
    active: boolean;
  };
  metrics: {
    active_enrollments: number;
    upcoming_lessons: number;
    vehicles_count: number;
    staff_count: number;
  };
  staff: Array<{
    member_id: string;
    name: string;
    email: string;
    branch_role: string;
    is_primary: boolean;
  }>;
  vehicles: Array<{
    id: string;
    fleet_code: string;
    registration_number: string;
    manufacturer: string;
    model: string;
    vehicle_category: string;
    operational_status: string;
  }>;
  recent_transfers: Array<{
    id: string;
    vehicle_id: string;
    from_branch_id: string | null;
    to_branch_id: string;
    odometer_km: number | null;
    notes: string | null;
    created: string;
  }>;
};

type SchoolUserRow = {
  member_id: string;
  name: string;
  email: string;
  roles: string[];
};

type VehicleRow = {
  id: string;
  fleet_code: string;
  registration_number: string;
  manufacturer: string;
  model: string;
  branch_id?: string | null;
};

type EnrollmentRow = {
  id: string;
  enrollment_number: string;
  learner_name: string;
  status: string;
  branch_id?: string | null;
};

export default function BranchDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school ?? null;

  const [detail, setDetail] = useState<BranchDetail | null>(null);
  const [otherBranches, setOtherBranches] = useState<Array<{ id: string; name: string }>>([]);
  const [schoolStaff, setSchoolStaff] = useState<SchoolUserRow[]>([]);
  const [schoolVehicles, setSchoolVehicles] = useState<VehicleRow[]>([]);
  const [schoolEnrollments, setSchoolEnrollments] = useState<EnrollmentRow[]>([]);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  // Edit form
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [serviceAreas, setServiceAreas] = useState("");
  const [weekdayHours, setWeekdayHours] = useState("06:30-20:30");
  const [saturdayHours, setSaturdayHours] = useState("07:00-19:00");

  // Assign staff
  const [assignMemberId, setAssignMemberId] = useState("");
  const [assignRole, setAssignRole] = useState<"branch_manager" | "office" | "instructor" | "mechanic">("instructor");

  // Assign / transfer vehicle
  const [assignVehicleId, setAssignVehicleId] = useState("");
  const [transferVehicleId, setTransferVehicleId] = useState("");
  const [transferTargetBranch, setTransferTargetBranch] = useState("");

  // Transfer enrollment
  const [transferEnrollmentId, setTransferEnrollmentId] = useState("");
  const [transferEnrollmentReason, setTransferEnrollmentReason] = useState("Learner requested branch transfer");

  const load = useCallback(async () => {
    if (!school || !id) return;
    setError("");
    try {
      const [dRes, bRes, uRes, vRes, eRes] = await Promise.all([
        api<BranchDetail>(`/schools/${school.id}/branches/${id}`),
        api<{ items: Array<{ id: string; name: string }> }>(`/schools/${school.id}/branches?page_size=100`),
        api<{ items: SchoolUserRow[] }>(`/schools/${school.id}/users?page_size=100`),
        api<{ items: VehicleRow[] }>(`/schools/${school.id}/vehicles/paged?page_size=100`),
        api<{ items: EnrollmentRow[] }>(`/schools/${school.id}/enrollments/paged?page_size=100`),
      ]);
      setDetail(dRes);
      setOtherBranches(bRes.items.filter((b) => b.id !== id));
      setSchoolStaff(uRes.items.filter((u) => !u.roles.includes("student") && !u.roles.includes("parent")));
      setSchoolVehicles(vRes.items);
      setSchoolEnrollments(eRes.items);

      setName(dRes.branch.name);
      setAddress(dRes.branch.address ?? "");
      setPhone(dRes.branch.phone ?? "");
      setEmail(dRes.branch.email ?? "");
      setServiceAreas(dRes.branch.service_areas.join(", "));
      setWeekdayHours(dRes.branch.operating_hours?.mon_fri ?? "06:30-20:30");
      setSaturdayHours(dRes.branch.operating_hours?.sat ?? "07:00-19:00");
    } catch (err) {
      setError((err as Error).message);
    }
  }, [school, id]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  async function saveBranch(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setMsg("");
    try {
      await api(
        `/schools/${school.id}/branches/${detail.branch.id}`,
        {
          name,
          address: address || null,
          phone: phone || null,
          email: email || null,
          service_areas: serviceAreas
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          operating_hours: {
            mon_fri: weekdayHours,
            sat: saturdayHours,
          },
        },
        "PATCH",
      );
      setMsg("Branch details updated.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function toggleStatus() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/branches/${detail.branch.id}`,
        { active: !detail.branch.active },
        "PATCH",
      );
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function assignStaff(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !assignMemberId) return;
    setBusy(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/branches/${id}/members/${assignMemberId}`,
        { branch_role: assignRole, is_primary: false, active: true },
        "PUT",
      );
      setAssignMemberId("");
      setMsg("Staff member assigned to branch.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function assignVehicle(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !assignVehicleId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches/${id}/vehicles/${assignVehicleId}`, {}, "PUT");
      setAssignVehicleId("");
      setMsg("Vehicle assigned to branch.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function transferVehicle(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !transferVehicleId || !transferTargetBranch) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches/vehicles/${transferVehicleId}/transfer`, {
        to_branch_id: transferTargetBranch,
        notes: "Transferred from branch workspace",
      });
      setTransferVehicleId("");
      setMsg("Vehicle transferred.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function transferEnrollment(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !transferEnrollmentId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/branches/enrollments/${transferEnrollmentId}/transfer`, {
        to_branch_id: id,
        reason: transferEnrollmentReason,
      });
      setTransferEnrollmentId("");
      setMsg("Learner enrollment transferred to this branch.");
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link href="/branches" className="text-xs text-muted hover:underline">
            ← Back to Branches
          </Link>
          <h1 className="mt-1">
            {detail ? detail.branch.name : "Branch workspace"}
          </h1>
          <p className="text-xs text-muted">
            {detail ? `${detail.branch.code} · ${detail.branch.address ?? "No address"}` : "Loading..."}
          </p>
        </div>
        {detail ? (
          <div className="flex items-center gap-2">
            <span className={`badge ${detail.branch.active ? "badge-success" : "badge-neutral"}`}>
              {detail.branch.active ? "Active" : "Inactive"}
            </span>
            {!detail.branch.is_primary ? (
              <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => void toggleStatus()}>
                {detail.branch.active ? "Deactivate branch" : "Reactivate branch"}
              </button>
            ) : null}
          </div>
        ) : null}
      </div>

      {error ? <p role="alert">{error}</p> : null}
      {msg ? <p className="text-xs text-emerald-500">{msg}</p> : null}

      {detail ? (
        <>
          <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Active enrollments</span>
              <strong className="text-xl">{detail.metrics.active_enrollments}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Upcoming lessons</span>
              <strong className="text-xl">{detail.metrics.upcoming_lessons}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Assigned vehicles</span>
              <strong className="text-xl">{detail.metrics.vehicles_count}</strong>
            </div>
            <div className="panel grid gap-1">
              <span className="text-xs text-muted">Assigned staff</span>
              <strong className="text-xl">{detail.metrics.staff_count}</strong>
            </div>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <form onSubmit={saveBranch} className="panel grid gap-3">
              <h2 className="text-base font-semibold">Branch settings, hours &amp; service areas</h2>
              <label className="grid gap-1 text-xs">
                Branch name
                <input value={name} onChange={(e) => setName(e.target.value)} required />
              </label>
              <label className="grid gap-1 text-xs">
                Address
                <input value={address} onChange={(e) => setAddress(e.target.value)} />
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className="grid gap-1 text-xs">
                  Phone
                  <input value={phone} onChange={(e) => setPhone(e.target.value)} />
                </label>
                <label className="grid gap-1 text-xs">
                  Email
                  <input value={email} onChange={(e) => setEmail(e.target.value)} />
                </label>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <label className="grid gap-1 text-xs">
                  Mon–Fri hours
                  <input value={weekdayHours} onChange={(e) => setWeekdayHours(e.target.value)} />
                </label>
                <label className="grid gap-1 text-xs">
                  Saturday hours
                  <input value={saturdayHours} onChange={(e) => setSaturdayHours(e.target.value)} />
                </label>
              </div>
              <label className="grid gap-1 text-xs">
                Service areas (comma-separated)
                <input value={serviceAreas} onChange={(e) => setServiceAreas(e.target.value)} />
              </label>
              <div className="flex justify-end">
                <button type="submit" className="btn-primary text-xs" disabled={busy}>
                  Save settings
                </button>
              </div>
            </form>

            <div className="panel grid gap-3 content-start">
              <h2 className="text-base font-semibold">Assign staff ({detail.staff.length})</h2>
              <form onSubmit={assignStaff} className="flex flex-wrap gap-2">
                <select
                  value={assignMemberId}
                  onChange={(e) => setAssignMemberId(e.target.value)}
                  className="text-xs flex-1 min-w-40"
                >
                  <option value="">Select staff member...</option>
                  {schoolStaff.map((s) => (
                    <option key={s.member_id} value={s.member_id}>
                      {s.name} ({s.roles.join(", ")})
                    </option>
                  ))}
                </select>
                <select
                  value={assignRole}
                  onChange={(e) => setAssignRole(e.target.value as typeof assignRole)}
                  className="text-xs"
                >
                  <option value="instructor">Instructor</option>
                  <option value="office">Office</option>
                  <option value="branch_manager">Branch manager</option>
                  <option value="mechanic">Mechanic</option>
                </select>
                <button type="submit" className="btn-primary text-xs" disabled={busy || !assignMemberId}>
                  Assign
                </button>
              </form>
              <div className="overflow-x-auto max-h-60">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted">
                      <th className="py-1.5 pr-2">Name</th>
                      <th className="py-1.5 pr-2">Email</th>
                      <th className="py-1.5">Role</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.staff.map((s) => (
                      <tr key={s.member_id} className="border-b border-border">
                        <td className="py-1.5 pr-2 font-medium">{s.name}</td>
                        <td className="py-1.5 pr-2 text-muted">{s.email}</td>
                        <td className="py-1.5 capitalize">{s.branch_role.replace("_", " ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="panel grid gap-3 content-start">
              <h2 className="text-base font-semibold">Fleet &amp; vehicle transfers ({detail.vehicles.length})</h2>
              <form onSubmit={assignVehicle} className="flex flex-wrap gap-2">
                <select
                  value={assignVehicleId}
                  onChange={(e) => setAssignVehicleId(e.target.value)}
                  className="text-xs flex-1"
                >
                  <option value="">Assign existing vehicle to this branch...</option>
                  {schoolVehicles
                    .filter((v) => v.branch_id !== id)
                    .map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.fleet_code} · {v.registration_number} ({v.manufacturer} {v.model})
                      </option>
                    ))}
                </select>
                <button type="submit" className="btn-secondary text-xs" disabled={busy || !assignVehicleId}>
                  Assign here
                </button>
              </form>
              <form onSubmit={transferVehicle} className="flex flex-wrap gap-2">
                <select
                  value={transferVehicleId}
                  onChange={(e) => setTransferVehicleId(e.target.value)}
                  className="text-xs flex-1"
                >
                  <option value="">Transfer vehicle out...</option>
                  {detail.vehicles.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.fleet_code} · {v.registration_number}
                    </option>
                  ))}
                </select>
                <select
                  value={transferTargetBranch}
                  onChange={(e) => setTransferTargetBranch(e.target.value)}
                  className="text-xs"
                >
                  <option value="">To branch...</option>
                  {otherBranches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
                <button type="submit" className="btn-primary text-xs" disabled={busy || !transferVehicleId || !transferTargetBranch}>
                  Transfer
                </button>
              </form>
              <div className="overflow-x-auto max-h-56">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted">
                      <th className="py-1.5 pr-2">Fleet code</th>
                      <th className="py-1.5 pr-2">Reg #</th>
                      <th className="py-1.5 pr-2">Model</th>
                      <th className="py-1.5">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.vehicles.map((v) => (
                      <tr key={v.id} className="border-b border-border">
                        <td className="py-1.5 pr-2 font-medium">{v.fleet_code}</td>
                        <td className="py-1.5 pr-2">{v.registration_number}</td>
                        <td className="py-1.5 pr-2">{v.manufacturer} {v.model}</td>
                        <td className="py-1.5">{v.operational_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="panel grid gap-3 content-start">
              <h2 className="text-base font-semibold">Transfer learner enrollment here</h2>
              <form onSubmit={transferEnrollment} className="grid gap-2">
                <select
                  value={transferEnrollmentId}
                  onChange={(e) => setTransferEnrollmentId(e.target.value)}
                  className="text-xs"
                >
                  <option value="">Select enrollment from another branch...</option>
                  {schoolEnrollments
                    .filter((e) => e.branch_id !== id)
                    .map((e) => (
                      <option key={e.id} value={e.id}>
                        {e.enrollment_number} · {e.learner_name} ({e.status})
                      </option>
                    ))}
                </select>
                <div className="flex gap-2">
                  <input
                    value={transferEnrollmentReason}
                    onChange={(e) => setTransferEnrollmentReason(e.target.value)}
                    placeholder="Transfer reason..."
                    className="text-xs flex-1"
                  />
                  <button type="submit" className="btn-primary text-xs" disabled={busy || !transferEnrollmentId}>
                    Transfer learner
                  </button>
                </div>
              </form>
              <h3 className="text-sm font-semibold pt-2">Recent vehicle transfers</h3>
              <div className="grid gap-1.5 text-xs max-h-48 overflow-y-auto">
                {detail.recent_transfers.length === 0 ? (
                  <p className="text-muted">No recent transfers for this branch.</p>
                ) : (
                  detail.recent_transfers.map((t) => (
                    <div key={t.id} className="border-b border-border pb-1.5 flex justify-between gap-2">
                      <span>{t.notes || "Vehicle branch transfer"}</span>
                      <span className="text-muted">{t.created.slice(0, 10)}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
