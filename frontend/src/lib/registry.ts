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
  | "simulators"
  | "payroll"
  | "accounting"
  | "branches"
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

export type NavGroup =
  | "Overview"
  | "People"
  | "Training"
  | "Fleet"
  | "Finance"
  | "Administration";

export type RegistryEntry = {
  id: string;
  label: string;
  description: string;
  category: "Navigation" | "Workspace" | "Administration";
  navGroup?: NavGroup;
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
    description: "Daily workspace and quick actions",
    category: "Navigation",
    navGroup: "Overview",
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
    description: "Leads, follow-ups, and trial requests",
    category: "Navigation",
    navGroup: "People",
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
    description: "Course enrollments and agreements",
    category: "Navigation",
    navGroup: "People",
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
    description: "Learner profiles, guardians, and documents",
    category: "Navigation",
    navGroup: "People",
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
    description: "Course catalogue and pricing",
    category: "Navigation",
    navGroup: "Training",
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
    description: "Instructor shifts and leave",
    category: "Navigation",
    navGroup: "Training",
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
    description: "Lessons, bookings, and recovery",
    category: "Navigation",
    navGroup: "Training",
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
    description: "Invoices, payments, and cash handovers",
    category: "Navigation",
    navGroup: "Finance",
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
    description: "Driving skills, practice tests, and test readiness",
    category: "Navigation",
    navGroup: "Training",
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
    description: "Learner licences, driving tests, and certificates",
    category: "Navigation",
    navGroup: "Training",
    icon: "licences",
    href: "/licences",
    keywords: ["rto", "sarathi", "learner licence", "licence expiring", "licence compliance", "driving test", "certificate", "form 5"],
    requiredPermissions: ["licences.read"],
    requiredCapabilities: ["core.licences"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "reports",
    label: "Reports",
    description: "School reports, capacity, and CSV exports",
    category: "Navigation",
    navGroup: "Finance",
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
    description: "Vehicles, compliance, inspections, and incidents",
    category: "Navigation",
    navGroup: "Fleet",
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
    label: "Route planning",
    description: "Optimize vehicle routes and reduce empty travel",
    category: "Navigation",
    navGroup: "Fleet",
    icon: "route_preview",
    href: "/route-preview",
    keywords: ["routing", "optimization", "vrp", "or-tools", "deadhead", "benchmark"],
    requiredPermissions: ["routing.preview"],
    requiredCapabilities: ["core.routing_optimization"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "simulators",
    label: "Simulators",
    description: "Simulator bays and sessions",
    category: "Navigation",
    navGroup: "Training",
    icon: "schedule",
    href: "/simulators",
    keywords: ["simulator", "bays", "sessions", "training"],
    requiredPermissions: ["courses.read"],
    requiredCapabilities: ["simulator.sessions"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "payroll",
    label: "Payroll",
    description: "Staff compensation and payroll runs",
    category: "Administration",
    navGroup: "Finance",
    icon: "finance",
    href: "/payroll",
    keywords: ["payroll", "salary", "staff", "payouts"],
    requiredPermissions: ["finance.manage"],
    requiredCapabilities: ["staff.payroll"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "accounting",
    label: "Accounting",
    description: "Trial balance, GST summary, and ledgers",
    category: "Administration",
    navGroup: "Finance",
    icon: "finance",
    href: "/accounting",
    keywords: ["accounting", "ledger", "trial balance", "gst", "credit notes"],
    requiredPermissions: ["finance.manage"],
    requiredCapabilities: ["finance.ledgers"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "branches",
    label: "Branches",
    description: "Locations, transfers, and branch comparison",
    category: "Administration",
    navGroup: "Administration",
    icon: "extensions",
    href: "/branches",
    keywords: ["branches", "locations", "transfers", "kakkanad", "edappally", "aluva"],
    requiredPermissions: ["extensions.read"],
    requiredCapabilities: ["school.multi_branch"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "garage",
    label: "Garage",
    description: "Work orders, repairs, and parts",
    category: "Navigation",
    navGroup: "Fleet",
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
    description: "Referral codes and conversions",
    category: "Navigation",
    navGroup: "People",
    icon: "referrals",
    href: "/referrals",
    keywords: ["links", "codes", "attribution", "conversion"],
    requiredPermissions: ["referrals.read"],
    requiredCapabilities: ["core.referrals"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "documents",
    label: "Documents",
    description: "Document uploads and verification",
    category: "Navigation",
    navGroup: "Administration",
    icon: "documents",
    href: "/documents",
    keywords: ["ocr", "pdf", "extraction", "review", "rc", "licence", "insurance"],
    requiredPermissions: ["documents.review"],
    requiredCapabilities: ["core.documents"],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "transport",
    label: "Transport lookup",
    description: "Vehicle and licence lookups (simulated)",
    category: "Administration",
    navGroup: "Administration",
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
    description: "Instructor profiles and categories",
    category: "Administration",
    navGroup: "People",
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
    description: "Memberships, roles, and invitations",
    category: "Administration",
    navGroup: "People",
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
    description: "Updates and tasks needing attention",
    category: "Navigation",
    icon: "notifications",
    href: "/notifications",
    keywords: ["alerts", "inbox", "updates", "actions", "activity"],
    requiredPermissions: ["notifications.read"],
    requiredCapabilities: ["core.notifications"],
    contexts: ["mobile_nav", "quick_link", "command_palette"],
    mobilePrimary: true,
  },
  {
    id: "settings.workspace",
    label: "Workspace settings",
    description: "Appearance, navigation, and layout",
    category: "Workspace",
    navGroup: "Administration",
    icon: "settings",
    href: "/settings",
    keywords: ["preferences", "theme", "density", "motion", "appearance"],
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: ["core.workspace"],
    contexts: ["quick_link", "command_palette"],
  },
  {
    id: "settings.onboarding",
    label: "Setup checklist",
    description: "School onboarding & initial configuration",
    category: "Administration",
    navGroup: "Administration",
    icon: "settings",
    href: "/onboarding",
    keywords: ["onboarding", "setup", "checklist", "launch", "getting started"],
    requiredPermissions: ["extensions.read"],
    requiredCapabilities: [],
    contexts: ["sidebar", "quick_link", "command_palette"],
  },
  {
    id: "settings.extensions",
    label: "Extensions",
    description: "Optional school modules",
    category: "Administration",
    navGroup: "Administration",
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
