export function validateRequired(val: string | null | undefined, label: string): string | null {
  if (!val || !val.trim()) return `${label} is required.`;
  return null;
}

export function validateEmail(val: string | null | undefined, required = false): string | null {
  const s = (val || "").trim();
  if (!s) return required ? "Email address is required." : null;
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s)) return "Enter a valid email address.";
  return null;
}

export function validatePhone(val: string | null | undefined, required = false): string | null {
  const s = (val || "").trim();
  if (!s) return required ? "Phone number is required." : null;
  const digits = s.replace(/\D/g, "");
  if (digits.length < 7 || digits.length > 15) {
    return "Enter a valid phone number (7–15 digits).";
  }
  return null;
}

export function validatePositiveNumber(val: string | number, label: string): string | null {
  const n = typeof val === "number" ? val : Number(val);
  if (!Number.isFinite(n) || n <= 0) return `${label} must be greater than zero.`;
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
  errorCode?: string;
  existingEnquiryId?: string;
  existingEnquiryCode?: string;
};

export function parseStructuredError(err: unknown): StructuredError {
  if (err instanceof Error) {
    return { message: err.message };
  }
  return { message: "Unexpected error occurred." };
}
