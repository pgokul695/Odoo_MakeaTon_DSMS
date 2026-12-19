"use client";

import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { PhoneInput } from "../../../../components/ui/PhoneInput";

type PublicField = {
  key: string;
  label: string;
  required: boolean;
  hint: string;
};

type PublicFormPayload = {
  school: { name: string; slug: string; timezone: string };
  form: {
    slug: string;
    title: string;
    introduction: string | null;
    require_consent: boolean;
    consent_text: string;
    fields: PublicField[];
  };
  courses: Array<{
    id: string;
    name: string;
    vehicle_category: string;
    pricing_model: string;
    base_price_paise: number;
  }>;
  referral_code: string | null;
};

export default function PublicInterestFormPage() {
  const { schoolSlug, formSlug } = useParams<{ schoolSlug: string; formSlug: string }>();
  const searchParams = useSearchParams();
  const refParam = searchParams.get("ref") || "";

  const [payload, setPayload] = useState<PublicFormPayload | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [consent, setConsent] = useState(false);
  const [honeypot, setHoneypot] = useState("");
  const [idempotencyKey] = useState(() =>
    typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random()}`,
  );
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState<{
    reference_code: string;
    message: string;
  } | null>(null);

  const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

  useEffect(() => {
    if (!schoolSlug || !formSlug) return;
    let alive = true;
    const qs = refParam ? `?ref=${encodeURIComponent(refParam)}` : "";
    fetch(`${apiBase}/public/interest/${schoolSlug}/${formSlug}${qs}`)
      .then(async (res) => {
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || "This form is currently unavailable.");
        }
        return res.json() as Promise<PublicFormPayload>;
      })
      .then((data) => alive && setPayload(data))
      .catch((e) => alive && setError((e as Error).message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [apiBase, schoolSlug, formSlug, refParam]);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!payload || submitting) return;
    setError("");
    setSubmitting(true);
    try {
      const res = await fetch(`${apiBase}/public/interest/${schoolSlug}/${formSlug}/submit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          answers,
          consent_accepted: consent,
          referral_code: payload.referral_code || refParam || null,
          idempotency_key: idempotencyKey,
          website: honeypot || null,
        }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(body.detail || "Unable to submit your enquiry.");
      }
      setSubmitted({
        reference_code: body.reference_code,
        message: body.message,
      });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen py-10 px-4 bg-[var(--bg)] text-[var(--fg)]">
      <div className="max-w-xl mx-auto grid gap-5">
        {loading ? (
          <div className="panel py-10 text-center text-sm text-muted">Loading form…</div>
        ) : !payload ? (
          <div className="panel border-danger/40 text-danger text-sm" role="alert">
            {error || "This interest form is not available."}
          </div>
        ) : submitted ? (
          <div className="panel grid gap-3 text-center py-8">
            <CheckCircle2 size={36} className="mx-auto text-[var(--primary)]" />
            <h1 className="text-xl font-bold">{payload.school.name}</h1>
            <p className="text-sm">{submitted.message}</p>
            <p className="text-xs text-muted">
              Reference number: <strong className="font-mono">{submitted.reference_code}</strong>
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="panel grid gap-5">
            <div className="grid gap-1 border-b border-[var(--border)] pb-4">
              <span className="text-xs uppercase tracking-wider text-muted font-medium">
                {payload.school.name}
              </span>
              <h1 className="text-2xl font-bold tracking-tight">{payload.form.title}</h1>
              {payload.form.introduction && (
                <p className="text-sm text-muted mt-1">{payload.form.introduction}</p>
              )}
            </div>

            {error && (
              <div className="panel border-danger/40 text-danger text-sm" role="alert">
                {error}
              </div>
            )}

            {/* Honeypot */}
            <div className="hidden" aria-hidden="true">
              <label>
                Website
                <input
                  tabIndex={-1}
                  autoComplete="off"
                  value={honeypot}
                  onChange={(e) => setHoneypot(e.target.value)}
                />
              </label>
            </div>

            <div className="grid gap-4">
              {payload.form.fields.map((fld) => {
                if (fld.key === "instructor_preference" && answers["gender"] !== "woman") {
                  return null;
                }
                const val = answers[fld.key] || "";
                const setVal = (v: string) =>
                  setAnswers((prev) => ({
                    ...prev,
                    [fld.key]: v,
                    ...(fld.key === "gender" && v !== "woman"
                      ? { instructor_preference: "no_preference" }
                      : {}),
                  }));

                return (
                  <label key={fld.key} className="grid gap-1.5 text-sm">
                    <span className="font-medium">
                      {fld.label}
                      {fld.required && <span className="text-danger ml-0.5">*</span>}
                    </span>

                    {fld.key === "interested_course" ? (
                      <select
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      >
                        <option value="">Select a course…</option>
                        {payload.courses.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name} (₹{(c.base_price_paise / 100).toLocaleString("en-IN")})
                          </option>
                        ))}
                      </select>
                    ) : fld.key === "preferred_vehicle_category" ? (
                      <select
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      >
                        <option value="">Any category</option>
                        <option value="car">Car</option>
                        <option value="two_wheeler">Two-wheeler</option>
                      </select>
                    ) : fld.key === "preferred_contact_method" ? (
                      <select
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      >
                        <option value="phone">Phone</option>
                        <option value="whatsapp">WhatsApp</option>
                        <option value="email">Email</option>
                      </select>
                    ) : fld.key === "gender" ? (
                      <select
                        required={fld.required}
                        value={val || "not_specified"}
                        onChange={(e) => setVal(e.target.value)}
                      >
                        <option value="not_specified">Not specified</option>
                        <option value="woman">Woman</option>
                        <option value="man">Man</option>
                        <option value="non_binary">Non-binary</option>
                        <option value="another_identity">Another identity</option>
                        <option value="prefer_not_to_disclose">Prefer not to disclose</option>
                      </select>
                    ) : fld.key === "instructor_preference" ? (
                      <select
                        required={fld.required}
                        value={val || "no_preference"}
                        onChange={(e) => setVal(e.target.value)}
                      >
                        <option value="no_preference">No preference</option>
                        <option value="prefer_woman">Prefer a woman instructor</option>
                        <option value="woman_only">Woman instructor only</option>
                      </select>
                    ) : fld.key === "preferred_start_date" ? (
                      <input
                        type="date"
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      />
                    ) : fld.key === "phone" ? (
                      <PhoneInput
                        required={fld.required}
                        value={val}
                        onChange={(nextVal) => setVal(nextVal)}
                      />
                    ) : fld.key === "additional_notes" ? (
                      <textarea
                        rows={3}
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      />
                    ) : (
                      <input
                        type={fld.key === "email" ? "email" : fld.key === "phone" ? "tel" : "text"}
                        required={fld.required}
                        value={val}
                        onChange={(e) => setVal(e.target.value)}
                      />
                    )}
                    {fld.hint && <span className="text-xs text-muted">{fld.hint}</span>}
                  </label>
                );
              })}
            </div>

            {payload.form.require_consent && (
              <label className="flex items-start gap-2.5 text-xs text-muted">
                <input
                  type="checkbox"
                  required
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  className="mt-0.5"
                />
                <span>{payload.form.consent_text}</span>
              </label>
            )}

            <button type="submit" className="btn-primary text-sm" disabled={submitting}>
              {submitting ? "Submitting…" : "Submit expression of interest"}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
