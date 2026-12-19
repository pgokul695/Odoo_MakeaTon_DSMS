"use client";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { FileUp, UserCheck } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { LearnerSummary, Member, api } from "../../../lib/api";

type LearnerProfile = {
  id: string;
  name: string;
  account_name: string;
  learner_code: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  preferred_contact: string;
  vehicle_interest: string | null;
  learner_licence_status: string;
  driving_licence_status: string;
  pickup_required: boolean;
  pickup_address: string | null;
  instructor_id: string | null;
  notes: string | null;
  can_edit: boolean;
  can_assign_instructor: boolean;
};

type GuardianRow = {
  parent_id: string;
  name: string;
  email: string;
  relationship_type: string;
  can_view_documents: boolean;
};

type DocRow = {
  id: string;
  category: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  review_status: string;
  review_remarks: string | null;
};

type InstructorOpt = { id: string; name: string };

export default function LearnersPage() {
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [learners, setLearners] = useState<LearnerSummary[] | null>(null);
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [guardians, setGuardians] = useState<GuardianRow[]>([]);
  const [docs, setDocs] = useState<DocRow[]>([]);
  const [instructors, setInstructors] = useState<InstructorOpt[]>([]);
  const [parentCandidates, setParentCandidates] = useState<Member[]>([]);
  const [docCategory, setDocCategory] = useState("identity_proof");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const selectedParam = searchParams.get("selected");
  const canReviewDocs = school?.permissions.includes("documents.review");
  const canManageGuardians =
    school?.permissions.includes("guardians.manage.any") ||
    school?.permissions.includes("guardians.manage.self");

  const openDrawer = useCallback(
    async (learnerId: string, schoolId: string) => {
      setError("");
      try {
        const prof = await api<LearnerProfile>(
          `/schools/${schoolId}/learners/${learnerId}`,
        );
        setProfile(prof);
        const [g, d] = await Promise.all([
          api<GuardianRow[]>(
            `/schools/${schoolId}/learners/${learnerId}/guardians`,
          ).catch(() => []),
          api<{ items: DocRow[] }>(
            `/schools/${schoolId}/documents?learner_id=${learnerId}`,
          )
            .then((r) => r.items)
            .catch(() => []),
        ]);
        setGuardians(g);
        setDocs(d);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [],
  );

  useEffect(() => {
    if (!school) return;
    let alive = true;
    api<LearnerSummary[]>(`/schools/${school.id}/learners`)
      .then((rows) => {
        if (!alive) return;
        setLearners(rows);
        if (selectedParam && rows.some((r) => r.id === selectedParam)) {
          openDrawer(selectedParam, school.id);
        }
      })
      .catch((e) => alive && setError((e as Error).message));

    if (school.permissions.includes("instructors.read")) {
      api<InstructorOpt[]>(`/schools/${school.id}/instructors`)
        .then((rows) => alive && setInstructors(rows))
        .catch(() => {});
    }
    if (school.permissions.includes("members.manage")) {
      api<Member[]>(`/schools/${school.id}/members`)
        .then(
          (rows) =>
            alive &&
            setParentCandidates(rows.filter((m) => m.roles.includes("parent"))),
        )
        .catch(() => {});
    }
    return () => {
      alive = false;
    };
  }, [school, selectedParam, openDrawer]);

  if (!school) return null;

  async function saveProfile(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setSaving(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const instId = String(fd.get("instructor_id") || "").trim();
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}`,
        {
          display_name: String(fd.get("display_name") || profile.name),
          phone: String(fd.get("phone") || "") || null,
          vehicle_interest: String(fd.get("vehicle_interest") || "") || null,
          learner_licence_status: String(
            fd.get("learner_licence_status") || "none",
          ),
          pickup_required: fd.get("pickup_required") === "on",
          pickup_address: String(fd.get("pickup_address") || "") || null,
          ...(profile.can_assign_instructor
            ? { instructor_id: instId || null }
            : {}),
        },
        "PATCH",
      );
      const updated = await api<LearnerSummary[]>(
        `/schools/${school.id}/learners`,
      );
      setLearners(updated);
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function linkParent(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !profile) return;
    setSaving(true);
    const fd = new FormData(e.currentTarget);
    const parentId = String(fd.get("parent_id") || "");
    if (!parentId) return;
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}/guardians/${parentId}`,
        {
          active: true,
          relationship_type: String(fd.get("relationship_type") || "parent"),
          can_view_documents: fd.get("can_view_documents") === "on",
        },
        "PUT",
      );
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function revokeParent(parentId: string) {
    if (!school || !profile) return;
    setSaving(true);
    try {
      await api(
        `/schools/${school.id}/learners/${profile.id}/guardians/${parentId}`,
        { active: false },
        "PUT",
      );
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function uploadFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !school || !profile) return;
    setSaving(true);
    setError("");
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      await api(`/schools/${school.id}/documents`, {
        learner_id: profile.id,
        category: docCategory,
        filename: file.name,
        mime_type: file.type || "application/octet-stream",
        content_base64: btoa(binary),
      });
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
      e.target.value = "";
    }
  }

  async function reviewDoc(docId: string, status: string) {
    if (!school || !profile) return;
    setSaving(true);
    try {
      await api(`/schools/${school.id}/documents/${docId}/review`, {
        status,
      });
      await openDrawer(profile.id, school.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const apiBase =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  return (
    <div className="grid gap-5">
      <div>
        <h1>Learners</h1>
        <p className="text-sm text-muted mt-1">
          Permitted learner profiles, guardians, and documents at {school.name}
        </p>
      </div>

      {error && <p role="alert">{error}</p>}

      <section className="panel">
        {learners === null ? (
          <p className="text-sm text-muted">Loading learners…</p>
        ) : learners.length === 0 ? (
          <p className="text-sm text-muted">
            No learner profiles are currently assigned or linked to your account.
          </p>
        ) : (
          learners.map((l) => (
            <div key={l.id} className="row first:border-t-0 first:mt-0">
              <div className="flex-1 min-w-44">
                <strong>{l.name}</strong>
                {l.name !== l.account_name && (
                  <p className="text-xs text-muted">Account: {l.account_name}</p>
                )}
              </div>
              <button
                type="button"
                className="action min-h-11 px-3"
                onClick={() => openDrawer(l.id, school.id)}
              >
                Open workspace
              </button>
            </div>
          ))
        )}
      </section>

      <Drawer
        open={Boolean(profile)}
        title={profile?.name || "Learner profile"}
        description={
          profile?.learner_code
            ? `ID: ${profile.learner_code}`
            : "Scoped learner details, guardians, and documents"
        }
        onClose={() => setProfile(null)}
      >
        {profile && (
          <div className="grid gap-6">
            <form onSubmit={saveProfile} className="grid gap-3">
              <label>
                Display name
                <input
                  required
                  name="display_name"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.name}
                />
              </label>
              <label>
                Phone
                <input
                  name="phone"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.phone || ""}
                />
              </label>
              <label>
                Vehicle interest
                <input
                  name="vehicle_interest"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.vehicle_interest || ""}
                  placeholder="car / two_wheeler"
                />
              </label>
              <label>
                Learner licence status
                <select
                  name="learner_licence_status"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.learner_licence_status}
                >
                  <option value="none">None</option>
                  <option value="applied">Applied</option>
                  <option value="active">Active</option>
                  <option value="expired">Expired</option>
                </select>
              </label>
              {profile.can_assign_instructor && instructors.length > 0 && (
                <label>
                  Assigned instructor
                  <select
                    name="instructor_id"
                    disabled={saving}
                    defaultValue={profile.instructor_id || ""}
                  >
                    <option value="">Unassigned</option>
                    {instructors.map((inst) => (
                      <option key={inst.id} value={inst.id}>
                        {inst.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  name="pickup_required"
                  disabled={!profile.can_edit || saving}
                  defaultChecked={profile.pickup_required}
                  className="size-4 min-h-0 w-4 mt-0"
                />
                Pick-up required
              </label>
              <label>
                Pick-up address
                <input
                  name="pickup_address"
                  disabled={!profile.can_edit || saving}
                  defaultValue={profile.pickup_address || ""}
                />
              </label>
              {profile.can_edit && (
                <button type="submit" disabled={saving} className="btn">
                  Save profile
                </button>
              )}
            </form>

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-base">Linked guardians</h3>
              {guardians.length === 0 ? (
                <p className="text-sm text-muted">
                  No active guardian links for this learner.
                </p>
              ) : (
                guardians.map((g) => (
                  <div
                    key={g.parent_id}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-[var(--card-elevated)] border border-border"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <UserCheck
                        size={16}
                        className="text-primary shrink-0"
                        aria-hidden
                      />
                      <div className="min-w-0">
                        <div className="text-sm font-medium truncate">
                          {g.name} ({g.relationship_type})
                        </div>
                        <div className="text-xs text-muted">
                          Docs: {g.can_view_documents ? "Allowed" : "Restricted"}
                        </div>
                      </div>
                    </div>
                    {canManageGuardians && (
                      <button
                        type="button"
                        disabled={saving}
                        className="action text-xs text-[var(--error)]"
                        onClick={() => revokeParent(g.parent_id)}
                      >
                        Revoke
                      </button>
                    )}
                  </div>
                ))
              )}

              {canManageGuardians && parentCandidates.length > 0 && (
                <form onSubmit={linkParent} className="grid gap-2 pt-1">
                  <select name="parent_id" required>
                    <option value="">Select parent account…</option>
                    {parentCandidates.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.email})
                      </option>
                    ))}
                  </select>
                  <select name="relationship_type" defaultValue="parent">
                    <option value="parent">Parent</option>
                    <option value="guardian">Guardian</option>
                    <option value="sponsor">Sponsor</option>
                    <option value="representative">Representative</option>
                  </select>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      name="can_view_documents"
                      className="size-4 min-h-0 w-4 mt-0"
                    />
                    Allow document access
                  </label>
                  <button type="submit" disabled={saving} className="action text-left">
                    + Link parent / guardian
                  </button>
                </form>
              )}
            </div>

            <div className="grid gap-3 border-t border-border pt-4">
              <h3 className="text-base">Documents</h3>
              {docs.map((d) => (
                <div
                  key={d.id}
                  className="grid gap-2 p-2.5 rounded-xl border border-border text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong className="truncate">{d.original_filename}</strong>
                    <span className="badge">
                      {d.review_status.replaceAll("_", " ")}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <a
                      href={`${apiBase}/schools/${school.id}/documents/${d.id}/download`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Download
                    </a>
                    {canReviewDocs && d.review_status === "PENDING" && (
                      <>
                        <button
                          type="button"
                          className="action text-xs"
                          onClick={() => reviewDoc(d.id, "ACCEPTED")}
                        >
                          Accept
                        </button>
                        <button
                          type="button"
                          className="action text-xs text-[var(--warning)]"
                          onClick={() =>
                            reviewDoc(d.id, "REPLACEMENT_REQUESTED")
                          }
                        >
                          Request replacement
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
              <div className="grid gap-2">
                <select
                  aria-label="Document category"
                  value={docCategory}
                  onChange={(e) => setDocCategory(e.target.value)}
                >
                  <option value="identity_proof">Identity proof</option>
                  <option value="address_proof">Address proof</option>
                  <option value="photograph">Photograph</option>
                  <option value="learner_licence">Learner licence</option>
                  <option value="driving_licence">Driving licence</option>
                  <option value="other">Other</option>
                </select>
                <label className="inline-flex items-center gap-2 action cursor-pointer">
                  <FileUp size={15} aria-hidden />
                  Upload PDF or image (max 5 MB)
                  <input
                    type="file"
                    accept="application/pdf,image/jpeg,image/png,image/webp"
                    disabled={saving}
                    onChange={uploadFile}
                    className="sr-only"
                  />
                </label>
              </div>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
