"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Play, ZoomIn, ZoomOut } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { RecordWorkspace } from "../../../../components/ui/RecordWorkspace";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { api } from "../../../../lib/api";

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

export default function DocumentReviewWorkspacePage() {
  const { id } = useParams<{ id: string }>();
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [detail, setDetail] = useState<ExtractionDetail | null>(null);
  const [editedValues, setEditedValues] = useState<Record<string, string>>({});
  const [selectedFields, setSelectedFields] = useState<Set<string>>(new Set());
  const [zoom, setZoom] = useState(100);
  const [mobilePane, setMobilePane] = useState<"preview" | "fields">("fields");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  const load = useCallback(async () => {
    if (!school || !id) return;
    setLoading(true);
    setError("");
    try {
      const res = await api<ExtractionDetail>(
        `/schools/${school.id}/documents/${id}/extraction`,
      );
      setDetail(res);
      const vals: Record<string, string> = {};
      const sel = new Set<string>();
      for (const f of res.extraction?.extracted_fields || []) {
        vals[f.field_name] = f.approved_value ?? f.normalized_value ?? f.raw_value ?? "";
        if (f.approved || !f.ambiguous) sel.add(f.field_name);
      }
      setEditedValues(vals);
      setSelectedFields(sel);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [school, id]);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  if (!school) return null;

  async function runExtraction() {
    if (!school || !detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await api<{ job_status: string; engine?: string; error?: string }>(
        `/schools/${school.id}/documents/${detail.document.id}/process`,
        {},
      );
      if (res.job_status === "FAILED") setError(res.error || "Processing failed");
      else setNotice(`Processed using ${res.engine || "local extractor"}.`);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submitReview(overallStatus: "APPROVED" | "PARTIALLY_APPROVED" | "REJECTED") {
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
      await api(`/schools/${school.id}/documents/${detail.document.id}/extraction/review`, {
        approved_fields: approvedFields,
        rejected_fields: rejectedFields,
        overall_status: overallStatus,
        apply_to_learner: true,
      });
      await api(`/schools/${school.id}/documents/${detail.document.id}/review`, {
        status: overallStatus === "REJECTED" ? "REJECTED" : "ACCEPTED",
      });
      setNotice("Document verification saved.");
      await load();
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
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const docUrl = detail
    ? `${apiBase}/schools/${school.id}/documents/${detail.document.id}/download`
    : "";
  const isPdf = detail?.document.mime_type === "application/pdf";
  const isImage = detail?.document.mime_type.startsWith("image/");

  return (
    <RecordWorkspace
      backHref="/documents"
      backLabel="Document queue"
      breadcrumbs={[
        { label: "Documents", href: "/documents" },
        { label: detail?.document.original_filename || "Verification" },
      ]}
      title={detail?.document.original_filename || "Document verification"}
      status={detail?.document.review_status}
      subtitle={
        detail
          ? `${detail.document.category.replaceAll("_", " ")} · OCR / extraction data requires human review and is not official government verification.`
          : undefined
      }
      primaryAction={
        detail ? (
          <button
            type="button"
            className="btn-primary text-xs inline-flex items-center gap-1"
            disabled={busy}
            onClick={() => void runExtraction()}
          >
            <Play size={13} /> {detail.job ? "Reprocess OCR" : "Run extraction"}
          </button>
        ) : undefined
      }
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {notice && <div className="panel text-sm border-[var(--primary)]/40">{notice}</div>}

      {detail && (
        <>
          <div className="flex lg:hidden gap-2">
            <button
              type="button"
              className={mobilePane === "preview" ? "btn-primary text-xs" : "btn-secondary text-xs"}
              onClick={() => setMobilePane("preview")}
            >
              Document preview
            </button>
            <button
              type="button"
              className={mobilePane === "fields" ? "btn-primary text-xs" : "btn-secondary text-xs"}
              onClick={() => setMobilePane("fields")}
            >
              Extracted fields ({detail.extraction?.extracted_fields.length ?? 0})
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
            {/* Left: Preview */}
            <section className={`panel grid gap-3 ${mobilePane === "preview" ? "block" : "hidden lg:grid"}`}>
              <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
                <h2 className="text-sm font-semibold">Source preview</h2>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    className="btn-secondary text-xs px-2 py-1"
                    onClick={() => setZoom((z) => Math.max(50, z - 25))}
                    aria-label="Zoom out"
                  >
                    <ZoomOut size={13} />
                  </button>
                  <span className="text-xs text-muted w-10 text-center">{zoom}%</span>
                  <button
                    type="button"
                    className="btn-secondary text-xs px-2 py-1"
                    onClick={() => setZoom((z) => Math.min(200, z + 25))}
                    aria-label="Zoom in"
                  >
                    <ZoomIn size={13} />
                  </button>
                </div>
              </div>
              <div className="overflow-auto max-h-[65vh] rounded border border-[var(--border)] bg-[var(--surface-hover)] p-2">
                {isImage ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={docUrl}
                    alt={detail.document.original_filename}
                    style={{ width: `${zoom}%` }}
                    className="mx-auto"
                  />
                ) : isPdf ? (
                  <iframe
                    src={docUrl}
                    title={detail.document.original_filename}
                    className="w-full h-[60vh] border-0"
                  />
                ) : (
                  <p className="text-sm text-muted p-4">
                    Preview unavailable for {detail.document.mime_type}.{" "}
                    <a href={docUrl} target="_blank" rel="noreferrer" className="underline">
                      Download file
                    </a>
                  </p>
                )}
              </div>
            </section>

            {/* Right: Extracted fields & review */}
            <section className={`panel grid gap-4 ${mobilePane === "fields" ? "block" : "hidden lg:grid"}`}>
              <div className="flex items-center justify-between border-b border-[var(--border)] pb-2">
                <div>
                  <h2 className="text-sm font-semibold">Extracted fields & provenance</h2>
                  <p className="text-xs text-muted">
                    Engine: {detail.job?.engine || "Not processed"} ·{" "}
                    {detail.extraction?.source_type || "manual"}
                  </p>
                </div>
                {detail.job && <StatusBadge status={detail.job.status} />}
              </div>

              {!detail.extraction || detail.extraction.extracted_fields.length === 0 ? (
                <p className="text-sm text-muted">
                  No extracted fields yet. Run extraction or manually verify the document.
                </p>
              ) : (
                <div className="grid gap-3">
                  {detail.extraction.extracted_fields.map((f) => (
                    <div key={f.field_name} className="p-3 rounded-lg border border-[var(--border)] grid gap-1.5">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <label className="inline-flex items-center gap-2 font-medium">
                          <input
                            type="checkbox"
                            checked={selectedFields.has(f.field_name)}
                            onChange={(e) => {
                              const next = new Set(selectedFields);
                              if (e.target.checked) next.add(f.field_name);
                              else next.delete(f.field_name);
                              setSelectedFields(next);
                            }}
                          />
                          <span>{f.field_name.replaceAll("_", " ")}</span>
                        </label>
                        <span className="badge">
                          {Math.round(f.confidence * 100)}% conf
                          {f.ambiguous ? " · ambiguous" : ""}
                        </span>
                      </div>
                      <input
                        value={editedValues[f.field_name] ?? ""}
                        onChange={(e) =>
                          setEditedValues((prev) => ({ ...prev, [f.field_name]: e.target.value }))
                        }
                      />
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-2 border-t border-[var(--border)]">
                <button
                  type="button"
                  className="btn-primary text-xs"
                  disabled={busy}
                  onClick={() => void submitReview("APPROVED")}
                >
                  Approve & apply to learner
                </button>
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  disabled={busy}
                  onClick={() => void requestReplacement()}
                >
                  Request replacement
                </button>
                <button
                  type="button"
                  className="btn-secondary text-xs text-danger"
                  disabled={busy}
                  onClick={() => void submitReview("REJECTED")}
                >
                  Reject
                </button>
              </div>
            </section>
          </div>
        </>
      )}
    </RecordWorkspace>
  );
}
