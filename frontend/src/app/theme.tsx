"use client";
import { useEffect, useState } from "react";
import { Sun, Moon, Monitor } from "lucide-react";
import {
  savePreferences,
  Theme,
  Density,
  ReducedMotionPref,
  Account,
} from "../lib/api";

export function applyDensity(density: Density) {
  document.documentElement.dataset.density = density;
  try {
    localStorage.setItem("density", density);
  } catch {}
}

export function applyMotion(motion: ReducedMotionPref) {
  document.documentElement.dataset.motion =
    motion === "system"
      ? matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "reduce"
        : "no-preference"
      : motion;
  try {
    localStorage.setItem("reduced_motion", motion);
  } catch {}
}

function read(): Theme {
  try {
    const choice = localStorage.getItem("theme");
    if (choice === "light" || choice === "dark") return choice;
  } catch {}
  return "system";
}
function apply(choice: Theme) {
  document.documentElement.dataset.theme =
    choice === "system"
      ? matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light"
      : choice;
  try {
    localStorage.setItem("theme", choice);
  } catch {}
  window.dispatchEvent(new Event("themechange"));
}
export function applyThemeChoice(choice: Theme) {
  apply(choice);
}
export async function syncTheme(account: Account) {
  if (account.theme) apply(account.theme);
  else await savePreferences({ theme: read() });
}

export default function ThemeSwitcher({
  authenticated = false,
}: {
  authenticated?: boolean;
}) {
  const [choice, set] = useState<Theme>("system"),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    function update() {
      set(read());
    }
    function change() {
      if (read() === "system") apply("system");
    }
    update();
    window.addEventListener("themechange", update);
    media.addEventListener("change", change);
    return () => {
      window.removeEventListener("themechange", update);
      media.removeEventListener("change", change);
    };
  }, []);
  return (
    <div>
      <div
        aria-label="Appearance"
        role="group"
        className="inline-flex items-center gap-1 rounded-full border border-border bg-[var(--card)] p-1 shadow-xs"
      >
        {(
          [
            ["light", Sun],
            ["system", Monitor],
            ["dark", Moon],
          ] as const
        ).map(([mode, Icon]) => (
          <button
            key={mode}
            type="button"
            title={mode + " theme"}
            aria-label={mode + " theme"}
            aria-pressed={choice === mode}
            disabled={busy}
            className="grid place-items-center size-8 rounded-full text-muted hover:text-foreground aria-pressed:bg-primary aria-pressed:text-[var(--on-primary)] aria-pressed:shadow-xs"
            onClick={async () => {
              wait(true);
              fail("");
              try {
                if (authenticated) await savePreferences({ theme: mode });
                apply(mode);
                set(mode);
              } catch (e) {
                fail((e as Error).message);
              } finally {
                wait(false);
              }
            }}
          >
            <Icon size={16} />
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
