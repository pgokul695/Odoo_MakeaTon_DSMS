"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useWorkspace } from "../components/WorkspaceContext";

export type PagedResponse<T> = {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  total_pages?: number;
  has_next?: boolean;
  has_previous?: boolean;
  group_counts?: Record<string, number>;
};

export function useServerTable<T>({
  endpoint,
  schoolId,
  branchId,
  defaultSortBy = "name",
  defaultSortDir = "asc",
  defaultPageSize = 25,
  initialFilters = {},
  enabled = true,
}: {
  endpoint: string | null;
  schoolId: string | undefined;
  branchId?: string | null;
  defaultSortBy?: string;
  defaultSortDir?: "asc" | "desc";
  defaultPageSize?: number;
  initialFilters?: Record<string, string>;
  enabled?: boolean;
}) {
  const { workspace } = useWorkspace();
  const activeBranchId =
    branchId !== undefined
      ? branchId
      : (workspace?.workspace_preferences.selected_branch_id ?? null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sortBy, setSortBy] = useState(defaultSortBy);
  const [sortDir, setSortDir] = useState<"asc" | "desc">(defaultSortDir);
  const [filters, setFilters] = useState<Record<string, string>>(initialFilters);
  const [groupBy, setGroupBy] = useState("none");
  const [version, setVersion] = useState(0);

  const [rows, setRows] = useState<T[]>([]);
  const [total, setTotal] = useState(0);
  const [groupCounts, setGroupCounts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const seqRef = useRef(0);
  const lastSchoolRef = useRef<string | undefined>(schoolId);
  const lastBranchRef = useRef<string | null>(activeBranchId);

  // Clear stale rows immediately when active school changes
  useEffect(() => {
    if (lastSchoolRef.current !== schoolId) {
      lastSchoolRef.current = schoolId;
      lastBranchRef.current = activeBranchId;
      setRows([]);
      setTotal(0);
      setPage(1);
      setError("");
    }
  }, [schoolId, activeBranchId]);

  // Reset pagination to page 1 when active branch changes (retaining compatible search/filters)
  useEffect(() => {
    if (lastBranchRef.current !== activeBranchId) {
      lastBranchRef.current = activeBranchId;
      setPage(1);
      setError("");
    }
  }, [activeBranchId]);

  // Debounce search by 300ms
  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    if (!enabled || !endpoint || !schoolId) return;
    const seq = ++seqRef.current;
    const controller = new AbortController();

    const qs = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      sort_by: sortBy,
      sort_dir: sortDir,
    });
    if (groupBy !== "none") qs.set("group_by", groupBy);
    if (debouncedSearch) qs.set("q", debouncedSearch);
    for (const [k, v] of Object.entries(filters)) {
      if (v && v !== "all") qs.set(k, v);
    }

    const sep = endpoint.includes("?") ? "&" : "?";
    const t = setTimeout(() => {
      if (seq !== seqRef.current) return;
      setLoading(true);
      setError("");
      api<PagedResponse<T>>(
        `${endpoint}${sep}${qs.toString()}`,
        undefined,
        "GET",
        controller.signal,
      )
        .then((res) => {
          if (seq !== seqRef.current) return;
          setRows(res.items ?? []);
          setTotal(res.total ?? 0);
          setGroupCounts(res.group_counts ?? {});
        })
        .catch((err) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          if (seq !== seqRef.current) return;
          setError(err instanceof Error ? err.message : "Failed to load records");
        })
        .finally(() => {
          if (seq === seqRef.current) setLoading(false);
        });
    }, 0);

    return () => {
      clearTimeout(t);
      controller.abort();
    };
  }, [
    enabled,
    endpoint,
    schoolId,
    activeBranchId,
    page,
    pageSize,
    sortBy,
    sortDir,
    groupBy,
    debouncedSearch,
    filters,
    version,
  ]);

  const setFilter = useCallback((key: string, value: string) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1);
  }, []);

  const resetFilters = useCallback(() => {
    setSearchInput("");
    setDebouncedSearch("");
    setFilters(initialFilters);
    setGroupBy("none");
    setPage(1);
  }, [initialFilters]);

  const toggleSort = useCallback(
    (col: string) => {
      if (sortBy === col) {
        setSortDir((d) => (d === "asc" ? "desc" : "asc"));
      } else {
        setSortBy(col);
        setSortDir("asc");
      }
      setPage(1);
    },
    [sortBy],
  );

  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  return {
    rows,
    total,
    groupCounts,
    loading,
    error,
    page,
    setPage,
    pageSize,
    setPageSize: (sz: number) => {
      setPageSize(sz);
      setPage(1);
    },
    searchInput,
    setSearchInput,
    debouncedSearch,
    sortBy,
    sortDir,
    toggleSort,
    filters,
    setFilter,
    groupBy,
    setGroupBy,
    resetFilters,
    refresh,
  };
}
