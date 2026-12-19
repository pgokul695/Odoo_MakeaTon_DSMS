"use client";

import { useEffect } from "react";

export function useUnsavedChanges(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);
}

export function FormSection({
  title,
  description,
  columns = 2,
  children,
}: {
  title: string;
  description?: string;
  columns?: 1 | 2;
  children: React.ReactNode;
}) {
  return (
    <section className="panel grid gap-4">
      <div className="border-b border-[var(--border)] pb-3">
        <h2 className="text-base font-semibold">{title}</h2>
        {description && <p className="text-xs text-muted mt-0.5">{description}</p>}
      </div>
      <div
        className={
          columns === 2
            ? "grid grid-cols-1 md:grid-cols-2 gap-4"
            : "grid grid-cols-1 gap-4"
        }
      >
        {children}
      </div>
    </section>
  );
}

export function FormField({
  label,
  required = false,
  hint,
  error,
  spanFull = false,
  children,
}: {
  label: string;
  required?: boolean;
  hint?: string;
  error?: string;
  spanFull?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label className={`grid gap-1.5 text-sm content-start ${spanFull ? "md:col-span-2" : ""}`}>
      <span className="font-medium text-fg">
        {label}
        {required && (
          <span className="text-danger ml-0.5" aria-hidden="true">
            *
          </span>
        )}
      </span>
      {children}
      {hint && !error && <span className="text-xs text-muted">{hint}</span>}
      {error && (
        <span className="text-xs text-danger" role="alert">
          {error}
        </span>
      )}
    </label>
  );
}

export function FormActions({
  submitting = false,
  submitLabel = "Save changes",
  cancelLabel = "Cancel",
  onCancel,
  dirty = false,
  extra,
}: {
  submitting?: boolean;
  submitLabel?: string;
  cancelLabel?: string;
  onCancel?: () => void;
  dirty?: boolean;
  extra?: React.ReactNode;
}) {
  return (
    <div className="sticky bottom-3 z-10 panel py-3 px-4 flex flex-wrap items-center justify-between gap-3 shadow-lg">
      <div className="text-xs text-muted">
        {dirty ? "Unsaved changes" : "All changes saved"}
        {extra && <span className="ml-3">{extra}</span>}
      </div>
      <div className="flex items-center gap-2">
        {onCancel && (
          <button
            type="button"
            className="btn-secondary text-sm"
            disabled={submitting}
            onClick={onCancel}
          >
            {cancelLabel}
          </button>
        )}
        <button type="submit" className="btn-primary text-sm" disabled={submitting}>
          {submitting ? "Saving…" : submitLabel}
        </button>
      </div>
    </div>
  );
}
