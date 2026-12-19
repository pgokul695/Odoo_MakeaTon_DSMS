"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AsYouType,
  CountryCode,
  getCountries,
  getCountryCallingCode,
  parsePhoneNumberFromString,
} from "libphonenumber-js/max";
import { ChevronDown, Search } from "lucide-react";
import { validatePhone } from "../../lib/validation";

type CountryOption = {
  code: CountryCode;
  name: string;
  dial: string;
};

const PRIORITY_COUNTRIES: CountryCode[] = ["IN", "AE", "US", "GB", "SG", "AU", "SA", "QA"];

function buildCountryOptions(): CountryOption[] {
  let display: Intl.DisplayNames | null = null;
  try {
    display = new Intl.DisplayNames(["en"], { type: "region" });
  } catch {
    display = null;
  }
  const all = getCountries().map((code) => ({
    code,
    name: display?.of(code) || code,
    dial: `+${getCountryCallingCode(code)}`,
  }));
  const prioritySet = new Set(PRIORITY_COUNTRIES);
  const top = PRIORITY_COUNTRIES.map((c) => all.find((x) => x.code === c)).filter(
    (x): x is CountryOption => Boolean(x),
  );
  const rest = all
    .filter((x) => !prioritySet.has(x.code))
    .sort((a, b) => a.name.localeCompare(b.name));
  return [...top, ...rest];
}

export function PhoneInput({
  value,
  onChange,
  defaultCountry = "IN",
  required = false,
  disabled = false,
  error: externalError,
  placeholder = "Phone number",
  id: propId,
  name,
}: {
  value: string;
  onChange: (e164OrRaw: string) => void;
  defaultCountry?: CountryCode;
  required?: boolean;
  disabled?: boolean;
  error?: string | null;
  placeholder?: string;
  id?: string;
  name?: string;
}) {
  const autoId = useId();
  const inputId = propId || autoId;
  const errId = `${inputId}-err`;

  const countries = useMemo(() => buildCountryOptions(), []);
  const [country, setCountry] = useState<CountryCode>(() => {
    const parsed = value ? parsePhoneNumberFromString(value) : null;
    return (parsed?.country as CountryCode | undefined) || defaultCountry;
  });
  const [national, setNational] = useState<string>(() => {
    if (!value) return "";
    const parsed = parsePhoneNumberFromString(value, defaultCountry);
    return parsed ? parsed.formatNational() : value;
  });
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [touched, setTouched] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const currentOpt =
    countries.find((c) => c.code === country) ||
    countries.find((c) => c.code === "IN") ||
    countries[0];

  const filteredCountries = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return countries;
    return countries.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.code.toLowerCase().includes(q) ||
        c.dial.includes(q),
    );
  }, [countries, query]);

  const inlineErr =
    externalError || (touched ? validatePhone(value, required, country) : null);

  function handleTextChange(rawInput: string) {
    const trimmed = rawInput.trim();
    if (trimmed.startsWith("+")) {
      const parsed = parsePhoneNumberFromString(trimmed);
      if (parsed?.country) {
        setCountry(parsed.country);
        setNational(parsed.formatNational());
        onChange(parsed.isValid() ? parsed.number : trimmed);
        return;
      }
      setNational(rawInput);
      onChange(trimmed);
      return;
    }

    const formatted = new AsYouType(country).input(rawInput);
    setNational(formatted);
    if (!trimmed) {
      onChange("");
      return;
    }
    const parsed = parsePhoneNumberFromString(trimmed, country);
    onChange(parsed && parsed.isValid() ? parsed.number : `${currentOpt.dial}${trimmed.replace(/\D+/g, "")}`);
  }

  function handleCountrySelect(next: CountryCode) {
    setCountry(next);
    setOpen(false);
    setQuery("");
    const digits = national.replace(/\D+/g, "");
    if (!digits) {
      onChange("");
      return;
    }
    const parsed = parsePhoneNumberFromString(digits, next);
    const nextDial = `+${getCountryCallingCode(next)}`;
    onChange(parsed && parsed.isValid() ? parsed.number : `${nextDial}${digits}`);
  }

  return (
    <div ref={boxRef} className="grid gap-1">
      <div
        className={`relative flex items-center rounded-xl border bg-[var(--input)] min-h-11 ${
          inlineErr
            ? "border-[var(--error)]"
            : "border-[var(--control)] focus-within:border-primary"
        }`}
      >
        <button
          type="button"
          disabled={disabled}
          aria-label={`Country code ${currentOpt.name} (${currentOpt.dial})`}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-1 px-2.5 h-full border-r border-border text-xs font-semibold text-foreground shrink-0 hover:bg-[var(--card-elevated)] rounded-l-xl"
        >
          <span>{currentOpt.code}</span>
          <span className="text-muted">{currentOpt.dial}</span>
          <ChevronDown size={13} className="text-muted" aria-hidden />
        </button>

        <input
          id={inputId}
          name={name}
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          disabled={disabled}
          required={required}
          value={national}
          placeholder={placeholder}
          aria-invalid={Boolean(inlineErr)}
          aria-describedby={inlineErr ? errId : undefined}
          onChange={(e) => handleTextChange(e.target.value)}
          onBlur={() => setTouched(true)}
          className="w-full min-w-0 border-0 bg-transparent px-3 py-2 min-h-0 text-sm focus:outline-none"
        />

        {open && (
          <div
            role="listbox"
            aria-label="Select country"
            className="absolute left-0 top-full mt-1.5 z-50 w-72 rounded-xl border border-border bg-[var(--card)] shadow-xl p-2 grid gap-1.5"
          >
            <div className="flex items-center gap-2 rounded-lg border border-[var(--control)] bg-[var(--input)] px-2.5 min-h-9">
              <Search size={14} className="text-muted shrink-0" aria-hidden />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search country or code…"
                className="w-full min-w-0 border-0 bg-transparent p-0 min-h-0 text-xs focus:outline-none"
              />
            </div>
            <div className="max-h-56 overflow-y-auto grid gap-0.5">
              {filteredCountries.map((c) => (
                <button
                  key={c.code}
                  type="button"
                  role="option"
                  aria-selected={c.code === country}
                  onClick={() => handleCountrySelect(c.code)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs text-left ${
                    c.code === country
                      ? "bg-[var(--selected)] text-[var(--selected-foreground)] font-semibold"
                      : "text-foreground hover:bg-[var(--card-elevated)]"
                  }`}
                >
                  <span className="truncate">{c.name}</span>
                  <span className="text-muted shrink-0">{c.dial}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {inlineErr && (
        <span id={errId} className="text-xs text-[var(--error)]">
          {inlineErr}
        </span>
      )}
    </div>
  );
}
