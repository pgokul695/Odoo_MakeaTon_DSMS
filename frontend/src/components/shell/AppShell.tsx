"use client";
import { useState } from "react";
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
import { api } from "../../lib/api";
import { getAuthorizedEntries } from "../../lib/registry";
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
          "hidden md:flex md:flex-col bg-surface border-r border-border shrink-0 transition-[width] " +
          (collapsed ? "md:w-20 p-3" : "md:w-64 p-5")
        }
      >
        <div className="flex items-center justify-between gap-2">
          {!collapsed && <Brand />}
          <button
            type="button"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="grid place-items-center size-11 rounded-xl text-muted hover:text-primary hover:bg-secondary shrink-0"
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

        <nav className="grid gap-1.5 mt-8">
          {sidebarItems.map((item) => {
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
                  "flex items-center gap-3 rounded-xl px-3 min-h-11 text-sm font-semibold no-underline hover:no-underline " +
                  (collapsed ? "justify-center " : "") +
                  (isActive
                    ? "bg-primary/10 text-primary"
                    : "text-foreground hover:bg-secondary")
                }
              >
                <RegistryIcon id={item.icon} size={20} />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
        </nav>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Topbar (Desktop & Mobile) */}
        <header className="sticky top-0 z-20 bg-surface border-b border-border flex items-center justify-between gap-2 px-4 py-3 md:px-8">
          <div className="flex items-center gap-2 min-w-0">
            <div className="md:hidden shrink-0">
              <Brand />
            </div>
            {school &&
              (workspace.schools.length === 1 ? (
                <span className="hidden sm:inline font-semibold text-sm truncate">
                  {school.name}
                </span>
              ) : (
                <select
                  className="min-w-0 max-w-48 sm:max-w-64 text-sm py-1.5 min-h-10"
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
              ))}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {/* Command Palette Trigger */}
            <button
              type="button"
              aria-label="Open search and commands"
              className="flex items-center gap-2 rounded-full border border-border bg-secondary px-3 min-h-11 text-sm text-muted hover:text-primary hover:border-primary"
              onClick={() => setCommandPaletteOpen(true)}
            >
              <Search size={17} aria-hidden />
              <span className="hidden sm:inline">Search…</span>
              <kbd className="hidden lg:inline-block text-xs px-1.5 py-0.5 rounded bg-surface border border-border">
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
              className="relative grid place-items-center size-11 rounded-full border border-border bg-surface text-muted hover:text-primary no-underline"
            >
              <Bell size={18} aria-hidden />
              {unread > 0 && (
                <span className="absolute -top-1 -right-1 min-w-5 h-5 px-1 rounded-full bg-primary text-[var(--on-primary)] text-[11px] font-bold grid place-items-center">
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </Link>

            {/* Account Menu */}
            <details className="relative shrink-0">
              <summary
                aria-label="Account menu"
                className="cursor-pointer flex items-center gap-2 min-h-11 list-none"
              >
                <span className="badge">
                  {workspace.user.name.slice(0, 2).toUpperCase()}
                </span>
                <ChevronDown size={16} aria-hidden />
              </summary>
              <div className="panel absolute w-64 right-0 mt-2 shadow-lg z-30 grid gap-3">
                <div className="min-w-0">
                  <p className="font-semibold truncate">{workspace.user.name}</p>
                  <p className="text-xs text-muted truncate">
                    {workspace.user.email}
                  </p>
                </div>
                <ThemeSwitcher authenticated />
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
        <main className="flex-1 w-full max-w-6xl mx-auto p-4 sm:p-6 md:p-8 pb-24 md:pb-10 min-w-0">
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
