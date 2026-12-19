"use client";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import Brand from "../../brand";
import { api } from "../../../lib/api";
const pages: Record<string, string[]> = {
  login: [
    "Welcome back",
    "Sign in to your driving school workspace.",
    "Sign in",
  ],
  register: [
    "Create account",
    "Use the school code provided by your office.",
    "Create account",
  ],
  pending: [
    "Check your inbox",
    "If eligible, you’ll receive a verification link. Check spam or request another email.",
    "Resend verification",
  ],
  "verify-email": [
    "Verify your email",
    "Confirm this address to finish registration.",
    "Verify email",
  ],
  "forgot-password": [
    "Forgot password?",
    "Enter your account email to request a reset link.",
    "Send reset link",
  ],
  "reset-password": [
    "New password",
    "Choose a unique password of at least 12 characters.",
    "Save password",
  ],
  invite: [
    "Join your school",
    "Create your account or accept with your signed-in account.",
    "Accept invitation",
  ],
};
export default function Auth() {
  const { flow } = useParams<{ flow: string }>(),
    router = useRouter();
  const [error, fail] = useState(""),
    [done, finish] = useState(""),
    [busy, wait] = useState(false),
    [existing, toggle] = useState(false),
    [visible, show] = useState(false);
  if (!pages[flow]) return <Link href="/login">Return to sign in</Link>;
  const [title, info, button] = pages[flow],
    login = flow === "login",
    register = flow === "register",
    invite = flow === "invite",
    signup = register || (invite && !existing);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    wait(true);
    fail("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (invite || ["verify-email", "reset-password"].includes(flow)) {
        if (!location.hash.slice(1))
          throw Error("Missing link. Reopen the original email.");
        data.token = location.hash.slice(1);
      }
      const path = invite
        ? "invitations/accept"
        : flow === "pending"
          ? "resend-verification"
          : flow;
      const result = await api<{ message?: string }>("/auth/" + path, data);
      if (login || register) router.replace(login ? "/dashboard" : "/pending");
      else {
        history.replaceState(null, "", location.pathname);
        finish(result.message || "All set. Sign in to continue.");
      }
    } catch (err) {
      fail((err as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <main className="min-h-dvh grid md:grid-cols-2">
      <aside className="hero flex flex-col p-7 md:p-[5vw] text-white">
        <Brand />
        <div className="hidden md:block mt-[10vh]">
          <p className="uppercase tracking-[.22em] font-bold text-xs text-[#baf568]">
            Driving school management
          </p>
          <h1 className="text-[4vw] tracking-tight font-semibold leading-[1.1] mt-5">
            Your school,
            <br />
            in one place.
          </h1>
        </div>
      </aside>
      <section className="flex items-center justify-center px-6 py-10">
        <div className="w-full max-w-sm">
          <h2>{done ? "Request complete" : title}</h2>
          <p className="mt-2 mb-7 text-slate-600">{done || info}</p>
          {!done && (
            <form onSubmit={submit} className="grid gap-5">
              {invite && (
                <>
                  <label className="flex gap-2">
                    <input
                      type="checkbox"
                      checked={existing}
                      onChange={() => toggle(!existing)}
                    />
                    I’m already signed in
                  </label>
                  <small>
                    Existing account?{" "}
                    <a href="/login" target="_blank" rel="noreferrer">
                      Sign in in another tab
                    </a>
                    , then return here.
                  </small>
                </>
              )}
              {register && (
                <>
                  <label>
                    School code
                    <input name="school" required placeholder="firstgear" />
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
                  />
                </label>
              )}
              {(login ||
                register ||
                flow === "pending" ||
                flow === "forgot-password") && (
                <label>
                  Email address
                  <input
                    type="email"
                    autoComplete="email"
                    name="email"
                    placeholder="you@example.com"
                    required
                  />
                </label>
              )}
              {(signup || login || flow === "reset-password") && (
                <div className="relative">
                  <label>
                    {login ? "Password" : "New password"}
                    <input
                      className="pr-12"
                      type={visible ? "text" : "password"}
                      name="password"
                      autoComplete={login ? "current-password" : "new-password"}
                      minLength={login ? 1 : 12}
                      maxLength={256}
                      placeholder={
                        login ? "Enter password" : "12 characters minimum"
                      }
                      required
                    />
                  </label>
                  <button
                    type="button"
                    className="absolute bottom-3 right-3"
                    aria-label="Toggle password visibility"
                    onClick={() => show(!visible)}
                  >
                    {visible ? <EyeOff size={20} /> : <Eye size={20} />}
                  </button>
                </div>
              )}
              {login && (
                <Link
                  className="justify-self-end text-sm"
                  href="/forgot-password"
                >
                  Forgot password?
                </Link>
              )}
              {error && <p role="alert">{error}</p>}
              <button disabled={busy} className="btn">
                {busy ? "Please wait…" : button}
                <ArrowRight size={18} />
              </button>
            </form>
          )}
          <div className="mt-7 text-center text-sm">
            {login ? (
              <>
                New here? <Link href="/register">Create account</Link>
                <p className="mt-3">
                  <Link href="/pending">Resend verification</Link>
                </p>
              </>
            ) : (
              <Link href="/login">Back to sign in</Link>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
