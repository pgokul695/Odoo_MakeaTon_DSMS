"use client";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import {
  Density,
  RecentDestination,
  ReducedMotionPref,
  Theme,
  WorkspaceContext as WorkspaceData,
  fetchWorkspace,
  resetWorkspacePreferences,
  sanitizeReturnPath,
  savePreferences,
} from "../lib/api";
import { applyDensity, applyMotion, applyThemeChoice } from "../app/theme";

type WorkspaceContextValue = {
  workspace: WorkspaceData | null;
  loading: boolean;
  error: string;
  saving: boolean;
  commandPaletteOpen: boolean;
  setCommandPaletteOpen: (open: boolean) => void;
  reload: () => Promise<void>;
  switchSchool: (schoolId: string) => Promise<void>;
  updatePrefs: (
    patch: Parameters<typeof savePreferences>[0],
  ) => Promise<void>;
  resetPrefs: () => Promise<void>;
  recordRecent: (item: RecentDestination) => void;
  cycleTheme: () => Promise<void>;
};

const Ctx = createContext<WorkspaceContextValue | null>(null);

function applyGlobalPrefs(
  theme: Theme | null,
  density: Density,
  reducedMotion: ReducedMotionPref,
) {
  if (theme) applyThemeChoice(theme);
  applyDensity(density);
  applyMotion(reducedMotion);
}

export function WorkspaceProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [workspace, setWorkspace] = useState<WorkspaceData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  const reload = useCallback(async () => {
    setError("");
    try {
      const data = await fetchWorkspace();
      applyGlobalPrefs(
        data.global_preferences.theme,
        data.global_preferences.density,
        data.global_preferences.reduced_motion,
      );
      setWorkspace(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    const controller = new AbortController();

    const clearOnInvalidation = (reason: "session_expired" | "logout") => {
      if (!alive) return;
      controller.abort();
      setWorkspace(null);
      setCommandPaletteOpen(false);
      setLoading(false);
      if (reason === "session_expired") {
        setError("Your session ended. Redirecting to sign in…");
        const next = sanitizeReturnPath(location.pathname + location.search);
        const q = next !== "/dashboard" ? "&next=" + encodeURIComponent(next) : "";
        location.replace("/login?expired=1" + q);
      } else {
        location.replace("/login");
      }
    };

    const onCustomExpired = () => {
      if (!alive) return;
      controller.abort();
      setWorkspace(null);
      setCommandPaletteOpen(false);
      setError("Your session ended. Redirecting to sign in…");
    };

    const onStorage = (e: StorageEvent) => {
      if (e.key !== "firstgear_auth_event" || !e.newValue) return;
      try {
        const parsed = JSON.parse(e.newValue) as { type?: "session_expired" | "logout" };
        if (parsed.type) clearOnInvalidation(parsed.type);
      } catch {}
    };

    let ch: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      ch = new BroadcastChannel("firstgear_auth");
      ch.onmessage = (ev) => {
        const t = ev.data?.type;
        if (t === "session_expired" || t === "logout") clearOnInvalidation(t);
      };
    }

    window.addEventListener("firstgear:session-expired", onCustomExpired);
    window.addEventListener("storage", onStorage);

    fetchWorkspace()
      .then((data) => {
        if (!alive) return;
        applyGlobalPrefs(
          data.global_preferences.theme,
          data.global_preferences.density,
          data.global_preferences.reduced_motion,
        );
        setWorkspace(data);
      })
      .catch((e) => alive && setError((e as Error).message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
      controller.abort();
      ch?.close();
      window.removeEventListener("firstgear:session-expired", onCustomExpired);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const switchSchool = useCallback(
    async (schoolId: string) => {
      setSaving(true);
      setError("");
      try {
        await savePreferences({ school_id: schoolId });
        await reload();
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setSaving(false);
      }
    },
    [reload],
  );

  const updatePrefs = useCallback(
    async (patch: Parameters<typeof savePreferences>[0]) => {
      setSaving(true);
      setError("");
      try {
        await savePreferences({
          ...patch,
          target_school_id:
            patch.target_school_id ?? workspace?.school_id ?? undefined,
        });
        await reload();
      } catch (e) {
        setError((e as Error).message);
        throw e;
      } finally {
        setSaving(false);
      }
    },
    [reload, workspace],
  );

  const resetPrefs = useCallback(async () => {
    if (!workspace?.school_id) return;
    setSaving(true);
    setError("");
    try {
      await resetWorkspacePreferences(workspace.school_id);
      await reload();
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      setSaving(false);
    }
  }, [reload, workspace]);

  const recordRecent = useCallback(
    (item: RecentDestination) => {
      if (!workspace?.school_id) return;
      const existing = workspace.workspace_preferences.recent_destinations || [];
      const next = [
        item,
        ...existing.filter((x) => x.route !== item.route),
      ].slice(0, 8);
      savePreferences({
        target_school_id: workspace.school_id,
        recent_destinations: next,
      })
        .then(() => {
          setWorkspace((prev) =>
            prev
              ? {
                  ...prev,
                  workspace_preferences: {
                    ...prev.workspace_preferences,
                    recent_destinations: next,
                  },
                }
              : prev,
          );
        })
        .catch(() => {});
    },
    [workspace],
  );

  const cycleTheme = useCallback(async () => {
    const order: Theme[] = ["system", "light", "dark"];
    const current = workspace?.global_preferences.theme ?? "system";
    const next = order[(order.indexOf(current) + 1) % order.length];
    await updatePrefs({ theme: next });
  }, [updatePrefs, workspace]);

  return (
    <Ctx.Provider
      value={{
        workspace,
        loading,
        error,
        saving,
        commandPaletteOpen,
        setCommandPaletteOpen,
        reload,
        switchSchool,
        updatePrefs,
        resetPrefs,
        recordRecent,
        cycleTheme,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useWorkspace must be used within WorkspaceProvider");
  return ctx;
}
