"use client";

import { Search, X } from "lucide-react";
import { PaginationBar } from "./DataTableControls";

export type DataColumn<T> = {
  key: string;
  header: React.ReactNode;
  cell: (row: T) => React.ReactNode;
  className?: string;
};

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  total,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  search,
  onSearchChange,
  searchPlaceholder = "Search…",
  filters,
  loading = false,
  emptyTitle = "No records found",
  emptyAction,
  onRowClick,
}: {
  rows: T[];
  columns: DataColumn<T>[];
  rowKey: (row: T) => string;
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange?: (size: number) => void;
  search?: string;
  onSearchChange?: (q: string) => void;
  searchPlaceholder?: string;
  filters?: React.ReactNode;
  loading?: boolean;
  emptyTitle?: string;
  emptyAction?: React.ReactNode;
  onRowClick?: (row: T) => void;
}) {
  return (
    <div className="grid gap-3">
      {(onSearchChange || filters) && (
        <div className="flex flex-wrap items-center gap-2.5">
          {onSearchChange && (
            <div className="flex-1 min-w-56 flex items-center gap-2.5 rounded-xl border border-[var(--control)] bg-[var(--input)] px-3.5 min-h-10 focus-within:border-primary">
              <Search size={16} className="text-muted shrink-0" aria-hidden />
              <input
                type="search"
                value={search ?? ""}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder={searchPlaceholder}
                className="w-full min-w-0 border-0 bg-transparent p-0 min-h-0 text-sm focus:outline-none"
              />
              {search && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => onSearchChange("")}
                  className="text-muted hover:text-foreground shrink-0"
                >
                  <X size={14} />
                </button>
              )}
            </div>
          )}
          {filters}
        </div>
      )}

      <div className="overflow-x-auto rounded-xl border border-border bg-[var(--card)]">
        <table className="w-full text-sm text-left">
          <thead className="border-b border-border bg-[var(--card-elevated)] text-xs uppercase text-muted">
            <tr>
              {columns.map((c) => (
                <th key={c.key} className={`py-2.5 px-3 font-semibold ${c.className ?? ""}`}>
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={
                  onRowClick
                    ? "cursor-pointer hover:bg-[var(--card-elevated)] transition-colors"
                    : "hover:bg-[var(--card-elevated)]/60 transition-colors"
                }
              >
                {columns.map((c) => (
                  <td key={c.key} className={`py-2.5 px-3 align-middle ${c.className ?? ""}`}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
            {!loading && rows.length === 0 && (
              <tr>
                <td colSpan={columns.length} className="py-10 px-4 text-center text-muted">
                  <p className="font-medium text-foreground">{emptyTitle}</p>
                  {emptyAction && <div className="mt-3">{emptyAction}</div>}
                </td>
              </tr>
            )}
            {loading && rows.length === 0 && (
              <tr>
                <td colSpan={columns.length} className="py-10 px-4 text-center text-muted">
                  Loading…
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <PaginationBar
        page={page}
        pageSize={pageSize}
        total={total}
        onPageChange={onPageChange}
        onPageSizeChange={onPageSizeChange}
      />
    </div>
  );
}
