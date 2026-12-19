"use client";
import { useCallback, useEffect, useState } from "react";
import { Copy, Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Drawer } from "../../../components/ui/Drawer";
import { api } from "../../../lib/api";

type ReferralItem = {
  id: string;
  code: string;
  label: string;
  source_type: string;
  active: boolean;
  owner_name: string;
  attributed_enquiries: number;
  converted_enrollments: number;
  conversion_rate: number;
};

type ReferralStats = {
  active_links: number;
  total_attributed_enquiries: number;
  converted_enquiries: number;
  conversion_rate: number;
};

export default function ReferralsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [items, setItems] = useState<ReferralItem[] | null>(null);
  const [stats, setStats] = useState<ReferralStats | null>(null);
  const [creating, setCreating] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    try {
      const [listRes, statsRes] = await Promise.all([
        api<{ items: ReferralItem[] }>(`/schools/${school.id}/referrals`),
        api<ReferralStats>(`/schools/${school.id}/referrals/stats`),
      ]);
      setItems(listRes.items);
      setStats(statsRes);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    Promise.all([
      api<{ items: ReferralItem[] }>(`/schools/${school.id}/referrals`),
      api<ReferralStats>(`/schools/${school.id}/referrals/stats`),
    ])
      .then(([listRes, statsRes]) => {
        if (!alive) return;
        setItems(listRes.items);
        setStats(statsRes);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school]);

  if (!school) return null;

  async function createCode(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    const code = String(fd.get("code") || "").trim();
    try {
      await api(`/schools/${school.id}/referrals`, {
        label: String(fd.get("label") || ""),
        ...(code ? { code } : {}),
      });
      setCreating(false);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function toggleActive(item: ReferralItem) {
    if (!school) return;
    setBusy(true);
    try {
      await api(
        `/schools/${school.id}/referrals/${item.id}`,
        { active: !item.active },
        "PATCH",
      );
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Referrals</h1>
          <p className="text-sm text-muted mt-1">
            School-scoped referral attribution and conversion tracking.
          </p>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => setCreating(true)}
        >
          <Plus size={17} aria-hidden />
          New referral code
        </button>
      </div>

      {error && <p role="alert">{error}</p>}

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="panel">
            <div className="font-heading text-2xl font-bold">
              {stats.active_links}
            </div>
            <div className="text-xs text-muted">Active codes</div>
          </div>
          <div className="panel">
            <div className="font-heading text-2xl font-bold">
              {stats.total_attributed_enquiries}
            </div>
            <div className="text-xs text-muted">Attributed enquiries</div>
          </div>
          <div className="panel">
            <div className="font-heading text-2xl font-bold text-[var(--accent-2)]">
              {stats.converted_enquiries}
            </div>
            <div className="text-xs text-muted">Converted</div>
          </div>
          <div className="panel">
            <div className="font-heading text-2xl font-bold">
              {Math.round(stats.conversion_rate * 100)}%
            </div>
            <div className="text-xs text-muted">Conversion rate</div>
          </div>
        </div>
      )}

      <section className="panel">
        {items === null ? (
          <p className="text-sm text-muted">Loading referral codes…</p>
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">No referral codes created yet.</p>
        ) : (
          items.map((item) => (
            <div key={item.id} className="row first:border-t-0 first:mt-0">
              <div className="flex-1 min-w-44">
                <div className="flex items-center gap-2">
                  <strong>{item.code}</strong>
                  <span className={item.active ? "badge" : "badge off"}>
                    {item.active ? "Active" : "Inactive"}
                  </span>
                </div>
                <p className="text-sm text-muted">
                  {item.label} · {item.owner_name} ({item.source_type})
                </p>
              </div>
              <div className="text-sm text-muted">
                {item.converted_enrollments} / {item.attributed_enquiries}{" "}
                converted ({Math.round(item.conversion_rate * 100)}%)
              </div>
              <button
                type="button"
                className="action flex items-center gap-1.5 min-h-10 px-2"
                onClick={() => {
                  const link = `${location.origin}/register?school=${school.slug}&ref=${item.code}`;
                  navigator.clipboard?.writeText(link).catch(() => {});
                  setCopiedId(item.id);
                  setTimeout(() => setCopiedId(null), 2000);
                }}
              >
                <Copy size={14} aria-hidden />
                {copiedId === item.id ? "Copied" : "Copy link"}
              </button>
              <button
                type="button"
                disabled={busy}
                className="action min-h-10 px-2"
                onClick={() => toggleActive(item)}
              >
                {item.active ? "Disable" : "Enable"}
              </button>
            </div>
          ))
        )}
      </section>

      <Drawer
        open={creating}
        title="Create referral code"
        description="Leave custom code blank to generate one automatically."
        onClose={() => setCreating(false)}
      >
        <form onSubmit={createCode} className="grid gap-4">
          <label>
            Label
            <input required name="label" placeholder="Summer walk-in campaign" />
          </label>
          <label>
            Custom code (optional)
            <input name="code" maxLength={32} placeholder="ISHA2026" />
          </label>
          <button type="submit" disabled={busy} className="btn">
            Create code
          </button>
        </form>
      </Drawer>
    </div>
  );
}
