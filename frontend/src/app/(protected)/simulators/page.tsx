"use client";

import { useCallback, useEffect, useState } from "react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Dialog } from "../../../components/ui/Dialog";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";

type Bay = {
  id: string;
  code: string;
  name: string;
  vehicle_category: string;
  status: string;
  notes: string | null;
};

type SessionRow = {
  id: string;
  bay_id: string;
  bay_name: string | null;
  bay_code: string | null;
  learner_id: string;
  learner_name: string | null;
  scheduled_start: string;
  scheduled_end: string;
  status: string;
  competency_score: number | null;
};

export default function SimulatorsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const enabled = Boolean(school?.enabled_extensions.includes("simulator"));

  const [bays, setBays] = useState<Bay[]>([]);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showBayDlg, setShowBayDlg] = useState(false);
  const [bayCode, setBayCode] = useState("");
  const [bayName, setBayName] = useState("");
  const [bayCat, setBayCat] = useState("car");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!school || !enabled) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [b, s] = await Promise.all([
        api<{ items: Bay[] }>(`/schools/${school.id}/simulators/bays`),
        api<{ items: SessionRow[] }>(`/schools/${school.id}/simulators/sessions`),
      ]);
      setBays(b.items);
      setSessions(s.items);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [school, enabled]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  async function createBay(e: React.FormEvent) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/simulators/bays`, {
        code: bayCode,
        name: bayName,
        vehicle_category: bayCat,
      });
      setBayCode("");
      setBayName("");
      setShowBayDlg(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!school) return null;
  if (!enabled) {
    return (
      <div className="panel grid gap-2 max-w-2xl">
        <h1>Simulator Management</h1>
        <p className="text-sm text-muted">
          Enable the Simulator Management extension in Settings → Extensions to manage
          simulator bays and training sessions.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Simulator Management</h1>
          <p className="text-sm text-muted">
            Simulator bays, conflict-free session booking, and competency scores.
          </p>
        </div>
        <button type="button" className="btn-primary text-xs" onClick={() => setShowBayDlg(true)}>
          Add simulator bay
        </button>
      </div>

      {error ? <p role="alert">{error}</p> : null}

      <section className="panel grid gap-3">
        <h2 className="text-base font-semibold">Simulator bays ({bays.length})</h2>
        {loading ? (
          <p className="text-sm text-muted">Loading…</p>
        ) : bays.length === 0 ? (
          <p className="text-sm text-muted">No simulator bays registered yet.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {bays.map((b) => (
              <div key={b.id} className="rounded-xl border border-border p-3 grid gap-1 text-sm">
                <div className="flex items-center justify-between">
                  <strong>{b.code}</strong>
                  <StatusBadge status={b.status} />
                </div>
                <span>{b.name}</span>
                <span className="text-xs text-muted">{b.vehicle_category}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="panel grid gap-3">
        <h2 className="text-base font-semibold">Recent simulator sessions ({sessions.length})</h2>
        {sessions.length === 0 ? (
          <p className="text-sm text-muted">No simulator sessions scheduled yet.</p>
        ) : (
          <div className="grid gap-2">
            {sessions.map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-border last:border-0 text-sm"
              >
                <div>
                  <strong>{s.learner_name || "Learner"}</strong> · {s.bay_code || s.bay_name}
                  <div className="text-xs text-muted">
                    {new Date(s.scheduled_start).toLocaleString()} –{" "}
                    {new Date(s.scheduled_end).toLocaleTimeString()}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {s.competency_score != null ? (
                    <span className="badge">Score: {s.competency_score}%</span>
                  ) : null}
                  <StatusBadge status={s.status} />
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <Dialog open={showBayDlg} onClose={() => setShowBayDlg(false)} title="Add simulator bay">
        <form onSubmit={createBay} className="grid gap-3">
          <label className="grid gap-1 text-sm">
            Bay code
            <input required value={bayCode} onChange={(e) => setBayCode(e.target.value)} placeholder="SIM-CAR-01" />
          </label>
          <label className="grid gap-1 text-sm">
            Bay name
            <input required value={bayName} onChange={(e) => setBayName(e.target.value)} placeholder="Car Simulator Bay 1" />
          </label>
          <label className="grid gap-1 text-sm">
            Category
            <select value={bayCat} onChange={(e) => setBayCat(e.target.value)}>
              <option value="car">Car</option>
              <option value="two_wheeler">Two-wheeler</option>
              <option value="heavy_vehicle">Heavy vehicle</option>
            </select>
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setShowBayDlg(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={busy}>
              {busy ? "Saving…" : "Save bay"}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
