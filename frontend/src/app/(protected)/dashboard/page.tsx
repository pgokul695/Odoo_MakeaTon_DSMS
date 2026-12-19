"use client";
import { useState, useEffect } from "react";
import {
  LayoutDashboard,
  Users,
  LogOut,
  Menu,
  X,
  MailPlus,
  ChevronDown,
} from "lucide-react";
import Brand from "../../brand";
import {
  api,
  Account,
  School,
  Member,
  Invite,
  session,
  savePreferences,
} from "../../../lib/api";
import ThemeSwitcher, { syncTheme } from "../../theme";

function Directory({ school: s }: { school: School }) {
  const [members, set] = useState<Member[]>(),
    [invites, list] = useState<Invite[]>([]),
    [error, fail] = useState(""),
    [version, reload] = useState(0),
    [busy, wait] = useState(false);
  const path = "/schools/" + s.id;
  useEffect(() => {
    let alive = true;
    Promise.all([
      api<Member[]>(path + "/members"),
      api<Invite[]>(path + "/invitations"),
    ])
      .then(([rows, t]) => {
        if (alive) {
          set(rows);
          list(t);
        }
      })
      .catch((e) => fail(e.message));
    return () => {
      alive = false;
    };
  }, [version, path]);
  async function change(url: string, data: object = {}, method = "POST") {
    wait(true);
    fail("");
    try {
      await api(url, data, method);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
      reload((v) => v + 1);
    }
  }
  return (
    <fieldset disabled={busy} className="min-w-0 grid gap-5">
      <h2>School users</h2>
      <form
        className="panel flex flex-wrap gap-4 items-end"
        onSubmit={(e) => {
          e.preventDefault();
          change("/auth/invitations", {
            school_id: s.id,
            ...Object.fromEntries(new FormData(e.currentTarget)),
          });
        }}
      >
        <label className="flex-1 min-w-40">
          Email address
          <input required type="email" name="email" />
        </label>
        <label>
          Role
          <select name="role" defaultValue="student">
            {s.grants.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <button className="btn">
          <MailPlus size={18} />
          Invite user
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      {invites.length > 0 && (
        <section className="panel">
          <h3>Open invitations</h3>
          {invites.map((i) => (
            <div key={i.id} className="row">
              <div className="flex-1">
                {i.email} · {i.role}
                <small className="block">
                  Expires{" "}
                  {new Date(i.expires).toLocaleString("en-IN", {
                    timeZone: s.timezone,
                  })}{" "}
                  ({s.timezone})
                </small>
              </div>
              {s.grants.includes(i.role) &&
                ["resend", "revoke"].map((a) => (
                  <button
                    key={a}
                    className="action"
                    onClick={() =>
                      change(
                        "/auth/invitations/" +
                          i.id +
                          "/" +
                          a +
                          "?school_id=" +
                          s.id,
                      )
                    }
                  >
                    {a}
                  </button>
                ))}
            </div>
          ))}
        </section>
      )}
      <section className="panel">
        <h3>Members</h3>
        {!members && !error && "Loading…"}
        {members?.map((t) => {
          const patch = (data: object) =>
            change(path + "/members/" + t.id, data, "PATCH");
          return (
            <div key={t.id} className="row">
              <div className="flex-1 min-w-44">
                <strong>{t.name}</strong>
                <p className="text-sm text-muted">{t.email}</p>
              </div>
              <span className="text-sm">{t.roles.join(", ")}</span>
              <span className={t.active ? "badge" : "badge off"}>
                {!t.active ? "Inactive" : t.verified ? "Active" : "Pending"}
              </span>
              {t.id !== s.member &&
                t.roles.every((r) => s.grants.includes(r)) && (
                  <>
                    <select
                      aria-label={"Manage roles for " + t.name}
                      value=""
                      onChange={(e) => {
                        const [a, r] = e.target.value.split(" ");
                        patch({ [a]: r });
                      }}
                    >
                      <option value="">Roles</option>
                      {s.grants
                        .filter(
                          (r) => !t.roles.includes(r) || t.roles.length > 1,
                        )
                        .map((r) => (
                          <option key={r}>
                            {t.roles.includes(r) ? "remove" : "add"} {r}
                          </option>
                        ))}
                    </select>
                    <button
                      className="action"
                      onClick={() => patch({ active: !t.active })}
                    >
                      {t.active ? "Deactivate" : "Activate"}
                    </button>
                  </>
                )}
            </div>
          );
        })}
      </section>
    </fieldset>
  );
}
export default function Dashboard() {
  const [account, set] = useState<Account>(),
    [error, fail] = useState(""),
    [selecting, select] = useState(false),
    [saving, wait] = useState(false),
    [users, manage] = useState(false),
    [open, toggle] = useState(false);
  useEffect(() => {
    let live = true;
    session()
      .then(async (data) => {
        if (!live) return;
        await syncTheme(data);
        if (!live) return;
        select(data.schools.length > 1 && !data.school_id);
        set(data);
      })
      .catch((e) => fail(e.message));
    return () => {
      live = false;
    };
  }, []);
  async function changeSchool(id: string) {
    wait(true);
    fail("");
    try {
      await savePreferences({ school_id: id });
      set(await session());
      manage(false);
      select(false);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  if (!account)
    return (
      <div className="p-8" role="status">
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button className="action" onClick={() => location.reload()}>
              Try again
            </button>
          </>
        ) : (
          "Loading workspace…"
        )}
      </div>
    );
  const s =
    account.schools.find((row) => row.id === account.school_id) ??
    (account.schools.length === 1 ? account.schools[0] : undefined);
  const admin = s?.permissions.includes("members.manage");
  if (selecting || (!s && account.schools.length > 1))
    return (
      <main className="min-h-dvh grid place-items-center p-4">
        <section className="auth panel w-full max-w-md grid gap-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Brand />
            <ThemeSwitcher authenticated />
          </div>
          <h1>Choose a school</h1>
          <p className="text-muted">Signed in as {account.email}</p>
          {error && <p role="alert">{error}</p>}
          {account.schools.map((row) => (
            <button
              key={row.id}
              disabled={saving}
              className="panel text-left hover:border-primary"
              onClick={() => changeSchool(row.id)}
            >
              <strong>{row.name}</strong>
              <span className="block text-muted text-sm capitalize">
                {row.roles.join(", ")}
              </span>
            </button>
          ))}
          <button
            className="action"
            onClick={() =>
              api("/auth/logout", {})
                .then(() => location.replace("/login"))
                .catch((e) => fail(e.message))
            }
          >
            Sign out
          </button>
        </section>
      </main>
    );
  return (
    <div className="min-h-dvh bg-background md:flex">
      <aside
        className={
          (open ? "block" : "hidden") +
          " md:block bg-surface border-r border-border p-6 md:w-64 shrink-0"
        }
      >
        <Brand />
        <nav className="grid gap-2 mt-12">
          {(
            [
              ["Overview", LayoutDashboard],
              ["School users", Users],
            ] as const
          ).map(([label, Icon], i) =>
            !i || admin ? (
              <button
                key={i}
                className={
                  "flex gap-3 rounded-lg p-3 " +
                  (users === !!i ? "bg-primary/10 text-primary" : "")
                }
                onClick={() => {
                  manage(!!i);
                  toggle(false);
                }}
              >
                <Icon size={20} />
                {String(label)}
              </button>
            ) : null,
          )}
        </nav>
      </aside>
      <div className="flex-1 min-w-0">
        <header className="bg-surface border-b border-border flex items-center justify-between gap-3 p-4 md:px-10">
          <button
            aria-label="Navigation"
            className="md:hidden grid place-items-center size-11 shrink-0"
            aria-expanded={open}
            onClick={() => toggle(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
          {s &&
            (account.schools.length === 1 ? (
              <span className="min-w-0 font-semibold text-sm">{s.name}</span>
            ) : (
              <select
                className="min-w-0"
                aria-label="School"
                value={s.id}
                disabled={saving}
                onChange={(e) => changeSchool(e.target.value)}
              >
                {account.schools.map((school) => (
                  <option key={school.id} value={school.id}>
                    {school.name}
                  </option>
                ))}
              </select>
            ))}
          <details className="relative shrink-0">
            <summary
              aria-label="Account menu"
              className="cursor-pointer flex items-center gap-2 min-h-11"
            >
              <span className="badge">
                {account.name.slice(0, 2).toUpperCase()}
              </span>
              <ChevronDown size={16} />
            </summary>
            <div className="panel absolute w-64 right-0 shadow-lg z-10">
              <p className="mb-4">{account.email}</p>
              <ThemeSwitcher authenticated />
              <button
                className="action flex gap-2 mt-4"
                onClick={() =>
                  api("/auth/logout", {})
                    .then(() => location.replace("/login"))
                    .catch((e) => fail(e.message))
                }
              >
                <LogOut size={18} />
                Sign out
              </button>
            </div>
          </details>
        </header>
        <main className="max-w-6xl p-5 md:p-10 mx-auto">
          {error && <p role="alert">{error}</p>}
          {!s ? (
            "No active memberships. Contact your school."
          ) : users && admin ? (
            <Directory key={s.id} school={s} />
          ) : (
            <>
              <p className="text-sm text-muted mb-2">{s.name} / Overview</p>
              <h2>Hello, {account.name}</h2>
              <section className="panel mt-8">
                <h3>School access</h3>
                <div className="flex flex-wrap gap-2 my-4">
                  {s.roles.map((r) => (
                    <span className="badge" key={r}>
                      {r}
                    </span>
                  ))}
                </div>
                <p>{s.timezone}</p>
                {admin && (
                  <button className="btn mt-6" onClick={() => manage(true)}>
                    Manage users
                  </button>
                )}
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
