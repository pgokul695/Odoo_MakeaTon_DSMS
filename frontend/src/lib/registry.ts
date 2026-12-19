import type { ActiveSchoolContext } from "./api";

export type ActionIconId =
  | "overview"
  | "users"
  | "learners"
  | "instructors"
  | "enquiries"
  | "enrollments"
  | "courses"
  | "availability"
  | "fleet"
  | "schedule"
  | "finance"
  | "learning"
  | "licences"
  | "reports"
  | "route_preview"
  | "garage"
  | "referrals"
  | "documents"
  | "transport"
  | "notifications"
  | "settings"
  | "extensions"
  | "search"
  | "theme"
  | "reset";

export type ActionContext =
  | "sidebar"
  | "mobile_nav"
  | "quick_link"
  | "command_palette";

export type RegistryEntry = {
  id: string;
  label: string;
  description: string;
  category: "Navigation" | "Workspace" | "Administration";
  icon: ActionIconId;
  href?: string;
  actionId?: "open_command_palette" | "toggle_theme" | "reset_workspace";
  keywords: string[];
  requiredPermissions: string[];
  requiredCapabilities: string[];
  contexts: ActionContext[];
  mobilePrimary?: boolean;
};

export const ACTION_REGISTRY: RegistryEntry[] = [
  {
    id: "overview",
    label: "Overview",
    description: "Personalised school workspace and quick actions",
    category: "Navigation",
    icon: "overview",
    href: "/dashboard",
    keywords: ["home", "dashboard", "workspace", "summary"],
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "enquiries",
    label: "Enquiries",
    description: "CRM leads, follow-ups, and trial requests",
    category: "Navigation",
    icon: "enquiries",
    href: "/enquiries",
    keywords: ["crm", "leads", "prospects", "follow-ups", "trial", "calls"],
    requiredPermissions: ["enquiries.read"],
    requiredCapabilities: ["core.crm"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "enrollments",
    label: "Enrollments",
    description: "Course enrollments, agreements, and approvals",
    category: "Navigation",
    icon: "enrollments",
    href: "/enrollments",
    keywords: ["admission", "joining", "agreement", "consent", "active", "add student", "new student"],
    requiredPermissions: ["enrollments.read"],
    requiredCapabilities: ["core.enrollments"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "learners",
    label: "Learners",
    description: "View permitted learner profiles, guardians, and documents",
    category: "Navigation",
    icon: "learners",
    href: "/learners",
    keywords: [
      "students",
      "pupils",
      "trainees",
      "guardians",
      "parents",
      "documents",
      "profiles",
    ],
    requiredPermissions: ["learners.read"],
    requiredCapabilities: ["core.learners"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "courses",
    label: "Courses",
    description: "Driving school course catalogue and pricing",
    category: "Navigation",
    icon: "courses",
    href: "/courses",
    keywords: ["packages", "pricing", "two-wheeler", "car", "refresher"],
    requiredPermissions: ["courses.read"],
    requiredCapabilities: ["core.courses"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "availability",
    label: "Availability",
    description: "Instructor shifts, qualifications, and leave exceptions",
    category: "Navigation",
    icon: "availability",
    href: "/availability",
    keywords: ["shifts", "leave", "roster", "hours", "instructors"],
    requiredPermissions: ["availability.read"],
    requiredCapabilities: ["core.availability"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "schedule",
    label: "Schedule",
    description: "Lesson calendar, booking, execution, and operational recovery",
    category: "Navigation",
    icon: "schedule",
    href: "/schedule",
    keywords: ["calendar", "lessons", "booking", "dispatch", "reschedule", "recovery"],
    requiredPermissions: ["scheduling.read"],
    requiredCapabilities: ["core.scheduling"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "finance",
    label: "Finance",
    description: "Invoices, Razorpay & cash payments, handovers, and compensation",
    category: "Navigation",
    icon: "finance",
    href: "/finance",
    keywords: ["invoices", "payments", "razorpay", "upi", "cash", "record payment", "receipts", "billing"],
    requiredPermissions: ["finance.pay.self"],
    requiredCapabilities: ["core.finance"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "learning",
    label: "Learning",
    description: "Competency progress, assessments, theory practice, and test readiness",
    category: "Navigation",
    icon: "learning",
    href: "/learning",
    keywords: ["competency", "assessment", "quiz", "mock test", "road signs", "readiness", "parking practice"],
    requiredPermissions: ["learning.read"],
    requiredCapabilities: ["core.learning"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "licences",
    label: "Licences",
    description: "Learner & driving licence journeys, RTO appointments, and certificates",
    category: "Navigation",
    icon: "licences",
    href: "/licences",
    keywords: ["rto", "sarathi", "learner licence", "licence expiring", "licence compliance", "driving test", "certificate", "form 5"],
    requiredPermissions: ["licences.read"],
    requiredCapabilities: ["core.licences"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "reports",
    label: "Reports & BI",
    description: "Owner analytics, capacity planning, optimization benchmarks, and CSV exports",
    category: "Navigation",
    icon: "reports",
    href: "/reports",
    keywords: ["analytics", "reports", "kpi", "revenue", "utilization", "capacity", "benchmark", "csv"],
    requiredPermissions: ["analytics.read"],
    requiredCapabilities: ["core.analytics"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "fleet",
    label: "Fleet",
    description: "Vehicles, compliance, inspections, breakdowns, and challans",
    category: "Navigation",
    icon: "fleet",
    href: "/fleet",
    keywords: ["vehicles", "cars", "scooters", "insurance", "puc", "breakdown", "car broken", "report breakdown", "challan"],
    requiredPermissions: ["fleet.read"],
    requiredCapabilities: ["core.fleet"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "route_preview",
    label: "Route preview",
    description: "Fleet route optimization preview and deadhead benchmarks",
    category: "Navigation",
    icon: "route_preview",
    href: "/route-preview",
    keywords: ["routing", "optimization", "vrp", "or-tools", "deadhead", "benchmark"],
    requiredPermissions: ["routing.preview"],
    requiredCapabilities: ["core.routing_optimization"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "garage",
    label: "Garage",
    description: "Work orders, repairs, and spare parts inventory",
    category: "Navigation",
    icon: "garage",
    href: "/garage",
    keywords: ["workshop", "mechanic", "work orders", "pending repair", "repairs", "parts", "inventory"],
    requiredPermissions: ["garage.read"],
    requiredCapabilities: ["garage.work_orders"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "referrals",
    label: "Referrals",
    description: "Referral codes, links, and conversion tracking",
    category: "Navigation",
    icon: "referrals",
    href: "/referrals",
    keywords: ["links", "codes", "attribution", "conversion"],
    requiredPermissions: ["referrals.read"],
    requiredCapabilities: ["core.referrals"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "documents",
    label: "Document review",
    description: "OCR extraction, field verification, and document queue",
    category: "Navigation",
    icon: "documents",
    href: "/documents",
    keywords: ["ocr", "pdf", "extraction", "review", "rc", "licence", "insurance"],
    requiredPermissions: ["documents.review"],
    requiredCapabilities: ["core.documents"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "transport",
    label: "Transport & MoRTH",
    description: "Synthetic VAHAN, SARATHI, and eChallan lookups",
    category: "Administration",
    icon: "transport",
    href: "/transport",
    keywords: ["vahan", "sarathi", "echallan", "morth", "parivahan", "licence"],
    requiredPermissions: ["transport.read"],
    requiredCapabilities: ["core.transport"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "instructors",
    label: "Instructors",
    description: "Instructor availability, shifts, and vehicle categories",
    category: "Administration",
    icon: "instructors",
    href: "/instructors",
    keywords: ["trainers", "teachers", "shifts", "staff"],
    requiredPermissions: ["instructors.read"],
    requiredCapabilities: ["core.instructors"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "users",
    label: "School users",
    description: "Manage school memberships, roles, and invitations",
    category: "Administration",
    icon: "users",
    href: "/users",
    keywords: ["accounts", "staff", "members", "invite", "roles", "directory"],
    requiredPermissions: ["members.manage"],
    requiredCapabilities: ["core.members"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "notifications",
    label: "Notifications",
    description: "Review recent updates and unresolved action items",
    category: "Navigation",
    icon: "notifications",
    href: "/notifications",
    keywords: ["alerts", "inbox", "updates", "actions", "activity"],
    requiredPermissions: ["notifications.read"],
    requiredCapabilities: ["core.notifications"],
    contexts: ["sidebar", "mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "settings.workspace",
    label: "Workspace settings",
    description: "Appearance, density, reduced motion, and layout defaults",
    category: "Workspace",
    icon: "settings",
    href: "/settings",
    keywords: ["preferences", "theme", "density", "motion", "appearance"],
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: ["core.workspace"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "settings.extensions",
    label: "Extensions",
    description: "Inspect school capabilities and optional modules",
    category: "Administration",
    icon: "extensions",
    href: "/settings/extensions",
    keywords: ["modules", "capabilities", "garage", "plugins", "features"],
    requiredPermissions: ["extensions.read"],
    requiredCapabilities: [],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "action.command_palette",
    label: "Search workspace",
    description: "Open the command palette and global search",
    category: "Workspace",
    icon: "search",
    actionId: "open_command_palette",
    keywords: ["find", "jump", "lookup", "ctrl+k", "cmd+k"],
    requiredPermissions: ["search.query"],
    requiredCapabilities: ["core.search"],
    contexts: ["quick_link"],
  },
  {
    id: "action.toggle_theme",
    label: "Cycle color theme",
    description: "Switch between light, dark, and system appearance",
    category: "Workspace",
    icon: "theme",
    actionId: "toggle_theme",
    keywords: ["dark mode", "light mode", "appearance"],
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: [],
    contexts: ["command_palette", "quick_link"],
  },
  {
    id: "action.reset_workspace",
    label: "Restore workspace defaults",
    description: "Reset pinned quick links and dashboard widget layout",
    category: "Workspace",
    icon: "reset",
    actionId: "reset_workspace",
    keywords: ["reset", "layout", "widgets", "defaults"],
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: [],
    contexts: ["command_palette"],
  },
];

export function isEntryAuthorized(
  entry: RegistryEntry,
  school: ActiveSchoolContext | null,
): boolean {
  if (!school) return false;
  const permsOk = entry.requiredPermissions.every((p) =>
    school.permissions.includes(p),
  );
  const capsOk = entry.requiredCapabilities.every((c) =>
    school.capabilities.includes(c),
  );
  return permsOk && capsOk;
}

export function getAuthorizedEntries(
  school: ActiveSchoolContext | null,
  context?: ActionContext,
): RegistryEntry[] {
  return ACTION_REGISTRY.filter(
    (entry) =>
      isEntryAuthorized(entry, school) &&
      (!context || entry.contexts.includes(context)),
  );
}

export function getDefaultPinnedActionIds(
  school: ActiveSchoolContext | null,
): string[] {
  if (!school) return [];
  const roles = new Set(school.roles);
  const candidate =
    roles.has("owner") || roles.has("admin")
      ? ["enquiries", "enrollments", "learners", "users"]
      : roles.has("office")
        ? ["enquiries", "enrollments", "learners", "courses"]
        : roles.has("instructor")
          ? ["learners", "enquiries", "referrals", "notifications"]
          : ["learners", "enrollments", "courses", "referrals"];
  const authorized = new Set(
    getAuthorizedEntries(school, "quick_link").map((e) => e.id),
  );
  return candidate.filter((id) => authorized.has(id));
}

export function scoreEntryMatch(entry: RegistryEntry, query: string): number {
  const q = query.trim().toLowerCase();
  if (!q) return 1;
  const label = entry.label.toLowerCase();
  const desc = entry.description.toLowerCase();
  if (label === q) return 100;
  if (label.startsWith(q)) return 85;
  if (label.includes(q)) return 70;
  if (entry.keywords.some((k) => k.toLowerCase().startsWith(q))) return 60;
  if (entry.keywords.some((k) => k.toLowerCase().includes(q))) return 45;
  if (desc.includes(q)) return 30;
  // Subsequence fuzzy check on label
  let qi = 0;
  for (let i = 0; i < label.length && qi < q.length; i++) {
    if (label[i] === q[qi]) qi++;
  }
  return qi === q.length ? 20 : 0;
}
