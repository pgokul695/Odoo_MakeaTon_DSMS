"use client";
import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, session } from "../../../lib/api";

type MeInfo = { name: string; email: string };
import { PasswordInput, Submit } from "../controls";

const TIMEZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Europe/London",
  "America/New_York",
  "UTC",
];

type SlugCheck = {
  slug: string;
  available: boolean;
  suggested_slug: string;
};

export default function RegisterSchoolPage() {
  const [me, setMe] = useState<MeInfo | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [registrationOpen, setRegistrationOpen] = useState(true);

  const [schoolName, setSchoolName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [slugStatus, setSlugStatus] = useState<SlugCheck | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    Promise.all([
      api<{ allow_public_school_registration: boolean }>(
        "/auth/school-registration/config",
      ).catch(() => ({ allow_public_school_registration: true })),
      session().catch(() => null),
    ]).then(([cfg, user]) => {
      if (!live) return;
      setRegistrationOpen(cfg.allow_public_school_registration);
      setMe(user);
      setCheckingAuth(false);
    });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    const query = slugTouched ? slug.trim() : schoolName.trim();
    const timer = setTimeout(() => {
      if (!query || query.length < 2) {
        setSlugStatus(null);
        return;
      }
      const params = new URLSearchParams();
      if (slugTouched) {
        params.set("slug", slug.trim());
        params.set("name", schoolName.trim());
      } else {
        params.set("name", schoolName.trim());
      }
      api<SlugCheck>(`/auth/school-registration/slug-check?${params.toString()}`)
        .then((res) => {
          setSlugStatus(res);
          if (!slugTouched && res.suggested_slug) {
            setSlug(res.suggested_slug);
          }
        })
        .catch(() => {});
    }, 300);
    return () => clearTimeout(timer);
  }, [schoolName, slug, slugTouched]);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    const form = new FormData(e.currentTarget);

    const schoolPayload = {
      school_name: String(form.get("school_name") || "").trim(),
      slug: String(form.get("slug") || "").trim().toLowerCase(),
      contact_email: String(form.get("contact_email") || "").trim(),
      contact_country_code: String(form.get("contact_country_code") || "+91").trim(),
      contact_phone: String(form.get("contact_phone") || "").trim(),
      address: String(form.get("address") || "").trim(),
      city: String(form.get("city") || "").trim(),
      state: String(form.get("state") || "").trim(),
      country: String(form.get("country") || "India").trim(),
      timezone: String(form.get("timezone") || "Asia/Kolkata").trim(),
      registration_reference:
        String(form.get("registration_reference") || "").trim() || null,
    };

    if (!schoolPayload.slug || schoolPayload.slug.length < 3) {
      setError("School URL slug must be at least 3 characters.");
      return;
    }

    setBusy(true);
    try {
      if (me) {
        await api("/schools", schoolPayload, "POST");
        location.replace("/onboarding");
        return;
      }

      const password = String(form.get("password") || "");
      const passwordConfirm = String(form.get("confirm") || "");
      if (password !== passwordConfirm) {
        setError("Password and confirmation password must match.");
        setBusy(false);
        return;
      }
      if (!form.get("accept_terms")) {
        setError("You must accept the platform terms to register your school.");
        setBusy(false);
        return;
      }

      const ownerEmail = String(form.get("email") || "").trim();
      const res = await api<{
        ok: boolean;
        requires_verification?: boolean;
        message?: string;
      }>("/auth/register-school", {
        ...schoolPayload,
        full_name: String(form.get("full_name") || "").trim(),
        email: ownerEmail,
        country_code: String(form.get("country_code") || "+91").trim(),
        phone: String(form.get("phone") || "").trim(),
        password,
        password_confirm: passwordConfirm,
        accept_terms: true,
      });

      try {
        sessionStorage.setItem(
          "verification",
          JSON.stringify({ email: ownerEmail, until: Date.now() + 60_000 }),
        );
        if (res.message) {
          sessionStorage.setItem("confirmation", res.message);
        }
      } catch {}
      location.replace("/pending");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to register driving school. Please review your details.";
      setError(msg);
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Register your driving school</h1>
      <p className="mt-2 text-sm text-muted">
        Set up a clean workspace for your school with a primary branch and owner account.
      </p>

      {!checkingAuth && !registrationOpen && (
        <div className="mt-5 rounded-xl border border-danger/30 bg-danger/10 p-4 text-sm text-danger">
          New public driving school registrations are currently disabled. Existing schools can continue signing in.
        </div>
      )}

      {!checkingAuth && me && (
        <div className="mt-5 rounded-xl border border-border bg-secondary p-3.5 text-sm">
          Signed in as <strong>{me.name}</strong> ({me.email}). Your new school will be linked to your existing FirstGear account.
        </div>
      )}

      {error && (
        <p className="mt-5 rounded-xl bg-danger/10 border border-danger/30 p-3 text-sm text-danger" role="alert">
          {error}
        </p>
      )}

      {!checkingAuth && registrationOpen && (
        <form className="grid gap-5 mt-6" onSubmit={onSubmit}>
          {!me && (
            <fieldset className="grid gap-4 border-b border-border pb-5">
              <legend className="text-xs font-semibold uppercase tracking-wide text-muted mb-1">
                Owner account
              </legend>
              <label>
                Full name
                <input
                  name="full_name"
                  required
                  minLength={2}
                  maxLength={100}
                  autoComplete="name"
                  placeholder="Asha Menon"
                />
              </label>
              <label>
                Work email address
                <input
                  name="email"
                  type="email"
                  required
                  maxLength={254}
                  autoComplete="email"
                  placeholder="owner@yourdrivingschool.com"
                />
              </label>
              <div className="grid grid-cols-[110px_1fr] gap-3">
                <label>
                  Code
                  <input
                    name="country_code"
                    defaultValue="+91"
                    required
                    maxLength={8}
                  />
                </label>
                <label>
                  Phone number
                  <input
                    name="phone"
                    type="tel"
                    required
                    minLength={6}
                    maxLength={20}
                    placeholder="9847012345"
                  />
                </label>
              </div>
              <PasswordInput fresh />
              <PasswordInput fresh confirm />
            </fieldset>
          )}

          <fieldset className="grid gap-4">
            <legend className="text-xs font-semibold uppercase tracking-wide text-muted mb-1">
              Driving school details
            </legend>
            <label>
              Driving school name
              <input
                name="school_name"
                required
                minLength={2}
                maxLength={120}
                value={schoolName}
                onChange={(e) => setSchoolName(e.target.value)}
                placeholder="Apex Driving School"
              />
            </label>
            <label>
              School URL slug
              <input
                name="slug"
                required
                minLength={3}
                maxLength={48}
                pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                value={slug}
                onChange={(e) => {
                  setSlugTouched(true);
                  setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""));
                }}
                placeholder="apex-driving-school"
              />
              {slugStatus && (
                <span
                  className={`mt-1 block text-xs ${
                    slugStatus.available ? "text-success" : "text-danger"
                  }`}
                >
                  {slugStatus.available
                    ? `Available: /interest/${slugStatus.slug}/...`
                    : `Slug unavailable. Suggested: ${slugStatus.suggested_slug}`}
                </span>
              )}
            </label>
            <label>
              School contact email
              <input
                name="contact_email"
                type="email"
                required
                maxLength={254}
                placeholder="hello@yourdrivingschool.com"
              />
            </label>
            <div className="grid grid-cols-[110px_1fr] gap-3">
              <label>
                Code
                <input
                  name="contact_country_code"
                  defaultValue="+91"
                  required
                  maxLength={8}
                />
              </label>
              <label>
                School contact phone
                <input
                  name="contact_phone"
                  type="tel"
                  required
                  minLength={6}
                  maxLength={20}
                  placeholder="9847054321"
                />
              </label>
            </div>
            <label>
              Street address
              <input
                name="address"
                required
                minLength={4}
                maxLength={300}
                placeholder="42 MG Road"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label>
                City
                <input name="city" required minLength={2} maxLength={80} placeholder="Kochi" />
              </label>
              <label>
                State
                <input name="state" required minLength={2} maxLength={80} placeholder="Kerala" />
              </label>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <label>
                Country
                <input name="country" required defaultValue="India" minLength={2} maxLength={80} />
              </label>
              <label>
                Timezone
                <select name="timezone" defaultValue="Asia/Kolkata">
                  {TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Driving school registration reference (optional)
              <input
                name="registration_reference"
                maxLength={80}
                placeholder="e.g. KL-07-DS-2026"
              />
              <span className="mt-1 block text-xs text-muted">
                Stored for your records only; FirstGear does not perform official RTO licence verification.
              </span>
            </label>
          </fieldset>

          {!me && (
            <label className="flex items-start gap-2.5 text-sm cursor-pointer">
              <input
                type="checkbox"
                name="accept_terms"
                required
                className="mt-0.5 h-4 w-4 w-auto"
              />
              <span className="text-muted">
                I accept the FirstGear platform terms and confirm I am authorized to register this driving school.
              </span>
            </label>
          )}

          <Submit busy={busy}>
            {me ? "Create driving school" : "Register driving school"}
          </Submit>
        </form>
      )}

      <footer className="mt-6 border-t border-border pt-5 text-center text-sm text-muted grid gap-2">
        {me ? (
          <Link href="/dashboard">Return to dashboard</Link>
        ) : (
          <>
            <p>
              Already have an account? <Link href="/login">Sign in</Link>
            </p>
            <p>
              Joining as a learner or parent?{" "}
              <Link href="/register">Register with a school code</Link>
            </p>
          </>
        )}
      </footer>
    </>
  );
}

