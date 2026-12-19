export type School = {
  id: string;
  name: string;
  roles: string[];
  permissions: string[];
  capabilities?: string[];
  grants: string[];
  timezone: string;
  member: string;
};
export type Theme = "light" | "dark" | "system";
export type Density = "comfortable" | "compact";
export type ReducedMotionPref = "system" | "reduce" | "no-preference";
export type Account = {
  theme: Theme | null;
  school_id: string | null;
  name: string;
  email: string;
  schools: School[];
};
export type RecentDestination = {
  id: string;
  label: string;
  route: string;
  entity_type?: string | null;
};
export type UsersViewPrefs = {
  default_tab: "members" | "invitations";
  sort_by: "name" | "email" | "role" | "status" | "joined" | "last_active";
  sort_dir: "asc" | "desc";
  group_by: "none" | "role" | "status";
  page_size: number;
  visible_columns: Array<"email" | "roles" | "status" | "joined" | "last_active">;
};
export type WorkspacePreferences = {
  pinned_actions: string[] | null;
  widget_order: string[] | null;
  hidden_widgets: string[];
  widget_sizes?: Record<string, "small" | "half" | "full">;
  sidebar_collapsed: boolean;
  default_destination: string | null;
  recent_destinations: RecentDestination[];
  users_view_prefs?: UsersViewPrefs | null;
  selected_branch_id?: string | null;
};
export type ActiveSchoolContext = {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  member: string;
  roles: string[];
  permissions: string[];
  capabilities: string[];
  enabled_extensions: string[];
  branches?: Array<{ id: string; code: string; name: string; is_primary: boolean }>;
};
export type WorkspaceContext = {
  user: { id: string; name: string; email: string };
  school_id: string | null;
  active_school: ActiveSchoolContext | null;
  schools: Array<{
    id: string;
    name: string;
    timezone: string;
    member: string;
    roles: string[];
  }>;
  global_preferences: {
    theme: Theme | null;
    density: Density;
    reduced_motion: ReducedMotionPref;
  };
  workspace_preferences: WorkspacePreferences;
  unread_notifications: number;
};
export type SearchResult = {
  entity_type: string;
  entity_id: string;
  title: string;
  subtitle: string | null;
  route: string;
  metadata: Record<string, unknown>;
};
export type NotificationItem = {
  id: string;
  school_id: string | null;
  kind: string;
  title: string;
  body: string;
  route: string | null;
  entity_type: string | null;
  entity_id: string | null;
  read_at: string | null;
  created: string;
};
export type ActionItem = {
  id: string;
  module: string;
  entity_type: string;
  entity_id: string;
  priority: string;
  status: string;
  title: string;
  description: string;
  route: string;
  due_at: string | null;
  responsible_member_id: string | null;
};
export type ExtensionInfo = {
  id: string;
  name: string;
  description: string;
  status: "planned" | "available";
  dependencies: string[];
  capabilities: string[];
  permissions: string[];
  roles: string[];
  responsibility_contract: string;
  enabled: boolean;
  config: Record<string, unknown>;
  config_version: number;
};
export type LearnerSummary = {
  id: string;
  name: string;
  account_name: string;
  instructor_id: string | null;
  gender?: string;
  preference_eligible?: boolean;
  instructor_preference?: string;
  can_edit: boolean;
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
    public field?: string,
  ) {
    super(message);
  }
}
const SAFE_RETURN_RE =
  /^\/(dashboard|users|learners|instructors|enquiries|enrollments|courses|availability|schedule|finance|learning|licences|fleet|route-preview|garage|referrals|documents|transport|notifications|reports|settings)(\?[^#]*)?$/;

export function sanitizeReturnPath(raw: string | null | undefined): string {
  if (!raw || !SAFE_RETURN_RE.test(raw)) return "/dashboard";
  return raw;
}

function isPublicRoute(pathname: string): boolean {
  return (
    pathname === "/" ||
    pathname.startsWith("/login") ||
    pathname.startsWith("/register") ||
    pathname.startsWith("/forgot-password") ||
    pathname.startsWith("/reset-password") ||
    pathname.startsWith("/verify-email") ||
    pathname.startsWith("/accept-invite")
  );
}

let sessionInvalidating = false;

export function broadcastAuthEvent(type: "session_expired" | "logout") {
  if (typeof window === "undefined") return;
  try {
    if (typeof BroadcastChannel !== "undefined") {
      const ch = new BroadcastChannel("firstgear_auth");
      ch.postMessage({ type, ts: Date.now() });
      ch.close();
    }
    localStorage.setItem("firstgear_auth_event", JSON.stringify({ type, ts: Date.now() }));
  } catch {}
}

function handleSessionExpired() {
  if (typeof window === "undefined" || sessionInvalidating) return;
  if (isPublicRoute(location.pathname)) return;
  sessionInvalidating = true;
  broadcastAuthEvent("session_expired");
  window.dispatchEvent(new CustomEvent("firstgear:session-expired"));
  const candidate = location.pathname + location.search;
  const nextParam = SAFE_RETURN_RE.test(candidate)
    ? "&next=" + encodeURIComponent(candidate)
    : "";
  location.replace("/login?expired=1" + nextParam);
}

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

export async function api<T = unknown>(
  path: string,
  data?: object,
  method = data ? "POST" : "GET",
  externalSignal?: AbortSignal,
): Promise<T> {
  const timeoutSignal = AbortSignal.timeout(20000);
  const signal = externalSignal
    ? AbortSignal.any([timeoutSignal, externalSignal])
    : timeoutSignal;
  const response = await fetch(
    `${API_BASE}${path}`,
    {
      method,
      credentials: "include",
      cache: "no-store",
      signal,
      headers: data
        ? { "Content-Type": "application/json", "X-CSRF": "1" }
        : {},
      body: data ? JSON.stringify(data) : undefined,
    },
  ).catch((err) => {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(
      "Cannot reach FirstGear. Check your connection and try again.",
      0,
    );
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    const status = response.status;
    if (status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/logout")) {
      handleSessionExpired();
    }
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
    throw new ApiError(
      message,
      status,
      detail?.error_code || detail?.code,
      detail?.field,
    );
  }
  return result;
}
export function savePreferences(values: {
  theme?: Theme;
  density?: Density;
  reduced_motion?: ReducedMotionPref;
  school_id?: string;
  target_school_id?: string;
  pinned_actions?: string[];
  widget_order?: string[];
  hidden_widgets?: string[];
  widget_sizes?: Record<string, "small" | "half" | "full">;
  sidebar_collapsed?: boolean;
  default_destination?: string | null;
  recent_destinations?: RecentDestination[];
  users_view_prefs?: UsersViewPrefs;
  selected_branch_id?: string | null;
}) {
  return api("/preferences", values, "PATCH");
}
export function resetWorkspacePreferences(schoolId: string) {
  return api("/preferences/reset?school_id=" + encodeURIComponent(schoolId), {});
}
export function fetchWorkspace() {
  return api<WorkspaceContext>("/workspace");
}
export function searchWorkspace(
  schoolId: string,
  query: string,
  signal?: AbortSignal,
) {
  return api<{ results: SearchResult[] }>(
    `/search?school_id=${encodeURIComponent(schoolId)}&q=${encodeURIComponent(query)}&limit=12`,
    undefined,
    "GET",
    signal,
  );
}
export function fetchNotifications(schoolId?: string) {
  const qs = schoolId ? `?school_id=${encodeURIComponent(schoolId)}` : "";
  return api<{ unread_count: number; items: NotificationItem[] }>(
    "/notifications" + qs,
  );
}
export function markNotificationRead(id: string) {
  return api(`/notifications/${encodeURIComponent(id)}/read`, {});
}
export function markAllNotificationsRead(schoolId?: string) {
  const qs = schoolId ? `?school_id=${encodeURIComponent(schoolId)}` : "";
  return api("/notifications/read-all" + qs, {});
}
export function fetchActionItems(schoolId: string) {
  return api<{ items: ActionItem[] }>(
    `/action-items?school_id=${encodeURIComponent(schoolId)}`,
  );
}
export function fetchSchoolExtensions(schoolId: string) {
  return api<{ items: ExtensionInfo[] }>(
    `/schools/${encodeURIComponent(schoolId)}/extensions`,
  );
}
export function updateSchoolExtension(
  schoolId: string,
  extensionId: string,
  payload: { enabled: boolean; config?: Record<string, unknown> },
) {
  return api(
    `/schools/${encodeURIComponent(schoolId)}/extensions/${encodeURIComponent(extensionId)}`,
    payload,
    "PUT",
  );
}
let pending: Promise<Account> | undefined;
export function session() {
  if (!pending)
    pending = api<Account>("/auth/me").finally(() => {
      pending = undefined;
    });
  return pending;
}
