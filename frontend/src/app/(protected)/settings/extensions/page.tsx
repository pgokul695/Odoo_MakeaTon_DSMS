"use client";
import { useCallback, useEffect, useState } from "react";
import { Blocks } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import { StatusBadge } from "../../../../components/ui/StatusBadge";
import {
  ExtensionInfo,
  fetchSchoolExtensions,
  updateSchoolExtension,
} from "../../../../lib/api";

const DEBUG_UI = process.env.NEXT_PUBLIC_APP_DEBUG_UI === "true";

const CAPABILITY_LABELS: Record<string, string> = {
  "core.auth": "Account security",
  "core.workspace": "Workspace layout",
  "core.search": "Global search",
  "core.notifications": "Notifications & alerts",
  "core.members": "School user directory",
  "core.learners": "Learner profiles",
  "core.instructors": "Instructor profiles",
  "core.guardians": "Parent & guardian access",
  "core.crm": "Enquiry management",
  "core.referrals": "Referral tracking",
  "core.courses": "Course catalogue",
  "core.enrollments": "Enrollments",
  "core.documents": "Document review",
  "core.transport": "Transport lookups",
  "core.availability": "Instructor availability",
  "core.fleet": "Fleet management",
  "core.routing_optimization": "Route planning",
  "core.scheduling": "Lesson scheduling",
  "core.finance": "Finance & payments",
  "core.learning": "Learning & assessments",
  "core.licences": "Licence management",
  "core.analytics": "Business reports",
  "garage.work_orders": "Repair work orders",
  "garage.parts_inventory": "Spare parts inventory",
  "garage.inspections": "Post-repair safety inspections",
};

function labelCapability(cap: string): string {
  return CAPABILITY_LABELS[cap] ?? cap.replace(/[._]/g, " ");
}

export default function ExtensionsPage() {
  const { workspace, reload } = useWorkspace();
  const school = workspace?.active_school;
  const [extensions, setExtensions] = useState<ExtensionInfo[] | null>(null);
  const [showPlanned, setShowPlanned] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const allowed = school?.permissions.includes("extensions.read");
  const canManage = school?.permissions.includes("extensions.manage");

  const load = useCallback(async () => {
    if (!school || !allowed) return;
    setError("");
    try {
      const res = await fetchSchoolExtensions(school.id);
      setExtensions(res.items);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [school, allowed]);

  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    fetchSchoolExtensions(school.id)
      .then((res) => alive && setExtensions(res.items))
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, allowed]);

  if (!school) return null;
  if (!allowed) {
    return (
      <div className="panel">
        <h1>Extensions</h1>
        <p role="alert" className="mt-4">
          Only school owners and administrators can inspect school extensions.
        </p>
      </div>
    );
  }

  async function toggleExtension(ext: ExtensionInfo) {
    if (!school || ext.status !== "available") return;
    setBusyId(ext.id);
    setError("");
    try {
      await updateSchoolExtension(school.id, ext.id, { enabled: !ext.enabled });
      await load();
      await reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  const availableExts = (extensions ?? []).filter((e) => e.status === "available");
  const plannedExts = (extensions ?? []).filter((e) => e.status === "planned");

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Extensions</h1>
          <p className="text-sm text-muted mt-1">
            Optional modules and active school features for {school.name}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setShowDetails((v) => !v)}
          >
            {showDetails ? "Hide active features" : "View active features"}
          </button>
          {plannedExts.length > 0 && (
            <button
              type="button"
              className="btn-quiet"
              onClick={() => setShowPlanned((v) => !v)}
            >
              {showPlanned ? "Hide upcoming" : `Upcoming (${plannedExts.length})`}
            </button>
          )}
        </div>
      </div>

      {error && <p role="alert">{error}</p>}

      {showDetails && (
        <section className="panel grid gap-3">
          <h2>Active features</h2>
          <div className="flex flex-wrap gap-2">
            {school.capabilities.map((cap) => (
              <span key={cap} className="badge">
                {labelCapability(cap)}
                {DEBUG_UI && canManage ? ` (${cap})` : ""}
              </span>
            ))}
          </div>
        </section>
      )}

      <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {extensions === null ? (
          <p className="text-sm text-muted">Loading extensions…</p>
        ) : (
          (showPlanned ? [...availableExts, ...plannedExts] : availableExts).map((ext) => (
            <article key={ext.id} className="panel grid gap-3 content-between">
              <div className="grid gap-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Blocks size={18} className="text-primary shrink-0" />
                    <h3 className="text-base">{ext.name}</h3>
                  </div>
                  <StatusBadge
                    status={ext.enabled ? "ACTIVE" : ext.status === "planned" ? "DRAFT" : "ISSUED"}
                    label={ext.enabled ? "Enabled" : ext.status === "planned" ? "Upcoming" : "Available"}
                  />
                </div>
                <p className="text-sm text-muted">{ext.description}</p>
                {ext.responsibility_contract && (
                  <p className="text-xs text-muted border-l-2 border-border pl-2.5">
                    {ext.responsibility_contract}
                  </p>
                )}
              </div>

              <div className="flex items-center justify-between gap-2 pt-2 border-t border-border">
                <span className="text-xs text-muted">
                  {ext.capabilities.map(labelCapability).join(", ") || "Module"}
                </span>
                {ext.status === "available" && canManage ? (
                  <button
                    type="button"
                    disabled={busyId === ext.id}
                    className={ext.enabled ? "btn-secondary" : "btn-primary"}
                    onClick={() => toggleExtension(ext)}
                  >
                    {ext.enabled ? "Disable" : "Enable"}
                  </button>
                ) : (
                  <span className="text-xs text-muted">
                    {ext.status === "planned" ? "Unavailable" : "Read-only"}
                  </span>
                )}
              </div>
            </article>
          ))
        )}
      </section>
    </div>
  );
}
