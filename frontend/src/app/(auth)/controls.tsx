"use client";
import { useState } from "react";
import { Eye, EyeOff, LoaderCircle, ArrowRight } from "lucide-react";

export function PasswordInput({
  fresh = false,
  confirm = false,
}: {
  fresh?: boolean;
  confirm?: boolean;
}) {
  const [visible, show] = useState(false),
    [length, count] = useState(0);
  const name = confirm ? "confirm" : "password";
  const title = confirm
    ? "Confirm password"
    : fresh
      ? "New password"
      : "Password";
  return (
    <div className="field">
      <label htmlFor={name}>{title}</label>
      <div className="relative">
        <input
          className="pr-12"
          id={name}
          name={name}
          type={visible ? "text" : "password"}
          autoComplete={fresh ? "new-password" : "current-password"}
          required
          minLength={fresh ? 12 : 1}
          maxLength={256}
          aria-describedby={fresh && !confirm ? "requirements" : undefined}
          onInput={(e) => count(e.currentTarget.value.length)}
        />
        <button
          type="button"
          className="absolute right-1 top-0 h-full w-11 grid place-items-center rounded-xl text-muted hover:text-primary"
          onClick={() => show(!visible)}
          aria-label={(visible ? "Hide " : "Show ") + title.toLowerCase()}
          aria-pressed={visible}
        >
          {visible ? <EyeOff size={19} /> : <Eye size={19} />}
        </button>
      </div>
      {fresh && !confirm && (
        <p
          id="requirements"
          className="mt-2 text-sm text-muted"
          aria-live="polite"
        >
          {length === 0
            ? "Use at least 12 characters. Try several unrelated words."
            : length < 12
              ? 12 - length + " more characters needed."
              : length < 16
                ? "Minimum met. A longer, unique phrase is better."
                : "Good length. Avoid common or reused passwords."}
        </p>
      )}
    </div>
  );
}
export function Submit({
  busy,
  children,
}: {
  busy: boolean;
  children: React.ReactNode;
}) {
  return (
    <button type="submit" disabled={busy} className="btn w-full">
      {busy ? (
        <>
          <LoaderCircle size={18} className="motion-safe:animate-spin" />
          Please wait…
        </>
      ) : (
        <>
          {children}
          <ArrowRight size={18} />
        </>
      )}
    </button>
  );
}
