"use client";
import { useCallback, useEffect, useState } from "react";
import { MailPlus } from "lucide-react";
import { useWorkspace } from "../../../components/WorkspaceContext";
import { Dialog } from "../../../components/ui/Dialog";
import { Drawer } from "../../../components/ui/Drawer";
import { Invite, Member, api, session } from "../../../lib/api";

type MemberDetail = Member & {
  phone: string | null;
  recent_activity: Array<{
    id: string;
    event: string;
    created: string;
  }>;
};

export default function UsersPage() {
  const { workspace } = useWorkspace();
  const school = workspace?.active_school;
  const [grants, setGrants] = useState<string[]>([]);
  const [members, setMembers] = useState<Member[]>();
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [invites, setInvites] = useState<Invite[]>([]);
  const [detail, setDetail] = useState<MemberDetail | null>(null);
  const [error, setError] = useState("");
  const [version, reload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [confirmDeactivate, setConfirmDeactivate] = useState<Member | null>(
    null,
  );

  const allowed = school?.permissions.includes("members.manage");

  const openDetail = useCallback(
    async (mid: string) => {
      if (!school) return;
      try {
        const res = await api<MemberDetail>(
          `/schools/${school.id}/members/${mid}`,
        );
        setDetail(res);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [school],
  );

  useEffect(() => {
    if (!school || !allowed) return;
    let alive = true;
    const path = "/schools/" + school.id;
    const params = new URLSearchParams({
      page: String(page),
      page_size: "15",
      status: statusFilter,
    });
    if (q.trim()) params.set("q", q.trim());
    if (roleFilter) params.set("role", roleFilter);

    Promise.all([
      api<{ items: Member[]; total: number }>(
        `${path}/members/paged?${params.toString()}`,
      ),
      api<Invite[]>(path + "/invitations"),
      session(),
    ])
      .then(([paged, inv, acct]) => {
        if (!alive) return;
        setMembers(paged.items);
        setTotal(paged.total);
        setInvites(inv);
        const matched = acct.schools.find((s) => s.id === school.id);
        setGrants(matched?.grants || []);
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [school, allowed, version, page, q, roleFilter, statusFilter]);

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
      <h1>School users ({total})</h1>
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

      <div className="flex flex-wrap items-center gap-3">
        <input
          type="search"
          placeholder="Search name or email…"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          className="flex-1 min-w-48"
        />
        <select
          aria-label="Filter by role"
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All roles</option>
          {["owner", "admin", "office", "instructor", "student", "parent"].map(
            (r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ),
          )}
        </select>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="all">All statuses</option>
          <option value="active">Active</option>
          <option value="pending">Pending verification</option>
          <option value="inactive">Inactive</option>
        </select>
      </div>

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
                <button
                  type="button"
                  className="text-left font-semibold hover:text-primary"
                  onClick={() => openDetail(t.id)}
                >
                  {t.name}
                </button>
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

        {total > 15 && (
          <div className="flex items-center justify-between pt-4 border-t border-border mt-3 text-sm">
            <button
              type="button"
              disabled={page <= 1}
              className="action"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </button>
            <span className="text-muted">
              Page {page} of {Math.ceil(total / 15)}
            </span>
            <button
              type="button"
              disabled={page * 15 >= total}
              className="action"
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        )}
      </section>

      <Drawer
        open={Boolean(detail)}
        title={detail?.name || "Member details"}
        description={detail?.email}
        onClose={() => setDetail(null)}
      >
        {detail && (
          <div className="grid gap-4 text-sm">
            <div>
              <strong>Roles:</strong> {detail.roles.join(", ")}
            </div>
            <div>
              <strong>Status:</strong>{" "}
              {!detail.active
                ? "Inactive"
                : detail.verified
                  ? "Active"
                  : "Pending verification"}
            </div>
            <div className="border-t border-border pt-3 grid gap-2">
              <h3 className="text-sm font-semibold">Recent account activity</h3>
              {detail.recent_activity.length === 0 ? (
                <p className="text-xs text-muted">No recorded events.</p>
              ) : (
                detail.recent_activity.map((ev) => (
                  <div
                    key={ev.id}
                    className="text-xs border-b border-border pb-2"
                  >
                    <span className="font-semibold">{ev.event}</span>
                    <span className="block text-muted">
                      {new Date(ev.created).toLocaleString("en-IN", {
                        timeZone: school.timezone,
                      })}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </Drawer>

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
