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
