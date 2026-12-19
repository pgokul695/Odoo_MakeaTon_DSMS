"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Copy, Download, Plus, QrCode, RefreshCw } from "lucide-react";
import QRCode from "qrcode";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable, type DataColumn } from "../../../components/ui/DataTable";
import { Dialog } from "../../../components/ui/Dialog";
import { FormField } from "../../../components/ui/FormLayout";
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
  created: string;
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
  const roles = new Set(school?.roles ?? []);
  const isStaff = roles.has("owner") || roles.has("admin") || roles.has("office");

  const table = useServerTable<ReferralItem>({
    endpoint: school ? `/schools/${school.id}/referrals/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "created",
    defaultSortDir: "desc",
  });

  const [stats, setStats] = useState<ReferralStats | null>(null);
  const [creating, setCreating] = useState(false);
  const [mode, setMode] = useState<"auto" | "custom">("auto");
  const [label, setLabel] = useState("");
  const [word, setWord] = useState("");
  const [number, setNumber] = useState("");
  const [randomKey, setRandomKey] = useState("");
  const [qrItem, setQrItem] = useState<ReferralItem | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadStats = useCallback(() => {
    if (!school) return;
    api<ReferralStats>(`/schools/${school.id}/referrals/stats`)
      .then(setStats)
      .catch((e) => setError((e as Error).message));
  }, [school]);

  const fetchPreviewKey = useCallback(
    async (targetMode: "auto" | "custom") => {
      if (!school) return;
      try {
        const res = await api<{ random_key: string }>(
          `/schools/${school.id}/referrals/preview-key?mode=${targetMode}`,
        );
        setRandomKey(res.random_key);
      } catch {
        setRandomKey("");
      }
    },
    [school],
  );

  useEffect(() => {
    if (!school) return;
    const t = setTimeout(() => loadStats(), 0);
    return () => clearTimeout(t);
  }, [school, loadStats]);

  useEffect(() => {
    if (!qrItem) return;
    const url = `${window.location.origin}/r/${qrItem.code}`;
    QRCode.toDataURL(url, { width: 260, margin: 2 })
      .then(setQrDataUrl)
      .catch(() => setQrDataUrl(""));
  }, [qrItem]);

  if (!school) return null;

  const normalizedWord = word
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 24);
  const cleanNumber = number.replace(/\D/g, "").slice(0, 8);
  const previewCode =
    mode === "auto"
      ? randomKey || "generating…"
      : [normalizedWord || "word", randomKey || "xxxxxx", ...(cleanNumber ? [cleanNumber] : [])].join("-");

  function openCreate() {
    setMode("auto");
    setLabel("");
    setWord("");
    setNumber("");
    setError("");
    setCreating(true);
    void fetchPreviewKey("auto");
  }

  async function createCode(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/referrals`, {
        label: label.trim(),
        mode,
        word: mode === "custom" ? word : null,
        number: mode === "custom" && cleanNumber ? cleanNumber : null,
        random_key: randomKey || null,
        source_type: mode === "custom" ? "campaign" : undefined,
      });
      setCreating(false);
      table.refresh();
      loadStats();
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
      await api(`/schools/${school.id}/referrals/${item.id}`, { active: !item.active }, "PATCH");
      table.refresh();
      loadStats();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const columns: DataColumn<ReferralItem>[] = [
    {
      key: "code",
      header: "Code",
      sortKey: "code",
      cell: (r) => (
        <div>
          <span className="font-mono font-semibold text-xs">{r.code}</span>
          <div className="text-xs text-muted">{r.label}</div>
        </div>
      ),
    },
    { key: "owner", header: "Referrer", cell: (r) => r.owner_name },
    {
      key: "source",
      header: "Source",
      cell: (r) => r.source_type.replaceAll("_", " "),
    },
    {
      key: "created",
      header: "Created",
      sortKey: "created",
      cell: (r) => <span className="text-xs text-muted">{new Date(r.created).toLocaleDateString()}</span>,
    },
    {
      key: "enquiries",
      header: "Enquiries",
      cell: (r) => (
        <Link href="/enquiries?source=referral" className="text-xs underline hover:text-primary">
          {r.attributed_enquiries}
        </Link>
      ),
    },
    {
      key: "converted",
      header: "Converted",
      cell: (r) => (
        <Link href="/enrollments" className="text-xs underline hover:text-primary">
          {r.converted_enrollments} ({Math.round(r.conversion_rate * 100)}%)
        </Link>
      ),
    },
    {
      key: "status",
      header: "Status",
      cell: (r) => <StatusBadge status={r.active ? "active" : "inactive"} />,
    },
    {
      key: "actions",
      header: "Actions",
      cell: (r) => (
        <div className="flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            className="btn-secondary text-xs inline-flex items-center gap-1"
            onClick={() => {
              const url = `${window.location.origin}/r/${r.code}`;
              void navigator.clipboard.writeText(url);
              setCopiedId(r.id);
              setTimeout(() => setCopiedId(null), 1500);
            }}
          >
            <Copy size={12} /> {copiedId === r.id ? "Copied" : "Copy link"}
          </button>
          <button type="button" className="btn-secondary text-xs" onClick={() => setQrItem(r)}>
            <QrCode size={12} className="inline mr-1" /> QR
          </button>
          <button
            type="button"
            className="btn-secondary text-xs"
            disabled={busy}
            onClick={() => void toggleActive(r)}
          >
            {r.active ? "Disable" : "Enable"}
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Referrals</h1>
          <p className="text-sm text-muted mt-0.5">
            Trackable referral links with backend-generated random identifiers.
          </p>
        </div>
        <button type="button" className="btn-primary text-xs inline-flex items-center gap-1.5" onClick={openCreate}>
          <Plus size={14} /> Create referral
        </button>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="panel py-3">
            <div className="text-xs text-muted">Active links</div>
            <div className="text-xl font-bold">{stats.active_links}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Attributed enquiries</div>
            <div className="text-xl font-bold">{stats.total_attributed_enquiries}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Converted enquiries</div>
            <div className="text-xl font-bold">{stats.converted_enquiries}</div>
          </div>
          <div className="panel py-3">
            <div className="text-xs text-muted">Conversion rate</div>
            <div className="text-xl font-bold">{Math.round(stats.conversion_rate * 100)}%</div>
          </div>
        </div>
      )}

      <DataTable
        rows={table.rows}
        columns={columns}
        rowKey={(r) => r.id}
        total={table.total}
        page={table.page}
        pageSize={table.pageSize}
        onPageChange={table.setPage}
        onPageSizeChange={table.setPageSize}
        search={table.searchInput}
        onSearchChange={table.setSearchInput}
        searchPlaceholder="Search referral code, label, or referrer..."
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRefresh={() => {
          table.refresh();
          loadStats();
        }}
        emptyTitle="No referral links created yet"
      />

      {/* Create Referral Dialog */}
      <Dialog open={creating} title="Create referral link" size="md" onClose={() => setCreating(false)}>
        <form onSubmit={createCode} className="grid gap-4">
          {isStaff && (
            <div className="flex gap-2">
              <button
                type="button"
                className={mode === "auto" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                onClick={() => {
                  setMode("auto");
                  void fetchPreviewKey("auto");
                }}
              >
                Automatic random code
              </button>
              <button
                type="button"
                className={mode === "custom" ? "btn-primary text-xs" : "btn-secondary text-xs"}
                onClick={() => {
                  setMode("custom");
                  void fetchPreviewKey("custom");
                }}
              >
                Custom campaign code
              </button>
            </div>
          )}

          <FormField label="Referral name / label" required>
            <input
              required
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="e.g. Summer College Drive"
            />
          </FormField>

          {mode === "custom" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <FormField label="Short word or campaign" required hint="Letters & numbers only">
                <input
                  required
                  value={word}
                  onChange={(e) => setWord(e.target.value)}
                  placeholder="college"
                />
              </FormField>
              <FormField label="Optional number" hint="Label suffix only">
                <input
                  value={number}
                  onChange={(e) => setNumber(e.target.value)}
                  placeholder="26"
                />
              </FormField>
            </div>
          )}

          <div className="p-3 rounded-lg bg-[var(--surface-hover)] border border-[var(--border)] grid gap-2">
            <div className="flex items-center justify-between text-xs text-muted">
              <span>Backend-generated code preview (random key locked)</span>
              <button
                type="button"
                className="btn-secondary text-xs px-2 py-0.5 inline-flex items-center gap-1"
                onClick={() => void fetchPreviewKey(mode)}
              >
                <RefreshCw size={11} /> Regenerate
              </button>
            </div>
            <div className="font-mono text-sm font-bold">{previewCode}</div>
          </div>

          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-sm" onClick={() => setCreating(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              {busy ? "Creating…" : "Create referral"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* QR Dialog */}
      <Dialog open={Boolean(qrItem)} title={`Share referral: ${qrItem?.code || ""}`} onClose={() => setQrItem(null)}>
        {qrItem && (
          <div className="grid gap-3 text-center">
            <p className="text-xs text-muted font-mono break-all">
              {typeof window !== "undefined" ? `${window.location.origin}/r/${qrItem.code}` : `/r/${qrItem.code}`}
            </p>
            {qrDataUrl && (
              <div className="grid place-items-center gap-2 p-3 rounded bg-white">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={qrDataUrl} alt={`QR for ${qrItem.code}`} className="w-48 h-48" />
                <a href={qrDataUrl} download={`referral-${qrItem.code}.png`} className="btn-primary text-xs inline-flex items-center gap-1">
                  <Download size={13} /> Download QR PNG
                </a>
              </div>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
