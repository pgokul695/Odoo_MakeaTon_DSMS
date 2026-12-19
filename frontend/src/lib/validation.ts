import {
  CountryCode,
  parsePhoneNumberFromString,
} from "libphonenumber-js/max";
import { ApiError } from "./api";

export function validateRequired(
  val: string | null | undefined,
  label: string,
): string | null {
  if (!val || !val.trim()) return `${label} is required.`;
  return null;
}

export function validateEmail(
  val: string | null | undefined,
  required = false,
): string | null {
  const s = (val || "").trim();
  if (!s) return required ? "Email address is required." : null;
  if (s.includes(" ") || s.includes("..")) {
    return "Enter a valid email address.";
  }
  const parts = s.split("@");
  if (parts.length !== 2 || !parts[0] || !parts[1]) {
    return "Enter a valid email address.";
  }
  const [local, domain] = parts;
  if (local.startsWith(".") || local.endsWith(".")) {
    return "Enter a valid email address.";
  }
  if (!domain.includes(".") || domain.startsWith(".") || domain.endsWith(".")) {
    return "Enter a valid email address.";
  }
  if (!/^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+$/.test(local)) {
    return "Enter a valid email address.";
  }
  if (!/^[a-zA-Z0-9.-]+$/.test(domain)) {
    return "Enter a valid email address.";
  }
  return null;
}

export function validatePhone(
  val: string | null | undefined,
  required = false,
  defaultCountry: CountryCode = "IN",
): string | null {
  const s = (val || "").trim();
  if (!s) return required ? "Phone number is required." : null;
  if ((s.match(/\+/g) || []).length > 1 || (s.includes("+") && !s.startsWith("+"))) {
    return "Enter a valid phone number without duplicate country codes.";
  }
  if (/[a-zA-Z]/.test(s)) {
    return "Enter a valid phone number containing digits only.";
  }
  const parsed = parsePhoneNumberFromString(s, defaultCountry);
  if (!parsed || !parsed.isValid()) {
    return "Enter a valid phone number for the selected country.";
  }
  return null;
}

export function normalizePhoneE164(
  val: string | null | undefined,
  defaultCountry: CountryCode = "IN",
): string | null {
  const s = (val || "").trim();
  if (!s) return null;
  const parsed = parsePhoneNumberFromString(s, defaultCountry);
  return parsed && parsed.isValid() ? parsed.number : s;
}

export function validatePositiveNumber(
  val: string | number,
  label: string,
): string | null {
  const n = typeof val === "number" ? val : Number(val);
  if (!Number.isFinite(n) || n <= 0) {
    return `${label} must be greater than zero.`;
  }
  return null;
}

export function validateDateRange(start: string, end: string): string | null {
  if (start && end && start > end) {
    return "End date must be on or after start date.";
  }
  return null;
}

export type StructuredError = {
  message: string;
  field?: string;
  errorCode?: string;
};

export function parseStructuredError(err: unknown): StructuredError {
  if (err instanceof ApiError) {
    return {
      message: err.message,
      field: err.field,
      errorCode: err.code,
    };
  }
  if (err instanceof Error) {
    return { message: err.message };
  }
  return { message: "Unexpected error occurred." };
}
