"use client";

import * as echarts from "echarts";
import { Download } from "lucide-react";
import { useEffect, useRef } from "react";

export function EChart({
  title,
  subtitle,
  option,
  height = 280,
  empty = false,
  emptyMessage = "Insufficient data for the selected period.",
  onChartClick,
  exportName,
}: {
  title: string;
  subtitle?: string;
  option: echarts.EChartsOption;
  height?: number;
  empty?: boolean;
  emptyMessage?: string;
  onChartClick?: (params: unknown) => void;
  exportName?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (empty || !containerRef.current) return;
    const el = containerRef.current;
    const chart = echarts.init(el);
    instanceRef.current = chart;

    const cs = getComputedStyle(document.documentElement);
    const fg = cs.getPropertyValue("--fg").trim() || "#e5e7eb";
    const muted = cs.getPropertyValue("--muted").trim() || "#9ca3af";
    const border = cs.getPropertyValue("--border").trim() || "#374151";
    const surface = cs.getPropertyValue("--surface").trim() || "#111827";
    const primary = cs.getPropertyValue("--primary").trim() || "#60a5fa";
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    chart.setOption({
      animation: !reducedMotion,
      color: [primary, "#34d399", "#fbbf24", "#f87171", "#a78bfa", "#38bdf8"],
      textStyle: { color: fg, fontFamily: "inherit" },
      tooltip: {
        backgroundColor: surface,
        borderColor: border,
        textStyle: { color: fg, fontSize: 12 },
      },
      grid: { left: 48, right: 20, top: 28, bottom: 36, containLabel: true },
      ...option,
    });

    if (onChartClick) {
      chart.on("click", onChartClick);
    }

    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      instanceRef.current = null;
    };
  }, [option, empty, onChartClick]);

  function downloadPng() {
    if (!instanceRef.current) return;
    const url = instanceRef.current.getDataURL({ type: "png", pixelRatio: 2 });
    const a = document.createElement("a");
    a.href = url;
    a.download = `${exportName || "firstgear-chart"}.png`;
    a.click();
  }

  return (
    <section className="panel grid gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">{title}</h2>
          {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
        </div>
        {!empty && (
          <button
            type="button"
            className="btn-secondary text-xs px-2 py-1 inline-flex items-center gap-1"
            onClick={downloadPng}
            title="Download PNG"
          >
            <Download size={12} /> PNG
          </button>
        )}
      </div>
      {empty ? (
        <div
          style={{ height }}
          className="grid place-items-center text-sm text-muted border border-dashed border-[var(--border)] rounded-lg"
        >
          {emptyMessage}
        </div>
      ) : (
        <div ref={containerRef} style={{ height, width: "100%" }} />
      )}
    </section>
  );
}
