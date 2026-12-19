"use client";
import { useEffect, useId, useRef } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, X } from "lucide-react";

export function IndeterminateCheckbox({
  checked,
  indeterminate = false,
  onChange,
  label,
}: {
  checked: boolean;
  indeterminate?: boolean;
  onChange: (checked: boolean) => void;
  label: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = indeterminate && !checked;
  }, [indeterminate, checked]);
  return (
    <input
      ref={ref}
      type="checkbox"
      aria-label={label}
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      className="size-4 min-h-0 w-4 mt-0 rounded accent-[var(--primary)] cursor-pointer"
    />
  );
}

export function SortableHeader({
  label,
  active,
  direction,
  onSort,
}: {
  label: string;
  active: boolean;
  direction: "asc" | "desc";
  onSort: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSort}
      className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted hover:text-foreground"
    >
      <span>{label}</span>
      {active ? (
        direction === "asc" ? (
          <ArrowUp size={13} className="text-primary" aria-hidden />
        ) : (
          <ArrowDown size={13} className="text-primary" aria-hidden />
        )
      ) : (
        <ArrowUpDown size={12} className="opacity-40" aria-hidden />
      )}
    </button>
  );
}

export function BulkActionBar({
  selectedCount,
  scopeLabel,
  onClear,
  children,
}: {
  selectedCount: number;
  scopeLabel?: string;
  onClear: () => void;
  children: React.ReactNode;
}) {
  if (selectedCount === 0) return null;
  return (
    <div
      role="region"
      aria-label="Bulk actions"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border-accent)] bg-[var(--card-elevated)] px-4 py-2.5 shadow-sm"
    >
      <div className="flex items-center gap-2 text-sm">
        <strong className="font-semibold text-primary">
          {selectedCount} selected
        </strong>
        {scopeLabel && (
          <span className="text-xs text-muted">({scopeLabel})</span>
        )}
        <button
          type="button"
          onClick={onClear}
          className="inline-flex items-center gap-1 text-xs text-muted hover:text-foreground ml-1"
        >
          <X size={13} aria-hidden />
          Clear
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

export function PaginationBar({
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
}) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);
  const pageSizeId = useId();

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-border text-xs text-muted">
      <div className="whitespace-nowrap">
        Showing <strong className="text-foreground">{start}</strong>–
        <strong className="text-foreground">{end}</strong> of{" "}
        <strong className="text-foreground">{total}</strong>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {onPageSizeChange && (
          <div className="flex items-center gap-2 shrink-0">
            <label
              htmlFor={pageSizeId}
              className="text-xs font-normal whitespace-nowrap shrink-0"
            >
              Rows
            </label>
            <select
              id={pageSizeId}
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              className="w-auto min-h-8 py-1 px-2 text-xs rounded-lg"
            >
              {[10, 25, 50, 100].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => onPageChange(Math.max(1, page - 1))}
            className="btn-secondary px-2.5 min-h-8 text-xs whitespace-nowrap"
          >
            Previous
          </button>
          <span className="whitespace-nowrap tabular-nums">
            {page} / {totalPages}
          </span>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
            className="btn-secondary px-2.5 min-h-8 text-xs whitespace-nowrap"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
