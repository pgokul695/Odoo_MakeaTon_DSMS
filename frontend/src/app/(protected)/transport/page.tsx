"use client";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ExternalLink, RefreshCw } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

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
  const [records, setRecords] = useState<TransportRecord[] | null>(null);
  const [tab, setTab] = useState<"vahan" | "sarathi" | "echallan">("vahan");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const allowed = school?.permissions.includes("transport.read");

  const loadRecords = useCallback(async () => {
    if (!school || !allowed) return;
    try {
      const [h, r] = await Promise.all([
        api<HealthStatus>(`/schools/${school.id}/transport/health`),
        api<{ items: TransportRecord[] }>(
          `/schools/${school.id}/transport/records`,
        ),
      ]);
      setHealth(h);
      setRecords(r.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, allowed]);

  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    Promise.all([
      api<HealthStatus>(`/schools/${school.id}/transport/health`),
      api<{ items: TransportRecord[] }>(
        `/schools/${school.id}/transport/records`,
      ),
    ])
      .then(([h, r]) => {
        if (!alive) return;
        setHealth(h);
        setRecords(r.items);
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

      <section className="panel grid gap-3">
        <h2>Imported & reconciled records</h2>
        {records === null ? (
          <p className="text-sm text-muted">Loading records…</p>
        ) : records.length === 0 ? (
          <p className="text-sm text-muted">
            No transport records imported yet. Run a lookup above.
          </p>
        ) : (
          records.map((rec) => (
            <div key={rec.id} className="row first:border-t-0 first:mt-0">
              <div className="flex-1 min-w-52">
                <div className="flex flex-wrap items-center gap-2">
                  <strong>{rec.external_key}</strong>
                  <span className="badge off">
                    {rec.record_type.replaceAll("_", " ")}
                  </span>
                  {rec.synthetic && <span className="badge off">Synthetic</span>}
                </div>
                <p className="text-xs text-muted mt-1">
                  Source: {rec.source_type} · Synced{" "}
                  {new Date(rec.last_synced_at).toLocaleString("en-IN", {
                    timeZone: school.timezone,
                  })}
                </p>
              </div>
              <span className="badge">
                {rec.review_status.replaceAll("_", " ")}
              </span>
              {rec.review_status === "PENDING_REVIEW" && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    className="action text-xs"
                    onClick={() => reviewRecord(rec.id, "ACCEPTED")}
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    className="action text-xs text-[var(--error)]"
                    onClick={() => reviewRecord(rec.id, "REJECTED")}
                  >
                    Reject
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </section>
    </div>
  );
}
