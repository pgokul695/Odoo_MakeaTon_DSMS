export type School = {
  id: string;
  name: string;
  roles: string[];
  grants: string[];
  timezone: string;
  member: string;
};
export type Account = { name: string; email: string; schools: School[] };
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
      headers: data
        ? { "Content-Type": "application/json", "X-CSRF": "1" }
        : {},
      body: JSON.stringify(data),
    },
  );
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && location.pathname === "/dashboard")
      location.replace("/login");
    throw new Error(
      result.detail +
        (result.fields?.length ? " — " + result.fields.join(", ") : ""),
    );
  }
  return result;
}
