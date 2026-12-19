"use client";
import { useCallback, useEffect, useState } from "react";
import { Copy, Plus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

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
  const table = useServerTable<ReferralItem>({
    endpoint: school ? `/schools/${school.id}/referrals/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "created",
    defaultSortDir: "desc",
  });
  const [stats, setStats] = useState<ReferralStats | null>(null);
  const [creating, setCreating] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!school) return;
    setError("");
    table.refresh();
    try {
      const statsRes = await api<ReferralStats>(`/schools/${school.id}/referrals/stats`);
      setStats(statsRes);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, table]);

  useEffect(() => {
    if (!school) return;
    let alive = true;
    api<ReferralStats>(`/schools/${school.id}/referrals/stats`)
      .then((statsRes) => alive && setStats(statsRes))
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

      <DataTable
        rows={table.rows}
        rowKey={(r) => r.id}
        total={table.total}
        page={table.page}
        pageSize={table.pageSize}
        onPageChange={table.setPage}
        onPageSizeChange={table.setPageSize}
        search={table.searchInput}
        onSearchChange={table.setSearchInput}
        searchPlaceholder="Search referral code, label, or owner…"
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRetry={table.refresh}
        onRefresh={table.refresh}
        columns={[
          {
            key: "code",
            header: "Code",
            sortKey: "code",
            hideable: false,
            cell: (r) => <span className="font-semibold">{r.code}</span>,
          },
          {
            key: "label",
            header: "Label",
            sortKey: "label",
            cell: (r) => (
              <div>
                <div>{r.label}</div>
                <div className="text-xs text-muted">{r.owner_name} ({r.source_type})</div>
              </div>
            ),
          },
          {
            key: "status",
            header: "Status",
            cell: (r) => <StatusBadge status={r.active ? "ACTIVE" : "INACTIVE"} />,
          },
          {
            key: "actions",
            header: "",
            hideable: false,
            cell: (r) => (
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={() => {
                    const link = `${location.origin}/register?school=${school.slug}&ref=${r.code}`;
                    navigator.clipboard?.writeText(link).catch(() => {});
                    setCopiedId(r.id);
                    setTimeout(() => setCopiedId(null), 2000);
                  }}
                >
                  <Copy size={13} aria-hidden />
                  {copiedId === r.id ? "Copied" : "Copy link"}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  className="btn-quiet text-xs"
                  onClick={() => toggleActive(r)}
                >
                  {r.active ? "Disable" : "Enable"}
                </button>
              </div>
            ),
          },
        ]}
      />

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
