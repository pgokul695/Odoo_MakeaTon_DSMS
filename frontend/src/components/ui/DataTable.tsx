"use client";

import { Fragment, useState } from "react";
import { Columns3, RefreshCw, Search, X } from "lucide-react";
import {
  BulkActionBar,
  IndeterminateCheckbox,
  PaginationBar,
  SortableHeader,
} from "./DataTableControls";

export type DataColumn<T> = {
  key: string;
  header: React.ReactNode;
  sortKey?: string;
  cell: (row: T) => React.ReactNode;
  className?: string;
  hideable?: boolean;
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
  sortBy,
  sortDir = "asc",
  onSort,
  filters,
  loading = false,
  error,
  onRetry,
  onRefresh,
  emptyTitle = "No records found",
  emptyAction,
  onRowClick,
  selectable = false,
  selectedIds,
  onSelectionChange,
  bulkActions,
  density = "comfortable",
  groupBy,
  groupCounts,
  getGroupValue,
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
  sortBy?: string;
  sortDir?: "asc" | "desc";
  onSort?: (col: string) => void;
  filters?: React.ReactNode;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  onRefresh?: () => void;
  emptyTitle?: string;
  emptyAction?: React.ReactNode;
  onRowClick?: (row: T) => void;
  selectable?: boolean;
  selectedIds?: Set<string>;
  onSelectionChange?: (next: Set<string>) => void;
  bulkActions?: React.ReactNode;
  density?: "comfortable" | "compact";
  groupBy?: string;
  groupCounts?: Record<string, number>;
  getGroupValue?: (row: T) => string;
}) {
  const [hiddenCols, setHiddenCols] = useState<Set<string>>(new Set());
  const [showColsMenu, setShowColsMenu] = useState(false);

  const visibleColumns = columns.filter((c) => !hiddenCols.has(c.key));
  const hideableCols = columns.filter((c) => c.hideable !== false);

  const rowIds = rows.map(rowKey);
  const allOnPageSelected =
    selectable &&
    selectedIds &&
    rowIds.length > 0 &&
    rowIds.every((id) => selectedIds.has(id));
  const someOnPageSelected =
    selectable &&
    selectedIds &&
    rowIds.some((id) => selectedIds.has(id)) &&
    !allOnPageSelected;

  const padCell = density === "compact" ? "py-1.5 px-2.5" : "py-2.5 px-3";

  function toggleAllOnPage(checked: boolean) {
    if (!onSelectionChange || !selectedIds) return;
    const next = new Set(selectedIds);
    for (const id of rowIds) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    onSelectionChange(next);
  }

  function toggleRow(id: string, checked: boolean) {
    if (!onSelectionChange || !selectedIds) return;
    const next = new Set(selectedIds);
    if (checked) next.add(id);
    else next.delete(id);
    onSelectionChange(next);
  }

  // Group rows on current page if groupBy is active
  const grouped: Array<{ group: string | null; items: T[] }> =
    groupBy && groupBy !== "none" && getGroupValue
      ? Array.from(
          rows.reduce((acc, r) => {
            const g = getGroupValue(r) || "Other";
            if (!acc.has(g)) acc.set(g, []);
            acc.get(g)!.push(r);
            return acc;
          }, new Map<string, T[]>()),
        ).map(([group, items]) => ({ group, items }))
      : [{ group: null, items: rows }];

  return (
    <div className="grid gap-3">
      {(onSearchChange || filters || onRefresh || hideableCols.length > 0) && (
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
          <div className="flex items-center gap-1.5 ml-auto relative">
            {onRefresh && (
              <button
                type="button"
                aria-label="Refresh"
                title="Refresh"
                disabled={loading}
                onClick={onRefresh}
                className="btn-secondary px-2.5 min-h-10"
              >
                <RefreshCw size={15} className={loading ? "animate-spin" : ""} aria-hidden />
              </button>
            )}
            {hideableCols.length > 2 && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setShowColsMenu((v) => !v)}
                  className="btn-secondary px-3 min-h-10 text-xs"
                >
                  <Columns3 size={14} aria-hidden />
                  Columns
                </button>
                {showColsMenu && (
                  <div className="absolute right-0 mt-1.5 z-30 w-52 rounded-xl border border-border bg-[var(--card)] p-2 shadow-xl grid gap-1">
                    {hideableCols.map((c) => (
                      <label
                        key={c.key}
                        className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-[var(--card-elevated)] text-xs cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={!hiddenCols.has(c.key)}
                          onChange={(e) => {
                            const next = new Set(hiddenCols);
                            if (e.target.checked) next.delete(c.key);
                            else next.add(c.key);
                            setHiddenCols(next);
                          }}
                        />
                        <span className="truncate">{typeof c.header === "string" ? c.header : c.key}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {selectable && selectedIds && selectedIds.size > 0 && onSelectionChange && (
        <BulkActionBar
          selectedCount={selectedIds.size}
          scopeLabel="selected"
          onClear={() => onSelectionChange(new Set())}
        >
          {bulkActions}
        </BulkActionBar>
      )}

      {error && (
        <div role="alert" className="flex items-center justify-between gap-3">
          <span>{error}</span>
          {onRetry && (
            <button type="button" onClick={onRetry} className="btn-secondary text-xs">
              Retry
            </button>
          )}
        </div>
      )}

      <div className="overflow-x-auto rounded-xl border border-border bg-[var(--card)]">
        <table className="w-full text-sm text-left">
          <thead className="sticky top-0 z-10 border-b border-border bg-[var(--card-elevated)] text-xs uppercase text-muted">
            <tr>
              {selectable && (
                <th className={`w-10 ${padCell}`}>
                  <IndeterminateCheckbox
                    checked={Boolean(allOnPageSelected)}
                    indeterminate={Boolean(someOnPageSelected)}
                    onChange={toggleAllOnPage}
                    label="Select all on page"
                  />
                </th>
              )}
              {visibleColumns.map((c) => (
                <th key={c.key} className={`${padCell} font-semibold ${c.className ?? ""}`}>
                  {c.sortKey && onSort ? (
                    <SortableHeader
                      label={typeof c.header === "string" ? c.header : c.key}
                      active={sortBy === c.sortKey}
                      direction={sortDir}
                      onSort={() => onSort(c.sortKey!)}
                    />
                  ) : (
                    c.header
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {grouped.map((g) => (
              <Fragment key={g.group ?? "__all"}>
                {g.group !== null && (
                  <tr key={`grp:${g.group}`} className="bg-[var(--card-elevated)]/60">
                    <td
                      colSpan={visibleColumns.length + (selectable ? 1 : 0)}
                      className="py-1.5 px-3 text-xs font-semibold text-foreground"
                    >
                      {g.group}{" "}
                      <span className="text-muted font-normal">
                        ({groupCounts?.[g.group] ?? g.items.length})
                      </span>
                    </td>
                  </tr>
                )}
                {g.items.map((row) => {
                  const id = rowKey(row);
                  const isSel = Boolean(selectable && selectedIds?.has(id));
                  return (
                    <tr
                      key={id}
                      onClick={onRowClick ? () => onRowClick(row) : undefined}
                      className={
                        (isSel
                          ? "bg-[var(--selected)]/60 hover:bg-[var(--selected)] "
                          : onRowClick
                            ? "hover:bg-[var(--card-elevated)] "
                            : "hover:bg-[var(--card-elevated)]/60 ") +
                        (onRowClick ? "cursor-pointer transition-colors" : "transition-colors")
                      }
                    >
                      {selectable && (
                        <td
                          className={padCell}
                          onClick={(e) => e.stopPropagation()}
                        >
                          <IndeterminateCheckbox
                            checked={isSel}
                            onChange={(checked) => toggleRow(id, checked)}
                            label={`Select row ${id}`}
                          />
                        </td>
                      )}
                      {visibleColumns.map((c) => (
                        <td key={c.key} className={`${padCell} align-middle ${c.className ?? ""}`}>
                          {c.cell(row)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </Fragment>
            ))}
            {!loading && rows.length === 0 && (
              <tr>
                <td
                  colSpan={visibleColumns.length + (selectable ? 1 : 0)}
                  className="py-10 px-4 text-center text-muted"
                >
                  <p className="font-medium text-foreground">{emptyTitle}</p>
                  {emptyAction && <div className="mt-3">{emptyAction}</div>}
                </td>
              </tr>
            )}
            {loading && rows.length === 0 && (
              <tr>
                <td
                  colSpan={visibleColumns.length + (selectable ? 1 : 0)}
                  className="py-10 px-4 text-center text-muted"
                >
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
