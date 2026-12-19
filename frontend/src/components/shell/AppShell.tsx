"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  ChevronDown,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
} from "lucide-react";
import Brand from "../../app/brand";
import ThemeSwitcher from "../../app/theme";
import { api, broadcastAuthEvent } from "../../lib/api";
import { getAuthorizedEntries, type NavGroup } from "../../lib/registry";
import { useWorkspace } from "../WorkspaceContext";
import { Drawer } from "../ui/Drawer";
import { CommandPalette } from "./CommandPalette";
import { RegistryIcon } from "./RegistryIcon";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    workspace,
    loading,
    error,
    saving,
    switchSchool,
    updatePrefs,
    setCommandPaletteOpen,
    recordRecent,
  } = useWorkspace();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    if (typeof window === "undefined") {
      return { Overview: true, People: true, Training: true, Fleet: true, Finance: true, Administration: false };
    }
    try {
      const saved = localStorage.getItem("firstgear_nav_groups");
      if (saved) return JSON.parse(saved);
    } catch {}
    return { Overview: true, People: true, Training: true, Fleet: true, Finance: true, Administration: false };
  });

  const activeGroup = useMemo(() => {
    if (!workspace?.active_school) return null;
    const entries = getAuthorizedEntries(workspace.active_school, "sidebar");
    const match = entries.find((e) =>
      e.href === "/dashboard"
        ? pathname === "/dashboard"
        : Boolean(e.href && pathname.startsWith(e.href)),
    );
    return match?.navGroup ?? null;
  }, [workspace, pathname]);

  function toggleGroup(group: string) {
    setOpenGroups((prev) => {
      const next = { ...prev, [group]: !prev[group] };
      try {
        localStorage.setItem("firstgear_nav_groups", JSON.stringify(next));
      } catch {}
      return next;
    });
  }

  if (loading && !workspace) {
    return (
      <div className="min-h-dvh grid place-items-center p-8" role="status">
        Loading workspace…
      </div>
    );
  }

  if (!workspace) {
    return (
      <div className="min-h-dvh grid place-items-center p-6">
        <div className="panel max-w-md w-full grid gap-4">
          <p role="alert">{error || "Unable to load workspace."}</p>
          <button
            type="button"
            className="btn"
            onClick={() => location.reload()}
          >
            Try again
          </button>
        </div>
      </div>
    );
  }

  const school = workspace.active_school;
  if (!school && workspace.schools.length > 1) {
    return (
      <main className="min-h-dvh grid place-items-center p-4">
        <section className="auth panel w-full max-w-md grid gap-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Brand />
            <ThemeSwitcher authenticated />
          </div>
          <h1>Choose a school</h1>
          <p className="text-muted">Signed in as {workspace.user.email}</p>
          {error && <p role="alert">{error}</p>}
          {workspace.schools.map((row) => (
            <button
              key={row.id}
              type="button"
              disabled={saving}
              className="panel text-left hover:border-primary"
              onClick={() => switchSchool(row.id)}
            >
              <strong>{row.name}</strong>
              <span className="block text-muted text-sm capitalize">
                {row.roles.join(", ")}
              </span>
            </button>
          ))}
          <button
            type="button"
            className="action text-left"
            onClick={() =>
              api("/auth/logout", {})
                .then(() => location.replace("/login"))
                .catch((e) => setLogoutError((e as Error).message))
            }
          >
            Sign out
          </button>
          {logoutError && <p role="alert">{logoutError}</p>}
        </section>
      </main>
    );
  }

  const sidebarItems = getAuthorizedEntries(school, "sidebar");
  const mobilePrimary = getAuthorizedEntries(school, "mobile_nav")
    .filter((e) => e.mobilePrimary)
    .slice(0, 4);
  const collapsed = workspace.workspace_preferences.sidebar_collapsed;
  const unread = workspace.unread_notifications;
  const activeEntry = sidebarItems.find((e) =>
    e.href === "/dashboard"
      ? pathname === "/dashboard"
      : e.href && pathname.startsWith(e.href),
  );

  async function signOut() {
    try {
      await api("/auth/logout", {});
      broadcastAuthEvent("logout");
      location.replace("/login");
      location.replace("/login");
    } catch (e) {
      setLogoutError((e as Error).message);
    }
  }

  return (
    <div className="min-h-dvh bg-background md:flex overflow-x-hidden">
      <CommandPalette />

      {/* Desktop Collapsible Sidebar */}
      <aside
        aria-label="Primary navigation"
        className={
          "hidden md:flex md:flex-col bg-[var(--card)] border-r border-border shrink-0 transition-[width] duration-200 ease-[var(--ease-shared)] " +
          (collapsed ? "md:w-20 p-3" : "md:w-64 p-5")
        }
      >
        <div className="flex items-center justify-between gap-2">
          {!collapsed && <Brand />}
          <button
            type="button"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="grid place-items-center size-11 rounded-xl text-muted hover:text-foreground hover:bg-[var(--card-elevated)] shrink-0"
            onClick={() =>
              updatePrefs({ sidebar_collapsed: !collapsed }).catch(() => {})
            }
          >
            {collapsed ? (
              <PanelLeftOpen size={19} />
            ) : (
              <PanelLeftClose size={19} />
            )}
          </button>
        </div>

        <nav className="grid gap-3 mt-6 overflow-y-auto pr-0.5">
          {(["Overview", "People", "Training", "Fleet", "Finance", "Administration"] as NavGroup[]).map(
            (group) => {
              const items = sidebarItems.filter((i) => (i.navGroup ?? "Overview") === group);
              if (items.length === 0) return null;
              const isOpen = collapsed || openGroups[group] !== false || group === activeGroup;
              return (
                <div key={group} className="grid gap-1">
                  {!collapsed && group !== "Overview" && (
                    <button
                      type="button"
                      onClick={() => toggleGroup(group)}
                      aria-expanded={isOpen}
                      className="flex items-center justify-between px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-muted hover:text-foreground"
                    >
                      <span>{group}</span>
                      <ChevronDown
                        size={13}
                        className={`transition-transform ${isOpen ? "" : "-rotate-90"}`}
                        aria-hidden
                      />
                    </button>
                  )}
                  {isOpen &&
                    items.map((item) => {
                      const isActive =
                        item.href === "/dashboard"
                          ? pathname === "/dashboard"
                          : Boolean(item.href && pathname.startsWith(item.href));
                      return (
                        <Link
                          key={item.id}
                          href={item.href || "/dashboard"}
                          title={collapsed ? item.label : undefined}
                          onClick={() =>
                            item.href &&
                            recordRecent({
                              id: item.id,
                              label: item.label,
                              route: item.href,
                            })
                          }
                          className={
                            "flex items-center gap-3 rounded-xl px-3 min-h-10 text-sm font-semibold no-underline hover:no-underline border " +
                            (collapsed ? "justify-center " : "") +
                            (isActive
                              ? "bg-[var(--card-elevated)] border-[var(--border-accent)] text-primary shadow-2xs"
                              : "border-transparent text-muted hover:text-foreground hover:bg-[var(--card-elevated)]")
                          }
                        >
                          <RegistryIcon id={item.icon} size={18} />
                          {!collapsed && <span className="truncate">{item.label}</span>}
                        </Link>
                      );
                    })}
                </div>
              );
            },
          )}
        </nav>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Topbar (Desktop & Mobile) */}
        <header className="nav-glass sticky top-0 z-20 border-b border-border flex items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-10">
          <div className="flex items-center gap-3 min-w-0">
            <div className="md:hidden shrink-0">
              <Brand />
            </div>
            {school && (
              <div className="hidden sm:flex items-center gap-2.5 min-w-0">
                {workspace.schools.length === 1 ? (
                  <span className="font-semibold text-sm truncate text-foreground">
                    {school.name}
                  </span>
                ) : (
                  <select
                    className="min-w-0 max-w-52 sm:max-w-64 text-sm py-1.5 min-h-10"
                    aria-label="Active school"
                    value={school.id}
                    disabled={saving}
                    onChange={(e) => switchSchool(e.target.value)}
                  >
                    {workspace.schools.map((row) => (
                      <option key={row.id} value={row.id}>
                        {row.name}
                      </option>
                    ))}
                  </select>
                )}
                <span className="hidden lg:inline-flex items-center gap-1.5 rounded-full border border-border bg-[var(--card)] px-2.5 py-0.5 text-xs font-medium text-muted capitalize">
                  <span
                    className="size-1.5 rounded-full bg-[var(--accent-2)]"
                    aria-hidden
                  />
                  {school.roles.join(", ")}
                </span>
                {school.enabled_extensions.includes("multi_branch") &&
                  (school.branches?.length ?? 0) > 0 && (
                    <select
                      className="min-w-0 max-w-44 sm:max-w-52 text-xs py-1 min-h-8"
                      aria-label="Active branch"
                      value={workspace.workspace_preferences.selected_branch_id ?? ""}
                      disabled={saving}
                      onChange={(e) =>
                        updatePrefs({
                          selected_branch_id: e.target.value || null,
                        }).catch(() => {})
                      }
                    >
                      <option value="">All branches</option>
                      {school.branches!.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name}
                        </option>
                      ))}
                    </select>
                  )}
              </div>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {/* Command Palette Trigger */}
            <button
              type="button"
              aria-label="Open search and commands"
              className="flex items-center gap-2 rounded-full border border-border bg-[var(--card)] px-3.5 min-h-10 text-sm text-muted hover:text-foreground hover:border-[var(--border-accent)]"
              onClick={() => setCommandPaletteOpen(true)}
            >
              <Search size={16} aria-hidden />
              <span className="hidden sm:inline">Search…</span>
              <kbd className="hidden lg:inline-block text-[11px] px-1.5 py-0.5 rounded bg-[var(--card-elevated)] border border-border text-[var(--faint-foreground)]">
                Ctrl+K
              </kbd>
            </button>

            {/* Notifications Link */}
            <Link
              href="/notifications"
              aria-label={
                unread > 0
                  ? `Notifications (${unread} unread)`
                  : "Notifications"
              }
              className="relative grid place-items-center size-10 rounded-full border border-border bg-[var(--card)] text-muted hover:text-foreground hover:border-[var(--border-accent)] no-underline"
            >
              <Bell size={17} aria-hidden />
              {unread > 0 && (
                <span className="absolute -top-1 -right-1 min-w-5 h-5 px-1 rounded-full bg-[var(--accent-2)] text-[var(--on-primary)] text-[11px] font-bold grid place-items-center">
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </Link>

            {/* Account Menu */}
            <details className="relative shrink-0">
              <summary
                aria-label="Account menu"
                className="cursor-pointer flex items-center gap-2 min-h-10 list-none rounded-full border border-border bg-[var(--card)] pl-1.5 pr-2.5 hover:border-[var(--border-accent)]"
              >
                <span className="grid place-items-center size-7 rounded-full bg-primary/15 text-primary text-xs font-bold">
                  {workspace.user.name.slice(0, 2).toUpperCase()}
                </span>
                <ChevronDown size={15} className="text-muted" aria-hidden />
              </summary>
              <div className="panel absolute w-72 right-0 mt-2 shadow-xl z-30 grid gap-3">
                <div className="min-w-0 border-b border-border pb-3">
                  <p className="font-semibold truncate">{workspace.user.name}</p>
                  <p className="text-xs text-muted truncate">
                    {workspace.user.email}
                  </p>
                  {school && (
                    <p className="text-xs text-[var(--faint-foreground)] mt-1 capitalize">
                      {school.roles.join(", ")} · {school.timezone}
                    </p>
                  )}
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-muted">Theme</span>
                  <ThemeSwitcher authenticated />
                </div>
                <Link
                  href="/settings"
                  className="text-sm font-semibold py-1"
                >
                  Workspace settings
                </Link>
                <button
                  type="button"
                  className="action flex items-center gap-2 text-left"
                  onClick={signOut}
                >
                  <LogOut size={17} aria-hidden />
                  Sign out
                </button>
              </div>
            </details>
          </div>
        </header>

        {/* Main Content */}
        <main className="flex-1 w-full px-4 sm:px-6 lg:px-10 py-6 pb-24 md:pb-10 min-w-0">
          {school && activeEntry && (
            <p className="text-xs font-medium text-muted mb-2">
              {school.name} / {activeEntry.label}
            </p>
          )}
          {(error || logoutError) && (
            <p role="alert" className="mb-4">
              {error || logoutError}
            </p>
          )}
          {!school ? (
            <div className="panel">
              <p>No active school memberships. Contact your school administrator.</p>
            </div>
          ) : (
            children
          )}
        </main>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 inset-x-0 z-20 bg-surface border-t border-border flex items-center justify-around px-2 py-1 pb-[max(0.25rem,env(safe-area-inset-bottom))]"
      >
        {mobilePrimary.map((item) => {
          const isActive =
            item.href === "/dashboard"
              ? pathname === "/dashboard"
              : Boolean(item.href && pathname.startsWith(item.href));
          return (
            <Link
              key={item.id}
              href={item.href || "/dashboard"}
              className={
                "flex flex-col items-center justify-center gap-0.5 min-h-12 min-w-14 px-2 py-1 rounded-xl text-[11px] font-semibold no-underline " +
                (isActive ? "text-primary bg-primary/10" : "text-muted")
              }
            >
              <RegistryIcon id={item.icon} size={19} />
              <span className="truncate max-w-16">{item.label}</span>
            </Link>
          );
        })}
        <button
          type="button"
          aria-label="More navigation"
          className="flex flex-col items-center justify-center gap-0.5 min-h-12 min-w-14 px-2 py-1 rounded-xl text-[11px] font-semibold text-muted"
          onClick={() => setMobileMenuOpen(true)}
        >
          <Menu size={19} aria-hidden />
          <span>More</span>
        </button>
      </nav>

      {/* Mobile More Drawer */}
      <Drawer
        open={mobileMenuOpen}
        title="Navigation"
        description={school?.name}
        onClose={() => setMobileMenuOpen(false)}
      >
        <div className="grid gap-2">
          {sidebarItems.map((item) => (
            <Link
              key={item.id}
              href={item.href || "/dashboard"}
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-3 p-3 rounded-xl hover:bg-secondary no-underline text-foreground font-semibold"
            >
              <RegistryIcon id={item.icon} size={20} />
              <div>
                <div>{item.label}</div>
                <div className="text-xs text-muted font-normal">
                  {item.description}
                </div>
              </div>
            </Link>
          ))}
        </div>
      </Drawer>
    </div>
  );
}
