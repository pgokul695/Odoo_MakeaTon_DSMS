"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Check,
  LoaderCircle,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import ThemeSwitcher from "../../../theme";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import { SearchableSelect } from "../../../../components/ui/SearchableSelect";
import { PaginationBar } from "../../../../components/ui/DataTableControls";

const ENABLED =
  process.env.NODE_ENV !== "production" ||
  process.env.NEXT_PUBLIC_APP_DEBUG_UI === "true";

type ContrastResult = {
  label: string;
  fg: string;
  bg: string;
  ratio: number;
  pass: boolean;
};

function parseRgb(raw: string): [number, number, number, number] | null {
  const m = raw.match(
    /rgba?\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)(?:\s*,\s*(\d+(?:\.\d+)?))?\s*\)/,
  );
  if (!m) return null;
  return [
    Number(m[1]),
    Number(m[2]),
    Number(m[3]),
    m[4] !== undefined ? Number(m[4]) : 1,
  ];
}

function luminance([r, g, b]: [number, number, number]): number {
  const toLinear = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * toLinear(r) + 0.7152 * toLinear(g) + 0.0722 * toLinear(b);
}

function contrastRatio(fg: string, bg: string): number {
  const f = parseRgb(fg);
  const b = parseRgb(bg);
  if (!f || !b) return 0;
  const l1 = luminance([f[0], f[1], f[2]]);
  const l2 = luminance([b[0], b[1], b[2]]);
  const [hi, lo] = l1 > l2 ? [l1, l2] : [l2, l1];
  return (hi + 0.05) / (lo + 0.05);
}

function resolveEffectiveBg(el: HTMLElement | null): string {
  let cur: HTMLElement | null = el;
  while (cur) {
    const bg = getComputedStyle(cur).backgroundColor;
    const parsed = parseRgb(bg);
    if (parsed && parsed[3] > 0.1) return bg;
    cur = cur.parentElement;
  }
  return getComputedStyle(document.body).backgroundColor;
}

export default function DesignSystemShowcasePage() {
  const [tab, setTab] = useState<"one" | "two">("one");
  const [chipActive, setChipActive] = useState(true);
  const [selectVal, setSelectVal] = useState("car");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [results, setResults] = useState<ContrastResult[]>([]);
  const containerRef = useRef<HTMLDivElement>(null);

  const runAudit = useCallback(() => {
    if (!containerRef.current) return;
    const targets = containerRef.current.querySelectorAll<HTMLElement>(
      "[data-contrast-label]",
    );
    const next: ContrastResult[] = [];
    targets.forEach((el) => {
      const label = el.dataset.contrastLabel ?? "Element";
      const minRatio = Number(el.dataset.contrastMin ?? "4.5");
      const fg = getComputedStyle(el).color;
      const bg = resolveEffectiveBg(el);
      const ratio = contrastRatio(fg, bg);
      next.push({
        label,
        fg,
        bg,
        ratio,
        pass: ratio >= minRatio,
      });
    });
    setResults(next);
  }, []);

  useEffect(() => {
    if (!ENABLED) return;
    const id = setTimeout(runAudit, 60);
    const onTheme = () => setTimeout(runAudit, 60);
    window.addEventListener("themechange", onTheme);
    return () => {
      clearTimeout(id);
      window.removeEventListener("themechange", onTheme);
    };
  }, [runAudit, tab, chipActive]);

  if (!ENABLED) {
    return (
      <div className="panel max-w-lg mx-auto my-12 text-center grid gap-3">
        <ShieldAlert className="mx-auto text-muted" size={28} />
        <h1 className="text-lg font-semibold">Unavailable</h1>
        <p className="text-sm text-muted">
          The component contrast showcase is only available in development or when{" "}
          <code>NEXT_PUBLIC_APP_DEBUG_UI=true</code>.
        </p>
      </div>
    );
  }

  const failingCount = results.filter((r) => !r.pass).length;

  return (
    <div ref={containerRef} className="grid gap-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">
            Developer diagnostics
          </p>
          <h1>Theme Contrast &amp; Component Showcase</h1>
        </div>
        <div className="flex items-center gap-3">
          <ThemeSwitcher authenticated />
          <button
            type="button"
            className="btn-secondary text-xs"
            onClick={runAudit}
          >
            <RefreshCw size={14} /> Re-check contrast
          </button>
        </div>
      </div>

      <section className="panel grid gap-4">
        <h2 className="text-base font-semibold">Buttons &amp; Links</h2>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="btn-primary"
            data-contrast-label="Primary button"
          >
            <Plus size={16} /> Primary button
          </button>
          <Link
            href="#link-btn"
            className="btn-primary"
            data-contrast-label="Primary link button (New Enrollment)"
          >
            <Plus size={16} /> New Enrollment
          </Link>
          <button
            type="button"
            className="btn-primary"
            disabled
            data-contrast-label="Primary loading/disabled"
            data-contrast-min="3.0"
          >
            <LoaderCircle size={16} className="animate-spin" /> Saving…
          </button>
          <button
            type="button"
            className="btn-secondary"
            data-contrast-label="Secondary button"
          >
            Secondary button
          </button>
          <button
            type="button"
            className="btn-quiet"
            data-contrast-label="Quiet button"
          >
            Quiet button
          </button>
          <button
            type="button"
            className="btn-danger"
            data-contrast-label="Danger button"
          >
            <Trash2 size={16} /> Danger button
          </button>
        </div>
      </section>

      <section className="panel grid gap-4">
        <h2 className="text-base font-semibold">
          Tabs, Chips, Badges &amp; Selection Controls
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "one"}
            className={tab === "one" ? "tab tab-active" : "tab"}
            onClick={() => setTab("one")}
            data-contrast-label={tab === "one" ? "Active tab" : "Inactive tab"}
          >
            Active / Primary Tab
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "two"}
            className={tab === "two" ? "tab tab-active" : "tab"}
            onClick={() => setTab("two")}
            data-contrast-label={tab === "two" ? "Active tab 2" : "Inactive tab 2"}
          >
            Secondary Tab
          </button>
          <button
            type="button"
            aria-pressed={chipActive}
            onClick={() => setChipActive((v) => !v)}
            data-contrast-label="Filter chip"
            className={
              "rounded-full border px-3 py-1 text-xs font-semibold transition-colors " +
              (chipActive
                ? "border-primary bg-[var(--selected)] text-[var(--selected-foreground)]"
                : "border-border bg-[var(--card)] text-muted")
            }
          >
            <Check size={12} className="inline mr-1" /> Filter chip
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status="ACTIVE" />
          <StatusBadge status="IN_PROGRESS" />
          <StatusBadge status="PENDING" />
          <StatusBadge status="FAILED" />
          <StatusBadge status="DRAFT" />
        </div>

        <div className="max-w-xs">
          <SearchableSelect
            label="Course selector"
            value={selectVal}
            onChange={setSelectVal}
            options={[
              { id: "car", label: "Car Learner", subtitle: "20 lessons" },
              { id: "two", label: "Two-Wheeler", subtitle: "10 lessons" },
              { id: "ref", label: "Refresher", subtitle: "Per lesson" },
            ]}
          />
        </div>
      </section>

      <section className="panel grid gap-4">
        <h2 className="text-base font-semibold">Pagination Controls</h2>
        <PaginationBar
          page={page}
          pageSize={pageSize}
          total={142}
          onPageChange={setPage}
          onPageSizeChange={(s) => {
            setPageSize(s);
            setPage(1);
          }}
        />
      </section>

      <section className="panel grid gap-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold">
            Computed WCAG Contrast Audit
          </h2>
          <StatusBadge
            status={failingCount === 0 ? "PASSED" : "FAILED"}
            label={
              failingCount === 0
                ? `${results.length} checks passed`
                : `${failingCount} failing`
            }
          />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-border text-left text-muted">
                <th className="py-2 pr-3">Component</th>
                <th className="py-2 pr-3">Foreground</th>
                <th className="py-2 pr-3">Background</th>
                <th className="py-2 pr-3">Ratio</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {results.map((r) => (
                <tr key={r.label}>
                  <td className="py-2 pr-3 font-medium">{r.label}</td>
                  <td className="py-2 pr-3 font-mono">{r.fg}</td>
                  <td className="py-2 pr-3 font-mono">{r.bg}</td>
                  <td className="py-2 pr-3 tabular-nums font-semibold">
                    {r.ratio.toFixed(2)}:1
                  </td>
                  <td className="py-2">
                    <StatusBadge
                      status={r.pass ? "PASS" : "FAIL"}
                      label={r.pass ? "WCAG AA" : "LOW CONTRAST"}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
