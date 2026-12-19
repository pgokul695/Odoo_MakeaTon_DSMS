"use client";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { UserCheck } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { LearnerSummary, api } from "../../../lib/api";

type GuardianRow = {
  parent_id: string;
  name: string;
  active: boolean;
};

export default function LearnersPage() {
  const searchParams = useSearchParams();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [learners, setLearners] = useState<LearnerSummary[] | null>(null);
  const [selected, setSelected] = useState<LearnerSummary | null>(null);
  const [guardians, setGuardians] = useState<GuardianRow[]>([]);
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const selectedParam = searchParams.get("selected");

  useEffect(() => {
    if (!school) return;
    let alive = true;
    api<LearnerSummary[]>(`/schools/${school.id}/learners`)
      .then((rows) => {
        if (!alive) return;
        setLearners(rows);
        if (selectedParam) {
          const match = rows.find((r) => r.id === selectedParam);
          if (match) openDrawer(match, school.id);
        }
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, selectedParam]);

  async function openDrawer(learner: LearnerSummary, schoolId: string) {
    setSelected(learner);
    setDisplayName(learner.name);
    setGuardians([]);
    try {
      const g = await api<GuardianRow[]>(
        `/schools/${schoolId}/learners/${learner.id}/guardians`,
      );
      setGuardians(g);
    } catch {
      setGuardians([]);
    }
  }

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    if (!school || !selected) return;
    setSaving(true);
    setError("");
    try {
      await api(
        `/schools/${school.id}/profiles/${selected.id}`,
        { name: displayName },
        "PATCH",
      );
      const updated = await api<LearnerSummary[]>(
        `/schools/${school.id}/learners`,
      );
      setLearners(updated);
      setSelected(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  if (!school) return null;

  return (
    <div className="grid gap-5">
      <div>
        <h1>Learners</h1>
        <p className="text-sm text-muted mt-1">
          Permitted learner profiles visible to your current role at {school.name}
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
                onClick={() => openDrawer(l, school.id)}
              >
                View profile
              </button>
            </div>
          ))
        )}
      </section>

      <Drawer
        open={Boolean(selected)}
        title={selected?.name || "Learner profile"}
        description="Scoped learner details and linked guardians"
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="grid gap-6">
            <form onSubmit={saveProfile} className="grid gap-3">
              <label>
                Display name
                <input
                  required
                  maxLength={100}
                  disabled={!selected.can_edit || saving}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </label>
              {selected.can_edit && (
                <button type="submit" disabled={saving} className="btn">
                  Save display name
                </button>
              )}
            </form>

            <div className="grid gap-2 border-t border-border pt-4">
              <h3 className="text-base">Linked guardians</h3>
              {guardians.length === 0 ? (
                <p className="text-sm text-muted">
                  No active guardian links for this learner.
                </p>
              ) : (
                guardians.map((g) => (
                  <div
                    key={g.parent_id}
                    className="flex items-center gap-2 p-2.5 rounded-xl bg-secondary border border-border"
                  >
                    <UserCheck size={16} className="text-primary" aria-hidden />
                    <span className="text-sm font-medium">{g.name}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
