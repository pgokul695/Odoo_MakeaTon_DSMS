"use client";
import { useCallback, useState } from "react";
import { FileSearch, Play, RefreshCw } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { DataTable, type DataColumn } from "../../../components/ui/DataTable";
import { Drawer } from "../../../components/ui/Drawer";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { api } from "../../../lib/api";
import { useServerTable } from "../../../lib/useServerTable";

type QueueItem = {
  id: string;
  learner_id: string;
  category: string;
  original_filename: string;
  mime_type: string;
  review_status: string;
  created: string;
  job_status: string | null;
  job_engine: string | null;
  job_error: string | null;
  document_type: string | null;
  extraction_review_status: string | null;
  field_count: number;
};

type ExtractedField = {
  field_name: string;
  raw_value: string | null;
  normalized_value: string | null;
  confidence: number;
  ambiguous: boolean;
  candidates: string[];
  approved: boolean;
  approved_value: string | null;
};

type ExtractionDetail = {
  document: {
    id: string;
    learner_id: string;
    category: string;
    original_filename: string;
    mime_type: string;
    review_status: string;
  };
  job: {
    id: string;
    status: string;
    engine: string | null;
    attempts: number;
    error_message: string | null;
  } | null;
  extraction: {
    id: string;
    document_type: string;
    source_type: string;
    raw_text: string | null;
    page_count: number;
    extracted_fields: ExtractedField[];
    review_status: string;
  } | null;
};

export default function DocumentsPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [detail, setDetail] = useState<ExtractionDetail | null>(null);
  const [editedValues, setEditedValues] = useState<Record<string, string>>({});
  const [selectedFields, setSelectedFields] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const allowed = school?.permissions.includes("documents.review");

  const table = useServerTable<QueueItem>({
    schoolId: allowed ? school?.id : undefined,
    endpoint: school && allowed ? `/schools/${school.id}/documents/paged` : "",
    defaultSortBy: "created",
    defaultSortDir: "desc",
    defaultPageSize: 25,
    initialFilters: { status: "" },
  });

  const loadQueue = async () => {
    table.refresh();
  };

  const openDetail = useCallback(
    async (docId: string) => {
      if (!school) return;
      setError("");
      setNotice("");
      try {
        const res = await api<ExtractionDetail>(
          `/schools/${school.id}/documents/${docId}/extraction`,
        );
        setDetail(res);
        const vals: Record<string, string> = {};
        const sel = new Set<string>();
        for (const f of res.extraction?.extracted_fields || []) {
          vals[f.field_name] =
            f.approved_value ?? f.normalized_value ?? f.raw_value ?? "";
          if (f.approved || !f.ambiguous) sel.add(f.field_name);
        }
        setEditedValues(vals);
        setSelectedFields(sel);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [school],
  );

  if (!school) return null;
  if (!allowed) {
    return (
      <div className="panel">
        <h1>Document review</h1>
        <p role="alert" className="mt-4">
          Document review access requires staff authorization.
        </p>
      </div>
    );
  }

  async function runExtraction(docId: string) {
    if (!school) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await api<{
        job_status: string;
        engine?: string;
        error?: string;
      }>(`/schools/${school.id}/documents/${docId}/process`, {});
      if (res.job_status === "FAILED") {
        setError(res.error || "Document processing failed");
      } else {
        setNotice(`Processed using ${res.engine}.`);
      }
      await loadQueue();
      if (detail?.document.id === docId) await openDetail(docId);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitExtractionReview(
    overallStatus: "APPROVED" | "PARTIALLY_APPROVED" | "REJECTED",
  ) {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    const approvedFields: Record<string, string> = {};
    const rejectedFields: string[] = [];
    for (const f of detail.extraction?.extracted_fields || []) {
      if (overallStatus !== "REJECTED" && selectedFields.has(f.field_name)) {
        approvedFields[f.field_name] = editedValues[f.field_name] || "";
      } else {
        rejectedFields.push(f.field_name);
      }
    }
    try {
      await api(
        `/schools/${school.id}/documents/${detail.document.id}/extraction/review`,
        {
          approved_fields: approvedFields,
          rejected_fields: rejectedFields,
          overall_status: overallStatus,
          apply_to_learner: true,
        },
      );
      await api(`/schools/${school.id}/documents/${detail.document.id}/review`, {
        status: overallStatus === "REJECTED" ? "REJECTED" : "ACCEPTED",
      });
      setNotice("Extraction review saved.");
      await loadQueue();
      await openDetail(detail.document.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function requestReplacement() {
    if (!school || !detail) return;
    setBusy(true);
    try {
      await api(`/schools/${school.id}/documents/${detail.document.id}/review`, {
        status: "REPLACEMENT_REQUESTED",
        remarks: "Please upload a clearer document.",
      });
      setNotice("Replacement requested.");
      await loadQueue();
      await openDetail(detail.document.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const apiBase =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>Document processing & review</h1>
          <p className="text-sm text-muted mt-1">
            Local PDF text extraction, OCR fallback, and mandatory human field
            review for {school.name}.
          </p>
        </div>
      </div>

      {error && <p role="alert">{error}</p>}
      {notice && <p className="notice">{notice}</p>}

      <DataTable<QueueItem>
        rows={table.rows}
        rowKey={(item) => item.id}
        columns={[
          {
            key: "filename",
            header: "Document",
            sortKey: "filename",
            cell: (item) => (
              <div>
                <div className="flex items-center gap-2">
                  <FileSearch size={15} className="text-primary shrink-0" />
                  <span className="font-medium">{item.original_filename}</span>
                </div>
                <div className="text-xs text-muted mt-0.5">
                  {item.category.replaceAll("_", " ")} ·{" "}
                  {item.job_status
                    ? `${item.job_status}${item.job_engine ? ` (${item.job_engine})` : ""}`
                    : "Not processed"}{" "}
                  · {item.field_count} fields
                </div>
              </div>
            ),
          },
          {
            key: "review_status",
            header: "Review status",
            sortKey: "review_status",
            cell: (item) => <StatusBadge status={item.review_status} />,
          },
          {
            key: "created",
            header: "Uploaded",
            sortKey: "created",
            cell: (item) => <span className="text-xs text-muted">{new Date(item.created).toLocaleDateString()}</span>,
          },
          {
            key: "actions",
            header: "Actions",
            cell: (item) => (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  className="btn-secondary text-xs"
                  onClick={() => runExtraction(item.id)}
                >
                  <Play size={13} className="inline mr-1" />
                  {item.job_status ? "Reprocess" : "Extract"}
                </button>
                <button
                  type="button"
                  className="btn-primary text-xs"
                  onClick={() => openDetail(item.id)}
                >
                  Review
                </button>
              </div>
            ),
          },
        ] satisfies DataColumn<QueueItem>[]}
        total={table.total}
        page={table.page}
        pageSize={table.pageSize}
        loading={table.loading}
        error={table.error}
        search={table.searchInput}
        onSearchChange={table.setSearchInput}
        searchPlaceholder="Search filename or category..."
        sortBy={table.sortBy}
        sortDir={table.sortDir}
        onSort={table.toggleSort}
        onPageChange={table.setPage}
        onPageSizeChange={table.setPageSize}
        onRefresh={table.refresh}
        emptyTitle="No documents in queue."
        filters={
          <select
            aria-label="Filter by review status"
            value={table.filters.status || ""}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className="w-auto"
          >
            <option value="">All documents</option>
            <option value="PENDING">Pending review</option>
            <option value="ACCEPTED">Accepted</option>
            <option value="REPLACEMENT_REQUESTED">Replacement requested</option>
            <option value="REJECTED">Rejected</option>
          </select>
        }
      />

      <Drawer
        open={Boolean(detail)}
        title={detail?.document.original_filename || "Document review"}
        description={
          detail
            ? `${detail.document.category.replaceAll("_", " ")} · ${detail.document.review_status}`
            : ""
        }
        onClose={() => setDetail(null)}
      >
        {detail && (
          <div className="grid gap-5">
            <div className="rounded-xl border border-border overflow-hidden bg-[var(--card-elevated)]">
              {detail.document.mime_type === "application/pdf" ? (
                <iframe
                  title={detail.document.original_filename}
                  src={`${apiBase}/schools/${school.id}/documents/${detail.document.id}/download`}
                  className="w-full h-56 border-0"
                />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={`${apiBase}/schools/${school.id}/documents/${detail.document.id}/download`}
                  alt={detail.document.original_filename}
                  className="w-full max-h-56 object-contain"
                />
              )}
            </div>

            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="text-muted">
                Job:{" "}
                <strong>{detail.job?.status || "NOT_RUN"}</strong>
                {detail.job?.engine ? ` · ${detail.job.engine}` : ""}
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() => runExtraction(detail.document.id)}
                className="action flex items-center gap-1"
              >
                <RefreshCw size={13} /> Retry extraction
              </button>
            </div>

            {detail.job?.error_message && (
              <p role="alert" className="text-xs">
                {detail.job.error_message}
              </p>
            )}

            {detail.extraction ? (
              <div className="grid gap-3 border-t border-border pt-3">
                <div className="flex items-center justify-between text-xs">
                  <strong>
                    Classified: {detail.extraction.document_type.replaceAll("_", " ")}
                  </strong>
                  <span className="text-muted">
                    Source: {detail.extraction.source_type}
                  </span>
                </div>

                {detail.extraction.extracted_fields.length === 0 ? (
                  <p className="text-xs text-muted">
                    No structured fields matched automatically. Review the
                    document manually.
                  </p>
                ) : (
                  detail.extraction.extracted_fields.map((f) => (
                    <div
                      key={f.field_name}
                      className="grid gap-1.5 p-2.5 rounded-xl border border-border text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <label className="flex items-center gap-2 font-semibold">
                          <input
                            type="checkbox"
                            checked={selectedFields.has(f.field_name)}
                            onChange={(e) => {
                              setSelectedFields((prev) => {
                                const next = new Set(prev);
                                if (e.target.checked) next.add(f.field_name);
                                else next.delete(f.field_name);
                                return next;
                              });
                            }}
                          />
                          <span>{f.field_name.replaceAll("_", " ")}</span>
                        </label>
                        <span className="text-[var(--faint-foreground)]">
                          {Math.round(f.confidence * 100)}%
                          {f.ambiguous ? " · Ambiguous" : ""}
                        </span>
                      </div>
                      <input
                        value={editedValues[f.field_name] ?? ""}
                        onChange={(e) =>
                          setEditedValues((prev) => ({
                            ...prev,
                            [f.field_name]: e.target.value,
                          }))
                        }
                        className="text-xs min-h-9 py-1.5"
                      />
                    </div>
                  ))
                )}

                <div className="flex flex-wrap gap-2 pt-2">
                  <button
                    type="button"
                    disabled={busy}
                    className="btn"
                    onClick={() => submitExtractionReview("APPROVED")}
                  >
                    Approve selected
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    className="action px-3 min-h-10 text-[var(--warning)]"
                    onClick={requestReplacement}
                  >
                    Request replacement
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    className="action px-3 min-h-10 text-[var(--error)]"
                    onClick={() => submitExtractionReview("REJECTED")}
                  >
                    Reject
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                disabled={busy}
                className="btn"
                onClick={() => runExtraction(detail.document.id)}
              >
                Run local extraction
              </button>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
