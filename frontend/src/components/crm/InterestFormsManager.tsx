"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Archive,
  Copy,
  Download,
  ExternalLink,
  Eye,
  Globe,
  Plus,
  QrCode,
  Share2,
} from "lucide-react";
import QRCode from "qrcode";
import { useWorkspace } from "../WorkspaceContext";
import { DataTable, type DataColumn } from "../ui/DataTable";
import { Dialog } from "../ui/Dialog";
import { FormField } from "../ui/FormLayout";
import { StatusBadge } from "../ui/StatusBadge";
import { api } from "../../lib/api";
import { useServerTable } from "../../lib/useServerTable";

type FormFieldCfg = {
  key: string;
  label: string;
  enabled: boolean;
  required: boolean;
  order: number;
  hint: string;
};

type InterestFormRow = {
  id: string;
  slug: string;
  title: string;
  introduction: string | null;
  success_message: string;
  status: "draft" | "published" | "archived";
  campaign_name: string | null;
  source_tag: string;
  eligible_course_ids: string[];
  fields_config: FormFieldCfg[];
  require_consent: boolean;
  consent_text: string;
  published_version: number;
  submission_count: number;
  converted_count: number;
  conversion_rate: number;
  last_submission_at: string | null;
  updated: string;
};

type SubmissionRow = {
  id: string;
  form_version: number;
  enquiry_id: string | null;
  duplicate_of_enquiry_id: string | null;
  submitted_payload: Record<string, string | null>;
  acknowledgement_sent: boolean;
  created: string;
};

export function InterestFormsManager() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const table = useServerTable<InterestFormRow>({
    endpoint: school ? `/schools/${school.id}/interest-forms/paged` : null,
    schoolId: school?.id,
    defaultSortBy: "updated",
    defaultSortDir: "desc",
    initialFilters: { status: "all" },
  });

  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<InterestFormRow | null>(null);
  const [shareForm, setShareForm] = useState<InterestFormRow | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [subsForm, setSubsForm] = useState<InterestFormRow | null>(null);
  const [submissions, setSubmissions] = useState<SubmissionRow[]>([]);
  const [previewForm, setPreviewForm] = useState<InterestFormRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const publicUrl = useCallback(
    (f: InterestFormRow) => {
      if (!school) return "";
      const origin =
        typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";
      return `${origin}/interest/${school.slug}/${f.slug}`;
    },
    [school],
  );

  useEffect(() => {
    if (!shareForm) return;
    const url = publicUrl(shareForm);
    QRCode.toDataURL(url, { width: 260, margin: 2 })
      .then(setQrDataUrl)
      .catch(() => setQrDataUrl(""));
  }, [shareForm, publicUrl]);

  if (!school) return null;

  async function createForm(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/schools/${school.id}/interest-forms`, {
        title: String(fd.get("title") || "").trim(),
        slug: String(fd.get("slug") || "").trim().toLowerCase(),
        introduction: String(fd.get("introduction") || "").trim() || null,
        campaign_name: String(fd.get("campaign_name") || "").trim() || null,
        success_message:
          String(fd.get("success_message") || "").trim() ||
          "Thank you! Our admissions team will contact you shortly.",
      });
      setShowCreate(false);
      setNotice("Interest form created as draft.");
      table.refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!school || !editing) return;
    setBusy(true);
    setError("");
    const fd = new FormData(e.currentTarget);
    try {
      await api(
        `/schools/${school.id}/interest-forms/${editing.id}`,
        {
          title: String(fd.get("title") || "").trim(),
          introduction: String(fd.get("introduction") || "").trim() || null,
          campaign_name: String(fd.get("campaign_name") || "").trim() || null,
          success_message: String(fd.get("success_message") || "").trim(),
          fields_config: editing.fields_config,
        },
        "PATCH",
      );
      setEditing(null);
      setNotice("Form configuration saved.");
      table.refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function formAction(
    id: string,
    action: "publish" | "unpublish" | "archive" | "duplicate",
  ) {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      await api(`/schools/${school.id}/interest-forms/${id}/${action}`, {});
      setNotice(`Form ${action}ed.`);
      table.refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function openSubmissions(f: InterestFormRow) {
    if (!school) return;
    setSubsForm(f);
    try {
      const res = await api<{ items: SubmissionRow[] }>(
        `/schools/${school.id}/interest-forms/${f.id}/submissions/paged?page_size=25`,
      );
      setSubmissions(res.items);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const columns: DataColumn<InterestFormRow>[] = [
    {
      key: "title",
      header: "Form",
      sortKey: "title",
      cell: (f) => (
        <div>
          <div className="font-medium">{f.title}</div>
          <div className="text-xs text-muted font-mono">
            /interest/{school.slug}/{f.slug}
          </div>
        </div>
      ),
    },
    {
      key: "campaign",
      header: "Campaign",
      cell: (f) => f.campaign_name || <span className="text-muted">General</span>,
    },
    {
      key: "status",
      header: "Status",
      sortKey: "status",
      cell: (f) => <StatusBadge status={f.status} />,
    },
    {
      key: "submissions",
      header: "Submissions",
      cell: (f) => (
        <button
          type="button"
          className="text-xs underline hover:text-primary"
          onClick={(e) => {
            e.stopPropagation();
            void openSubmissions(f);
          }}
        >
          {f.submission_count} submissions
        </button>
      ),
    },
    {
      key: "conversion",
      header: "Converted",
      cell: (f) => (
        <span className="text-xs">
          {f.converted_count} ({f.conversion_rate}%)
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      cell: (f) => (
        <div className="flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
          <button type="button" className="btn-secondary text-xs" onClick={() => setPreviewForm(f)}>
            <Eye size={12} className="inline mr-1" /> Preview
          </button>
          <button type="button" className="btn-secondary text-xs" onClick={() => setEditing(f)}>
            Configure
          </button>
          {f.status === "published" ? (
            <>
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={() => setShareForm(f)}
              >
                <QrCode size={12} className="inline mr-1" /> Share / QR
              </button>
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={busy}
                onClick={() => void formAction(f.id, "unpublish")}
              >
                Unpublish
              </button>
            </>
          ) : f.status === "draft" ? (
            <button
              type="button"
              className="btn-primary text-xs"
              disabled={busy}
              onClick={() => void formAction(f.id, "publish")}
            >
              <Globe size={12} className="inline mr-1" /> Publish
            </button>
          ) : null}
          <button
            type="button"
            className="btn-secondary text-xs"
            disabled={busy}
            onClick={() => void formAction(f.id, "duplicate")}
          >
            Duplicate
          </button>
          {f.status !== "archived" && (
            <button
              type="button"
              className="btn-secondary text-xs"
              disabled={busy}
              onClick={() => void formAction(f.id, "archive")}
            >
              <Archive size={12} />
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Public Expression of Interest forms</h2>
          <p className="text-xs text-muted">
            Publish shareable enquiry forms and QR codes. Submissions create CRM enquiries directly.
          </p>
        </div>
        <button
          type="button"
          className="btn-primary text-xs inline-flex items-center gap-1.5"
          onClick={() => setShowCreate(true)}
        >
          <Plus size={14} /> New interest form
        </button>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}
      {notice && <div className="panel text-sm border-[var(--primary)]/40">{notice}</div>}

      <DataTable
        rows={table.rows}
        columns={columns}
        rowKey={(f) => f.id}
        total={table.total}
        page={table.page}
        pageSize={table.pageSize}
        onPageChange={table.setPage}
        onPageSizeChange={table.setPageSize}
        search={table.searchInput}
        onSearchChange={table.setSearchInput}
        searchPlaceholder="Search form title, slug, or campaign..."
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        loading={table.loading}
        error={table.error}
        onRefresh={table.refresh}
        emptyTitle="No interest forms created yet"
        filters={
          <select
            value={table.filters.status || "all"}
            onChange={(e) => table.setFilter("status", e.target.value)}
            aria-label="Filter by form status"
          >
            <option value="all">All statuses</option>
            <option value="published">Published</option>
            <option value="draft">Draft</option>
            <option value="archived">Archived</option>
          </select>
        }
      />

      {/* Create Form Dialog */}
      <Dialog open={showCreate} title="Create interest form" size="lg" onClose={() => setShowCreate(false)}>
        <form onSubmit={createForm} className="grid gap-3">
          <FormField label="Form title" required>
            <input name="title" required placeholder="Summer Driving Admissions 2026" />
          </FormField>
          <FormField label="URL slug" required hint="Lowercase letters, numbers, and hyphens only">
            <input name="slug" required placeholder="summer-admissions" pattern="[a-z0-9-]+" />
          </FormField>
          <FormField label="Campaign attribution">
            <input name="campaign_name" placeholder="e.g. College Camp, Instagram May" />
          </FormField>
          <FormField label="Introduction">
            <textarea name="introduction" rows={2} placeholder="Short message shown above the form..." />
          </FormField>
          <FormField label="Confirmation message">
            <input
              name="success_message"
              defaultValue="Thank you! Our admissions team will contact you shortly."
            />
          </FormField>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary text-sm" onClick={() => setShowCreate(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary text-sm" disabled={busy}>
              Create draft
            </button>
          </div>
        </form>
      </Dialog>

      {/* Configure Form Dialog */}
      <Dialog open={Boolean(editing)} title={`Configure: ${editing?.title || ""}`} size="lg" onClose={() => setEditing(null)}>
        {editing && (
          <form onSubmit={saveEdit} className="grid gap-4 max-h-[75vh] overflow-y-auto pr-1">
            <FormField label="Title" required>
              <input name="title" required defaultValue={editing.title} />
            </FormField>
            <FormField label="Campaign">
              <input name="campaign_name" defaultValue={editing.campaign_name || ""} />
            </FormField>
            <FormField label="Introduction">
              <textarea name="introduction" rows={2} defaultValue={editing.introduction || ""} />
            </FormField>
            <FormField label="Success message">
              <input name="success_message" defaultValue={editing.success_message} />
            </FormField>
            <div className="grid gap-2">
              <span className="text-sm font-medium">Fields</span>
              {editing.fields_config.map((fld, idx) => (
                <div key={fld.key} className="flex flex-wrap items-center justify-between gap-2 p-2 rounded border border-[var(--border)] text-xs">
                  <span className="font-medium w-40">{fld.label}</span>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={fld.enabled}
                      onChange={(e) => {
                        const next = [...editing.fields_config];
                        next[idx] = { ...fld, enabled: e.target.checked, required: e.target.checked ? fld.required : false };
                        setEditing({ ...editing, fields_config: next });
                      }}
                    />
                    <span>Enabled</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={fld.required}
                      disabled={!fld.enabled}
                      onChange={(e) => {
                        const next = [...editing.fields_config];
                        next[idx] = { ...fld, required: e.target.checked };
                        setEditing({ ...editing, fields_config: next });
                      }}
                    />
                    <span>Required</span>
                  </label>
                </div>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary text-sm" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button type="submit" className="btn-primary text-sm" disabled={busy}>
                Save configuration
              </button>
            </div>
          </form>
        )}
      </Dialog>

      {/* Share & QR Dialog */}
      <Dialog open={Boolean(shareForm)} title="Share interest form" onClose={() => setShareForm(null)}>
        {shareForm && (
          <div className="grid gap-4">
            <p className="text-xs text-muted">
              Note: Localhost URLs are only reachable on this machine. External sharing requires hosting FirstGear on a public domain.
            </p>
            <div className="flex items-center gap-2">
              <input readOnly value={publicUrl(shareForm)} className="text-xs font-mono" />
              <button
                type="button"
                className="btn-secondary text-xs shrink-0"
                onClick={() => {
                  void navigator.clipboard.writeText(publicUrl(shareForm));
                  setNotice("Public link copied.");
                }}
              >
                <Copy size={13} />
              </button>
              <a
                href={publicUrl(shareForm)}
                target="_blank"
                rel="noreferrer"
                className="btn-secondary text-xs shrink-0"
                aria-label="Open public form"
              >
                <ExternalLink size={13} />
              </a>
            </div>
            {qrDataUrl && (
              <div className="grid place-items-center gap-2 p-3 rounded border border-[var(--border)] bg-white">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={qrDataUrl} alt={`QR code for ${shareForm.title}`} className="w-48 h-48" />
                <a
                  href={qrDataUrl}
                  download={`${shareForm.slug}-qr.png`}
                  className="btn-primary text-xs inline-flex items-center gap-1"
                >
                  <Download size={13} /> Download QR PNG
                </a>
              </div>
            )}
            <a
              href={`https://wa.me/?text=${encodeURIComponent(`Interested in driving lessons at ${school.name}? Submit your details here: ${publicUrl(shareForm)}`)}`}
              target="_blank"
              rel="noreferrer"
              className="btn-secondary text-xs inline-flex items-center justify-center gap-1.5"
            >
              <Share2 size={13} /> Share via WhatsApp text
            </a>
          </div>
        )}
      </Dialog>

      {/* Preview Dialog */}
      <Dialog open={Boolean(previewForm)} title={`Preview: ${previewForm?.title || ""}`} size="lg" onClose={() => setPreviewForm(null)}>
        {previewForm && (
          <div className="grid gap-3 text-sm">
            {previewForm.introduction && <p className="text-muted">{previewForm.introduction}</p>}
            {previewForm.fields_config
              .filter((f) => f.enabled)
              .map((f) => (
                <div key={f.key} className="grid gap-1">
                  <span className="font-medium">
                    {f.label} {f.required && <span className="text-danger">*</span>}
                  </span>
                  <input disabled placeholder={f.hint || f.label} />
                </div>
              ))}
          </div>
        )}
      </Dialog>

      {/* Submissions Dialog */}
      <Dialog open={Boolean(subsForm)} title={`Submissions: ${subsForm?.title || ""}`} size="lg" onClose={() => setSubsForm(null)}>
        <div className="grid gap-2 max-h-[65vh] overflow-y-auto">
          {submissions.length === 0 ? (
            <p className="text-sm text-muted">No submissions yet.</p>
          ) : (
            submissions.map((s) => (
              <div key={s.id} className="p-3 rounded border border-[var(--border)] text-xs grid gap-1">
                <div className="flex justify-between">
                  <strong>{s.submitted_payload.full_name || "Prospect"}</strong>
                  <span className="text-muted">v{s.form_version} · {new Date(s.created).toLocaleString()}</span>
                </div>
                <div className="text-muted">
                  {s.submitted_payload.phone || ""} {s.submitted_payload.email ? `· ${s.submitted_payload.email}` : ""}
                </div>
                {s.duplicate_of_enquiry_id && (
                  <span className="badge badge-warning w-fit">Potential repeat enquiry</span>
                )}
              </div>
            ))
          )}
        </div>
      </Dialog>
    </div>
  );
}
