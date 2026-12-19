"use client";
import { useCallback, useEffect, useState } from "react";
import { Blocks } from "lucide-react";
import { useWorkspace } from "../../../../components/WorkspaceContext";
import {
  ExtensionInfo,
  fetchSchoolExtensions,
  updateSchoolExtension,
} from "../../../../lib/api";

export default function ExtensionsPage() {
  const { workspace, reload } = useWorkspace();
  const school = workspace?.active_school;
  const [extensions, setExtensions] = useState<ExtensionInfo[] | null>(null);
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

  return (
    <div className="grid gap-6">
      <div>
        <h1>Extensions & capabilities</h1>
        <p className="text-sm text-muted mt-1">
          Optional first-party business modules for {school.name}. Planned
          extensions remain unavailable until their operational backend modules
          are implemented.
        </p>
      </div>

      {error && <p role="alert">{error}</p>}

      <section className="panel grid gap-3">
        <h2>Active school capabilities</h2>
        <div className="flex flex-wrap gap-2">
          {school.capabilities.map((cap) => (
            <span key={cap} className="badge">
              {cap}
            </span>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {extensions === null ? (
          <p className="text-sm text-muted">Loading extension catalog…</p>
        ) : (
          extensions.map((ext) => (
            <article key={ext.id} className="panel grid gap-3 content-between">
              <div className="grid gap-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Blocks size={18} className="text-primary shrink-0" />
                    <h3 className="text-base">{ext.name}</h3>
                  </div>
                  <span
                    className={
                      ext.enabled
                        ? "badge"
                        : ext.status === "planned"
                          ? "badge off"
                          : "badge"
                    }
                  >
                    {ext.enabled
                      ? "Enabled"
                      : ext.status === "planned"
                        ? "Planned"
                        : "Available"}
                  </span>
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
                  {ext.capabilities.length} capabilities
                </span>
                {ext.status === "available" && canManage ? (
                  <button
                    type="button"
                    disabled={busyId === ext.id}
                    className="action min-h-11 px-3"
                    onClick={() => toggleExtension(ext)}
                  >
                    {ext.enabled ? "Disable" : "Enable"}
                  </button>
                ) : (
                  <span className="text-xs text-muted">
                    {ext.status === "planned"
                      ? "Not yet implemented"
                      : "Read-only"}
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
