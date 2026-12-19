"use client";
import { useState } from "react";
import { BarChart3, Play, Route } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { api } from "../../../lib/api";

type Stop = {
  request_id: string;
  learner_id: string;
  arrival_min: number;
  start_min: number;
  end_min: number;
  deadhead_distance_m: number;
  deadhead_duration_s: number;
  idle_before_min: number;
  pickup_lat: number;
  pickup_lon: number;
  dropoff_lat: number;
  dropoff_lon: number;
  dropoff_estimated: boolean;
  locked: boolean;
};

type RoutePlan = {
  vehicle_id: string;
  fleet_code: string;
  instructor_id: string;
  instructor_name: string;
  vehicle_category: string;
  total_deadhead_m: number;
  total_deadhead_s: number;
  total_idle_min: number;
  total_training_min: number;
  stops: Stop[];
};

type SolverResult = {
  solver_name: string;
  status: string;
  is_candidate_only: boolean;
  is_approximate: boolean;
  provider_name: string;
  solver_ms: number;
  matrix_ms: number;
  constraint_violations: string[];
  summary: {
    vehicles_used: number;
    total_vehicles: number;
    served_count: number;
    unserved_count: number;
    deadhead_km: number;
    deadhead_minutes: number;
    idle_minutes: number;
    training_minutes: number;
  };
  routes: RoutePlan[];
  unserved_requests: Array<{
    request_id: string;
    learner_id: string;
    reason_code: string;
    reason: string;
  }>;
};

type BenchmarkRow = {
  scenario_name: string;
  fleet_size: number;
  request_count: number;
  solver_name: string;
  served_count: number;
  unserved_count: number;
  constraint_violations_count: number;
  deadhead_km: number;
  deadhead_minutes: number;
  idle_minutes: number;
  occupied_training_minutes: number;
  fleet_utilization_pct: number;
  solver_ms: number;
  matrix_ms: number;
};

function fmtMin(m: number) {
  const hh = Math.floor(m / 60);
  const mm = m % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}

export default function RoutePreviewPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;

  const [solver, setSolver] = useState<"ortools_gls" | "greedy" | "naive">("ortools_gls");
  const [goal, setGoal] = useState<"deadhead" | "stability" | "balance" | "coverage">("deadhead");
  const [showAdvanced, setShowAdvanced] = useState(
    process.env.NEXT_PUBLIC_APP_DEBUG_UI === "true",
  );
  const [fleetMode, setFleetMode] = useState<"school" | "synthetic">("school");
  const [syntheticFleetSize, setSyntheticFleetSize] = useState(6);
  const [timeLimitMs, setTimeLimitMs] = useState(1500);
  const [selectedVehicleId, setSelectedVehicleId] = useState<string>("all");

  const [preview, setPreview] = useState<{
    candidate: SolverResult;
    baseline: SolverResult | null;
  } | null>(null);
  const [benchmarks, setBenchmarks] = useState<BenchmarkRow[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!school) return null;

  async function runPreview() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ candidate: SolverResult; baseline: SolverResult | null }>(
        `/schools/${school.id}/route-optimization/preview`,
        {
          solver_name: solver,
          time_limit_ms: timeLimitMs,
          include_baseline: true,
          synthetic_fleet_size: fleetMode === "synthetic" ? syntheticFleetSize : null,
        },
      );
      setPreview(res);
      setSelectedVehicleId("all");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runBenchmarks() {
    if (!school) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ results: BenchmarkRow[] }>(
        `/schools/${school.id}/route-optimization/benchmarks`,
        { fleet_sizes: [1, 3, 6, 18], seed: 42 },
      );
      setBenchmarks(res.results);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const cand = preview?.candidate;
  const visibleRoutes =
    cand?.routes.filter((r) => selectedVehicleId === "all" || r.vehicle_id === selectedVehicleId) ?? [];

  // Normalize coordinates for lightweight SVG schematic preview
  const allPoints = visibleRoutes.flatMap((rt) =>
    rt.stops.flatMap((s) => [
      { lat: s.pickup_lat, lon: s.pickup_lon },
      { lat: s.dropoff_lat, lon: s.dropoff_lon },
    ]),
  );
  const minLat = allPoints.length ? Math.min(...allPoints.map((p) => p.lat)) : 0;
  const maxLat = allPoints.length ? Math.max(...allPoints.map((p) => p.lat)) : 1;
  const minLon = allPoints.length ? Math.min(...allPoints.map((p) => p.lon)) : 0;
  const maxLon = allPoints.length ? Math.max(...allPoints.map((p) => p.lon)) : 1;
  const project = (lat: number, lon: number) => {
    const x = maxLon === minLon ? 160 : 20 + ((lon - minLon) / (maxLon - minLon)) * 280;
    const y = maxLat === minLat ? 100 : 180 - ((lat - minLat) / (maxLat - minLat)) * 160;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  };

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
              <Route size={22} /> Route planning
            </h1>
            <span className="badge">Preview only</span>
          </div>
          <p className="text-sm text-muted mt-0.5">
            Plan efficient vehicle routes and reduce empty travel between lessons.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="btn-quiet"
            onClick={() => setShowAdvanced((v) => !v)}
          >
            {showAdvanced ? "Hide advanced" : "Advanced"}
          </button>
          {showAdvanced && (
            <button
              type="button"
              className="btn-secondary inline-flex items-center gap-1.5"
              disabled={busy}
              onClick={() => void runBenchmarks()}
            >
              <BarChart3 size={15} /> Run benchmarks
            </button>
          )}
          <button
            type="button"
            className="btn-primary inline-flex items-center gap-1.5"
            disabled={busy}
            onClick={() => void runPreview()}
          >
            <Play size={15} /> {busy ? "Planning…" : "Generate improved plan"}
          </button>
        </div>
      </div>

      {error && (
        <div className="panel border-danger/40 text-danger text-sm" role="alert">
          {error}
        </div>
      )}

      <div className="panel flex flex-wrap items-center gap-3">
        <label className="grid gap-1 text-xs">
          <span>Optimization goal</span>
          <select
            value={goal}
            onChange={(e) => {
              const g = e.target.value as typeof goal;
              setGoal(g);
              setSolver(g === "coverage" ? "greedy" : "ortools_gls");
            }}
            className="w-auto"
          >
            <option value="deadhead">Reduce unnecessary driving</option>
            <option value="stability">Minimize changes to existing bookings</option>
            <option value="balance">Balance instructor workloads</option>
            <option value="coverage">Prioritize serving requested lessons</option>
          </select>
        </label>
        {showAdvanced && (
          <>
            <label className="grid gap-1 text-xs">
              <span>Solver</span>
              <select value={solver} onChange={(e) => setSolver(e.target.value as typeof solver)} className="w-auto">
                <option value="ortools_gls">OR-Tools (Guided Local Search)</option>
                <option value="greedy">Greedy Feasible Insertion</option>
                <option value="naive">Naive Chronological Baseline</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs">
              <span>Workload source</span>
              <select value={fleetMode} onChange={(e) => setFleetMode(e.target.value as typeof fleetMode)} className="w-auto">
                <option value="school">Current School Fleet</option>
                <option value="synthetic">Synthetic Scale Test</option>
              </select>
            </label>
            {fleetMode === "synthetic" && (
              <label className="grid gap-1 text-xs">
                <span>Fleet size</span>
                <select value={syntheticFleetSize} onChange={(e) => setSyntheticFleetSize(Number(e.target.value))} className="w-auto">
                  {[1, 3, 6, 18, 50].map((n) => (
                    <option key={n} value={n}>{n} vehicles</option>
                  ))}
                </select>
              </label>
            )}
            <label className="grid gap-1 text-xs">
              <span>Time budget</span>
              <select value={timeLimitMs} onChange={(e) => setTimeLimitMs(Number(e.target.value))} className="w-auto">
                <option value={500}>500 ms</option>
                <option value={1500}>1500 ms</option>
                <option value={3000}>3000 ms</option>
              </select>
            </label>
          </>
        )}
        {cand && (
          <label className="grid gap-1 text-xs ml-auto">
            <span>Filter vehicle</span>
            <select value={selectedVehicleId} onChange={(e) => setSelectedVehicleId(e.target.value)} className="w-auto">
              <option value="all">All vehicles ({cand.routes.length})</option>
              {cand.routes.map((rt) => (
                <option key={rt.vehicle_id} value={rt.vehicle_id}>
                  {rt.fleet_code} ({rt.stops.length} stops)
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {cand && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="panel py-3">
              <div className="text-xs text-muted">Served / Unserved</div>
              <div className="text-xl font-semibold">
                {cand.summary.served_count} / {cand.summary.unserved_count}
              </div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Deadhead distance</div>
              <div className="text-xl font-semibold">{cand.summary.deadhead_km} km</div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Avoidable idle</div>
              <div className="text-xl font-semibold">{cand.summary.idle_minutes} min</div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Solver latency</div>
              <div className="text-xl font-semibold">{cand.solver_ms} ms</div>
            </div>
            <div className="panel py-3">
              <div className="text-xs text-muted">Routing model</div>
              <div className="text-sm font-medium mt-1">
                {cand.provider_name} {cand.is_approximate ? "(Approximate)" : "(OSRM)"}
              </div>
            </div>
          </div>

          {preview?.baseline && (
            <div className="panel p-0 overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-xs uppercase text-muted">
                    <th className="p-3">Comparison</th>
                    <th className="p-3">Served</th>
                    <th className="p-3">Deadhead km</th>
                    <th className="p-3">Deadhead min</th>
                    <th className="p-3">Idle min</th>
                    <th className="p-3">Solver ms</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-[var(--border)]">
                    <td className="p-3 font-medium">Baseline ({preview.baseline.solver_name})</td>
                    <td className="p-3">{preview.baseline.summary.served_count}</td>
                    <td className="p-3">{preview.baseline.summary.deadhead_km} km</td>
                    <td className="p-3">{preview.baseline.summary.deadhead_minutes} min</td>
                    <td className="p-3">{preview.baseline.summary.idle_minutes} min</td>
                    <td className="p-3">{preview.baseline.solver_ms} ms</td>
                  </tr>
                  <tr>
                    <td className="p-3 font-medium">Candidate ({cand.solver_name})</td>
                    <td className="p-3">{cand.summary.served_count}</td>
                    <td className="p-3 font-semibold">{cand.summary.deadhead_km} km</td>
                    <td className="p-3">{cand.summary.deadhead_minutes} min</td>
                    <td className="p-3">{cand.summary.idle_minutes} min</td>
                    <td className="p-3">{cand.solver_ms} ms</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2 grid gap-3">
              {visibleRoutes.map((rt) => (
                <div key={rt.vehicle_id} className="panel grid gap-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold">
                      {rt.fleet_code} · {rt.instructor_name}
                      <span className="badge ml-2">{rt.vehicle_category}</span>
                    </div>
                    <div className="text-xs text-muted">
                      {rt.stops.length} stops · {(rt.total_deadhead_m / 1000).toFixed(2)} km deadhead · {rt.total_idle_min}m idle
                    </div>
                  </div>
                  {rt.stops.length === 0 ? (
                    <p className="text-xs text-muted">No assigned requests.</p>
                  ) : (
                    <div className="grid gap-1.5">
                      {rt.stops.map((st, idx) => (
                        <div key={st.request_id} className="text-xs p-2 rounded border border-[var(--border)] flex flex-wrap justify-between gap-2">
                          <span>
                            <strong>#{idx + 1}</strong> {st.request_id} · {fmtMin(st.start_min)}–{fmtMin(st.end_min)}
                            {st.dropoff_estimated ? " (return-to-pickup est.)" : ""}
                          </span>
                          <span className="text-muted">
                            Deadhead: {st.deadhead_distance_m}m · Idle: {st.idle_before_min}m
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <div className="panel grid gap-2 content-start">
              <h2 className="text-sm font-semibold">Coordinate Schematic</h2>
              <p className="text-xs text-muted">
                Schematic point-to-point node plot ({cand.is_approximate ? "approximate routing" : "OSRM"}).
              </p>
              <svg viewBox="0 0 320 200" className="w-full h-52 rounded border border-[var(--border)] bg-[var(--surface)]">
                {visibleRoutes.slice(0, 6).map((rt) =>
                  rt.stops.length > 1 ? (
                    <polyline
                      key={rt.vehicle_id}
                      fill="none"
                      stroke="var(--primary)"
                      strokeWidth="1.5"
                      strokeOpacity="0.65"
                      points={rt.stops.map((s) => project(s.pickup_lat, s.pickup_lon)).join(" ")}
                    />
                  ) : null,
                )}
                {visibleRoutes.flatMap((rt) =>
                  rt.stops.map((s) => {
                    const [cx, cy] = project(s.pickup_lat, s.pickup_lon).split(",");
                    return <circle key={s.request_id} cx={cx} cy={cy} r="3.5" fill="var(--primary)" />;
                  }),
                )}
              </svg>
            </div>
          </div>
        </>
      )}

      {benchmarks && (
        <div className="panel p-0 overflow-x-auto">
          <div className="p-3 border-b border-[var(--border)] font-semibold text-sm">
            Deterministic Benchmark Suite (Seed 42)
          </div>
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)] text-left uppercase text-muted">
                <th className="p-3">Scenario</th>
                <th className="p-3">Solver</th>
                <th className="p-3">Served</th>
                <th className="p-3">Violations</th>
                <th className="p-3">Deadhead km</th>
                <th className="p-3">Idle min</th>
                <th className="p-3">Latency ms</th>
              </tr>
            </thead>
            <tbody>
              {benchmarks.map((b) => (
                <tr key={`${b.scenario_name}-${b.solver_name}`} className="border-b border-[var(--border)] last:border-0">
                  <td className="p-3">{b.scenario_name} ({b.request_count} req)</td>
                  <td className="p-3 font-medium">{b.solver_name}</td>
                  <td className="p-3">{b.served_count}/{b.request_count}</td>
                  <td className="p-3">{b.constraint_violations_count}</td>
                  <td className="p-3">{b.deadhead_km}</td>
                  <td className="p-3">{b.idle_minutes}</td>
                  <td className="p-3">{b.solver_ms}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
