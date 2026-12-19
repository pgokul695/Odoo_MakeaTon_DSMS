export type School = {
  id: string;
  name: string;
  roles: string[];
  permissions: string[];
  grants: string[];
  timezone: string;
  member: string;
};
export type Theme = "light" | "dark" | "system";
export type Account = {
  theme: Theme | null;
  school_id: string | null;
  name: string;
  email: string;
  schools: School[];
};
export type Member = {
  id: string;
  name: string;
  email: string;
  active: boolean;
  verified: boolean;
  roles: string[];
};
export type Invite = {
  id: string;
  email: string;
  role: string;
  expires: string;
};
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
  ) {
    super(message);
  }
}
export async function api<T = unknown>(
  path: string,
  data?: object,
  method = data ? "POST" : "GET",
): Promise<T> {
  const response = await fetch(
    (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1") + path,
    {
      method,
      credentials: "include",
      cache: "no-store",
      signal: AbortSignal.timeout(20000),
      headers: data
        ? { "Content-Type": "application/json", "X-CSRF": "1" }
        : {},
      body: JSON.stringify(data),
    },
  ).catch(() => {
    throw new ApiError(
      "Cannot reach FirstGear. Check your connection and try again.",
      0,
    );
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    const status = response.status;
    if (
      status === 401 &&
      ["/dashboard", "/select-school"].includes(location.pathname)
    )
      location.replace("/login?expired=1");
    const detail = result?.detail;
    const fields = result?.fields?.join(", ");
    const message =
      status === 429
        ? "Too many attempts. Wait a minute before trying again."
        : status >= 500 && status !== 502
          ? "FirstGear is temporarily unavailable. Try again shortly."
          : fields
            ? "Check these fields: " + fields
            : typeof detail === "string"
              ? detail
              : detail?.message || "Request unsuccessful. Please try again.";
    throw new ApiError(message, status, detail?.code);
  }
  return result;
}
export function savePreferences(values: { theme?: Theme; school_id?: string }) {
  return api("/auth/preferences", values, "PATCH");
}
let pending: Promise<Account> | undefined;
export function session() {
  if (!pending)
    pending = api<Account>("/auth/me").finally(() => {
      pending = undefined;
    });
  return pending;
}
