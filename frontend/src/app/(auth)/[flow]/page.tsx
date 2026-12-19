"use client";
import { useParams } from "next/navigation";
import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { api, ApiError, sanitizeReturnPath, session } from "../../../lib/api";
import { PasswordInput, Submit } from "../controls";

const pages: Record<string, [string, string, string]> = {
  login: ["Sign in", "Enter your details to access your school.", "Sign in"],
  register: [
    "Create account",
    "Students and parents can register with a code from an enabled school. Staff should use their invitation.",
    "Create account",
  ],
  pending: [
    "Check your inbox",
    "Open the verification link and confirm your email to finish setting up your account.",
    "Resend verification",
  ],
  "verify-email": [
    "Verify your email",
    "Confirm your email address to activate your account.",
    "Verify email",
  ],
  "forgot-password": [
    "Forgot password?",
    "Enter your account email to request a private reset link.",
    "Request reset link",
  ],
  "reset-password": [
    "Reset password",
    "Choose a new password for your account.",
    "Save password",
  ],
  invite: [
    "School invitation",
    "Review the details below before joining.",
    "Accept invitation",
  ],
};
type Preview = {
  school: string;
  role: string;
  email: string;
  existing: boolean;
  signed_in: boolean;
  needs_verification: boolean;
};
type Reply = { message?: string; retry_after: number };
type Pending = { email: string; until: number };
function remember(email: string, seconds: number) {
  try {
    sessionStorage.setItem(
      "verification",
      JSON.stringify({ email, until: Date.now() + seconds * 1000 }),
    );
  } catch {}
}
function masked(email: string) {
  const [local, domain] = email.split("@");
  return local.slice(0, 1) + "•••@" + domain;
}
const kind: Record<string, string> = {
  invite: "invite",
  "verify-email": "verify",
  "reset-password": "reset",
};
export default function Auth() {
  const { flow } = useParams<{ flow: string }>();
  if (!Object.hasOwn(pages, flow))
    return <Link href="/login">Return to sign in</Link>;
  return <Form key={flow} flow={flow} />;
}
function Form({ flow }: { flow: string }) {
  const [title, info, button] = pages[flow],
    login = flow === "login",
    register = flow === "register",
    pending = flow === "pending",
    invite = flow === "invite",
    reset = flow === "reset-password";
  const [error, fail] = useState(""),
    [done, finish] = useState(""),
    [busy, wait] = useState(false),
    [preview, inspect] = useState<Preview>(),
    [retryable, retry] = useState(false),
    [blocked, block] = useState(false),
    [notice, tell] = useState(""),
    [address, addressed] = useState(""),
    [seconds, count] = useState(0),
    [attempt, remount] = useState(0);
  const token = useRef(""),
    guard = useRef(false);
  const signup = register || (invite && !preview?.existing),
    existing = invite && preview?.existing && !preview.signed_in;
  useEffect(() => {
    let live = true;
    const query = new URLSearchParams(location.search);
    if (login) {
      let message = query.has("expired")
        ? "Your session ended. Sign in again."
        : "";
      try {
        message = sessionStorage.getItem("confirmation") || message;
        sessionStorage.removeItem("confirmation");
      } catch {}
      if (message) {
        queueMicrotask(() => tell(message));
      }
      session()
        .then(() => {
          if (live) {
            const next = sanitizeReturnPath(
              new URLSearchParams(location.search).get("next"),
            );
            location.replace(next);
          }
        })
        .catch(() => {});
    }
    if (pending) {
      try {
        const saved: Pending = JSON.parse(
          sessionStorage.getItem("verification") || "null",
        );
        if (saved)
          queueMicrotask(() => {
            addressed(saved.email);
            count(Math.max(0, Math.ceil((saved.until - Date.now()) / 1000)));
          });
      } catch {}
    }
    if (kind[flow]) {
      token.current = location.hash.slice(1);
      const raw = token.current;
      queueMicrotask(async () => {
        if (!live) return;
        try {
          if (!raw)
            throw new ApiError(
              "This link is incomplete. Reopen the original email.",
              400,
            );
          const data = await api<Preview>("/auth/links/preview", {
            kind: kind[flow],
            token: raw,
          });
          if (live) inspect(data);
        } catch (e) {
          if (live) {
            fail((e as Error).message);
            block(true);
            if (e instanceof ApiError && [400, 403, 422].includes(e.status)) {
              history.replaceState(null, "", location.pathname);
              token.current = "";
            } else retry(true);
          }
        }
      });
    }
    return () => {
      live = false;
    };
  }, [flow, login, pending]);
  useEffect(() => {
    if (seconds <= 0) return;
    const timer = setTimeout(() => count(seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);
  function goPending(email: string, cooldown = 0) {
    remember(email, cooldown);
    location.replace("/pending");
  }
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (guard.current || seconds > 0) return;
    const form = e.currentTarget;
    const values = Object.fromEntries(new FormData(form)) as Record<
      string,
      string
    >;
    const email = address || values.email || preview?.email || "";
    if ((reset || signup) && values.password !== values.confirm) {
      fail("Passwords do not match. Re-enter the confirmation.");
      form.querySelector<HTMLInputElement>("[name=confirm]")?.focus();
      return;
    }
    delete values.confirm;
    guard.current = true;
    wait(true);
    fail("");
    tell("");
    form
      .querySelectorAll<HTMLInputElement>(
        "input[name=password],input[name=confirm]",
      )
      .forEach((i) => {
        i.value = "";
      });
    remount((n) => n + 1);
    try {
      if (existing)
        await api("/auth/login", { email, password: values.password });
      const path = invite
        ? "invitations/accept"
        : pending
          ? "resend-verification"
          : flow;
      const payload =
        invite && preview?.existing
          ? { token: token.current }
          : kind[flow]
            ? { ...values, token: token.current }
            : pending
              ? { email }
              : values;
      const reply = await api<Reply>("/auth/" + path, payload);
      if (kind[flow]) {
        token.current = "";
        history.replaceState(null, "", location.pathname);
      }
      if (login || (invite && preview?.existing)) {
        const next = sanitizeReturnPath(
          new URLSearchParams(location.search).get("next"),
        );
        location.replace(next);
      }
      else if (register) goPending(email, reply.retry_after);
      else if (pending) {
        remember(email, reply.retry_after);
        addressed(email);
        count(reply.retry_after);
        tell(reply.message || "");
        wait(false);
        guard.current = false;
      } else if (flow === "forgot-password") finish(reply.message || "");
      else {
        if (flow === "verify-email")
          try {
            sessionStorage.removeItem("verification");
          } catch {}
        try {
          sessionStorage.setItem(
            "confirmation",
            reset
              ? "Password changed. Sign in with your new password."
              : invite
                ? "Invitation accepted. Sign in to continue."
                : "Email verified. You can now sign in.",
          );
        } catch {}
        location.replace("/login");
      }
    } catch (e) {
      if (e instanceof ApiError && e.code === "verification_required") {
        goPending(email);
        return;
      }
      if (e instanceof ApiError && kind[flow] && e.status === 400) {
        block(true);
        token.current = "";
        history.replaceState(null, "", location.pathname);
      }
      fail((e as Error).message);
      guard.current = false;
      wait(false);
    }
  }
  const checking = kind[flow] && !preview && !blocked;
  return (
    <>
      <h1>
        {done ? "Check your inbox" : blocked ? "Link unavailable" : title}
      </h1>
      {!blocked && (
        <p className="mt-2 text-muted text-[.95rem]">
          {checking ? "Checking your link…" : done || info}
        </p>
      )}
      {pending && address && (
        <p className="mt-2 font-semibold">{masked(address)}</p>
      )}
      {notice && (
        <p className="notice mt-5" role="status">
          {notice}
        </p>
      )}
      {error && (
        <p className="mt-5" role="alert">
          {error}
        </p>
      )}
      {blocked && (
        <div className="mt-5 text-sm">
          {retryable ? (
            <button className="action" onClick={() => location.reload()}>
              Try again
            </button>
          ) : invite ? (
            "Ask your school to send a new invitation, or sign in if you already accepted."
          ) : (
            <Link href={reset ? "/forgot-password" : "/pending"}>
              Request a replacement link
            </Link>
          )}
        </div>
      )}
      {!blocked && !checking && !done && (
        <form className="grid gap-5 mt-6" onSubmit={submit}>
          {invite && preview && (
            <>
              <dl className="rounded-xl bg-secondary p-4 grid grid-cols-[auto_1fr] text-sm gap-x-4 gap-y-2">
                <dt className="text-muted">School</dt>
                <dd>{preview.school}</dd>
                <dt className="text-muted">Role</dt>
                <dd className="capitalize">{preview.role}</dd>
                <dt className="text-muted">Email</dt>
                <dd>{preview.email}</dd>
              </dl>
              {existing && (
                <>
                  <input
                    hidden
                    readOnly
                    name="username"
                    autoComplete="username"
                    value={preview.email}
                  />
                  <p className="text-sm">
                    {preview.needs_verification ? (
                      <>
                        <Link href="/pending" target="_blank">
                          Verify your account
                        </Link>
                        , then return and refresh this page.
                      </>
                    ) : (
                      "Enter your existing password to sign in and accept."
                    )}
                  </p>
                </>
              )}
            </>
          )}
          {register && (
            <>
              <label>
                School code
                <input
                  name="school"
                  required
                  autoCapitalize="none"
                  maxLength={100}
                />
              </label>
              <label>
                Account type
                <select name="role">
                  <option value="student">Student</option>
                  <option value="parent">Parent or sponsor</option>
                </select>
              </label>
            </>
          )}
          {signup && (
            <label>
              Full name
              <input
                name="name"
                autoComplete="name"
                maxLength={100}
                required
                pattern=".*\S.*"
              />
            </label>
          )}
          {(login ||
            register ||
            flow === "forgot-password" ||
            (pending && !address)) && (
            <label>
              Email address
              <input
                name="email"
                type="email"
                autoComplete={login ? "username" : "email"}
                placeholder="you@example.com"
                required
                maxLength={254}
              />
            </label>
          )}
          {(login || signup || reset || existing) &&
            !preview?.needs_verification && (
              <div key={attempt} className="grid gap-5">
                <PasswordInput fresh={signup || reset} />
                {(signup || reset) && <PasswordInput fresh confirm />}
              </div>
            )}
          {(login || existing) && (
            <Link
              className="text-sm justify-self-end -mt-2"
              href="/forgot-password"
              target={existing ? "_blank" : undefined}
            >
              Forgot password?
            </Link>
          )}
          {seconds > 0 ? (
            <button className="btn" type="button" disabled>
              Resend in {seconds}s
            </button>
          ) : (
            !preview?.needs_verification && (
              <Submit busy={busy}>{button}</Submit>
            )
          )}
        </form>
      )}
      <footer className="mt-6 border-t border-border pt-5 text-center text-sm text-muted grid gap-3">
        {login ? (
          <>
            <div className="rounded-xl border border-border bg-secondary/50 p-3 text-left grid gap-1.5">
              <p className="font-medium text-foreground">
                Running a driving school?
              </p>
              <p className="text-xs text-muted">
                Create a dedicated workspace for your school and branches.
              </p>
              <Link
                href="/register-school"
                className="btn-secondary mt-1 inline-flex justify-center"
              >
                Register your driving school
              </Link>
            </div>
            <p>
              Learner or parent? <Link href="/register">Create account with school code</Link>
            </p>
            <Link href="/pending">Resend verification</Link>
          </>
        ) : (
          <Link href="/login">Back to sign in</Link>
        )}
        {register && (
          <p>
            Opening a new driving school?{" "}
            <Link href="/register-school">Register your driving school</Link>
          </p>
        )}
        {pending && (
          <Link href="/register">
            Wrong address? Register with the correct email
          </Link>
        )}
      </footer>
    </>
  );
}
