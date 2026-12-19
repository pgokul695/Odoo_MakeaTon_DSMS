"use client";
import { useEffect, useState } from "react";
import { MailPlus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Dialog } from "../../../components/ui/Dialog";
import { Invite, Member, api, session } from "../../../lib/api";

export default function UsersPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [grants, setGrants] = useState<string[]>([]);
  const [members, setMembers] = useState<Member[]>();
  const [invites, setInvites] = useState<Invite[]>([]);
  const [error, setError] = useState("");
  const [version, reload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [confirmDeactivate, setConfirmDeactivate] = useState<Member | null>(
    null,
  );

  const allowed = school?.permissions.includes("members.manage");

  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    const path = "/schools/" + school.id;
    Promise.all([
      api<Member[]>(path + "/members"),
      api<Invite[]>(path + "/invitations"),
      session(),
    ])
      .then(([rows, inv, acct]) => {
        if (!alive) return;
        setMembers(rows);
        setInvites(inv);
        const matched = acct.schools.find((s) => s.id === school.id);
        setGrants(matched?.grants || []);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, allowed, version]);

  if (!school) return null;
  if (!allowed) {
    return (
      <div className="panel">
        <h1>School users</h1>
        <p role="alert" className="mt-4">
          You do not have permission to manage school users.
        </p>
      </div>
    );
  }

  const path = "/schools/" + school.id;

  async function change(url: string, data: object = {}, method = "POST") {
    setBusy(true);
    setError("");
    try {
      await api(url, data, method);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      reload((v) => v + 1);
    }
  }

  return (
    <fieldset disabled={busy} className="min-w-0 grid gap-5">
      <h1>School users</h1>
      <form
        className="panel flex flex-wrap gap-4 items-end"
        onSubmit={(e) => {
          e.preventDefault();
          change("/auth/invitations", {
            school_id: school.id,
            ...Object.fromEntries(new FormData(e.currentTarget)),
          });
        }}
      >
        <label className="flex-1 min-w-44">
          Email address
          <input required type="email" name="email" />
        </label>
        <label>
          Role
          <select name="role" defaultValue={grants[0] || "student"}>
            {grants.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <button className="btn" type="submit">
          <MailPlus size={18} aria-hidden />
          Invite user
        </button>
      </form>

      {error && <p role="alert">{error}</p>}

      {invites.length > 0 && (
        <section className="panel">
          <h3>Open invitations</h3>
          {invites.map((i) => (
            <div key={i.id} className="row">
              <div className="flex-1 min-w-40">
                {i.email} · {i.role}
                <small className="block text-muted">
                  Expires{" "}
                  {new Date(i.expires).toLocaleString("en-IN", {
                    timeZone: school.timezone,
                  })}{" "}
                  ({school.timezone})
                </small>
              </div>
              {grants.includes(i.role) &&
                (["resend", "revoke"] as const).map((a) => (
                  <button
                    key={a}
                    type="button"
                    className="action capitalize min-h-11 px-2"
                    onClick={() =>
                      change(
                        `/auth/invitations/${i.id}/${a}?school_id=${school.id}`,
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
        {!members && !error && <p className="mt-3 text-muted">Loading…</p>}
        {members?.map((t) => {
          const patch = (data: object) =>
            change(`${path}/members/${t.id}`, data, "PATCH");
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
              {t.id !== school.member &&
                t.roles.every((r) => grants.includes(r)) && (
                  <>
                    <select
                      aria-label={"Manage roles for " + t.name}
                      value=""
                      onChange={(e) => {
                        const [a, r] = e.target.value.split(" ");
                        if (a && r) patch({ [a]: r });
                      }}
                    >
                      <option value="">Roles</option>
                      {grants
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
                      type="button"
                      className="action min-h-11 px-2"
                      onClick={() => {
                        if (t.active) setConfirmDeactivate(t);
                        else patch({ active: true });
                      }}
                    >
                      {t.active ? "Deactivate" : "Activate"}
                    </button>
                  </>
                )}
            </div>
          );
        })}
      </section>

      <Dialog
        open={Boolean(confirmDeactivate)}
        title="Deactivate membership?"
        description={
          confirmDeactivate
            ? `${confirmDeactivate.name} will lose access to ${school.name} until reactivated.`
            : ""
        }
        onClose={() => setConfirmDeactivate(null)}
      >
        <div className="flex justify-end gap-3 pt-2">
          <button
            type="button"
            className="action px-4 min-h-11"
            onClick={() => setConfirmDeactivate(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              const target = confirmDeactivate;
              setConfirmDeactivate(null);
              if (target) patchMember(target.id, { active: false });
            }}
          >
            Deactivate
          </button>
        </div>
      </Dialog>
    </fieldset>
  );

  function patchMember(id: string, data: object) {
    change(`${path}/members/${id}`, data, "PATCH");
  }
}
