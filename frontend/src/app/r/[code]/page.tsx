"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export default function PublicReferralRedirectPage() {
  const { code } = useParams<{ code: string }>();
  const router = useRouter();
  const [error, setError] = useState("");

  useEffect(() => {
    if (!code) return;
    let alive = true;
    fetch(`${API_BASE}/public/referrals/${encodeURIComponent(code)}`)
      .then(async (res) => {
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(body.detail || "This referral link is invalid or inactive.");
        }
        return body as { school_slug: string; form_slug: string; referral_code: string };
      })
      .then((data) => {
        if (!alive) return;
        router.replace(
          `/interest/${data.school_slug}/${data.form_slug}?ref=${encodeURIComponent(data.referral_code)}`,
        );
      })
      .catch((e) => alive && setError((e as Error).message));
    return () => {
      alive = false;
    };
  }, [code, router]);

  return (
    <main className="min-h-screen grid place-items-center p-4 bg-[var(--bg)] text-[var(--fg)]">
      <div className="panel max-w-md w-full text-center grid gap-3 py-8">
        {error ? (
          <>
            <h1 className="text-lg font-bold">Referral link unavailable</h1>
            <p className="text-sm text-danger" role="alert">
              {error}
            </p>
            <Link href="/login" className="btn-secondary text-xs mx-auto">
              Go to FirstGear
            </Link>
          </>
        ) : (
          <p className="text-sm text-muted">Opening school interest form…</p>
        )}
      </div>
    </main>
  );
}
