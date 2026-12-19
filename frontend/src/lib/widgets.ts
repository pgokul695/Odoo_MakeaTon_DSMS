import type { ActiveSchoolContext } from "./api";

export type WidgetSize = "small" | "half" | "full";

export const WIDGET_CATEGORIES = [
  "Overview and operations",
  "Admissions",
  "Training",
  "Finance",
  "Fleet",
  "Learning and licences",
  "Staff",
  "Optional extensions",
] as const;

export type WidgetCategory = (typeof WIDGET_CATEGORIES)[number];

export type WidgetDefinition = {
  id: string;
  title: string;
  description: string;
  category: WidgetCategory;
  defaultSize: WidgetSize;
  supportedSizes: WidgetSize[];
  requiredPermissions: string[];
  requiredCapabilities: string[];
  extensionName?: string;
  optional: boolean;
};

export const WIDGET_REGISTRY: WidgetDefinition[] = [
  {
    id: "quick_links",
    title: "Quick links",
    description: "Pin and reorder your most frequent destinations and actions.",
    category: "Overview and operations",
    defaultSize: "full",
    supportedSizes: ["full"],
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: true,
  },
  {
    id: "action_centre",
    title: "Action centre",
    description: "Unresolved operational tasks requiring your attention.",
    category: "Overview and operations",
    defaultSize: "half",
    supportedSizes: ["half", "full"],
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: true,
  },
  {
    id: "notifications_summary",
    title: "Recent notifications",
    description: "Latest account, membership, and school updates.",
    category: "Overview and operations",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["notifications.read"],
    requiredCapabilities: ["core.notifications"],
    optional: true,
  },
  {
    id: "crm_overview",
    title: "Enquiries & follow-ups",
    description: "Open enquiries and overdue follow-up tasks.",
    category: "Admissions",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["enquiries.read"],
    requiredCapabilities: ["core.crm"],
    optional: true,
  },
  {
    id: "enrollment_overview",
    title: "Enrollments",
    description: "Active and pending course enrollments.",
    category: "Admissions",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["enrollments.read"],
    requiredCapabilities: ["core.enrollments"],
    optional: true,
  },
  {
    id: "referral_overview",
    title: "Referral performance",
    description: "Attributed enquiries and conversion rate.",
    category: "Admissions",
    defaultSize: "small",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["referrals.read"],
    requiredCapabilities: ["core.referrals"],
    optional: true,
  },
  {
    id: "documents_overview",
    title: "Document review queue",
    description: "Documents awaiting human review or extraction retry.",
    category: "Overview and operations",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["documents.review"],
    requiredCapabilities: ["core.documents"],
    optional: true,
  },
  {
    id: "schedule_overview",
    title: "Lesson schedule",
    description: "Confirmed, completed, and disrupted lessons with recovery status.",
    category: "Training",
    defaultSize: "half",
    supportedSizes: ["half", "full"],
    requiredPermissions: ["scheduling.read"],
    requiredCapabilities: ["core.scheduling"],
    optional: true,
  },
  {
    id: "finance_overview",
    title: "Finance & collections",
    description: "Invoiced, collected, receivables, and cash awaiting handover.",
    category: "Finance",
    defaultSize: "half",
    supportedSizes: ["half", "full"],
    requiredPermissions: ["finance.read"],
    requiredCapabilities: ["core.finance"],
    optional: true,
  },
  {
    id: "learning_progress",
    title: "Learning & readiness",
    description: "Pending practical assessments and learner readiness overview.",
    category: "Learning and licences",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["learning.read"],
    requiredCapabilities: ["core.learning"],
    optional: true,
  },
  {
    id: "licence_overview",
    title: "Licences & driving tests",
    description: "Expiring learner licences and first-attempt test pass rate.",
    category: "Learning and licences",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["licences.read"],
    requiredCapabilities: ["core.licences"],
    optional: true,
  },
  {
    id: "fleet_overview",
    title: "Fleet & compliance",
    description: "Operational vehicles, restrictions, and expiring documents.",
    category: "Fleet",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["fleet.read"],
    requiredCapabilities: ["core.fleet"],
    optional: true,
  },
  {
    id: "availability_overview",
    title: "Instructor availability",
    description: "Active instructors, shifts, and pending leave reviews.",
    category: "Training",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["availability.read"],
    requiredCapabilities: ["core.availability"],
    optional: true,
  },
  {
    id: "user_management_summary",
    title: "School directory",
    description: "Live member and open invitation counts.",
    category: "Staff",
    defaultSize: "small",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["members.manage"],
    requiredCapabilities: ["core.members"],
    optional: true,
  },
  {
    id: "linked_learners",
    title: "Permitted learners",
    description: "Learners you are assigned to, sponsor, or manage.",
    category: "Training",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["learners.read"],
    requiredCapabilities: ["core.learners"],
    optional: true,
  },
  {
    id: "school_context",
    title: "School access",
    description: "Your active school roles, timezone, and enabled features.",
    category: "Overview and operations",
    defaultSize: "small",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: true,
  },
  {
    id: "account_security",
    title: "Account & preferences",
    description: "Signed-in identity and workspace customization status.",
    category: "Overview and operations",
    defaultSize: "small",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: ["core.workspace"],
    optional: true,
  },
  // Optional extension widgets
  {
    id: "garage_overview",
    title: "Garage & work orders",
    description: "Open repair jobs, post-repair inspections, and low-stock parts.",
    category: "Optional extensions",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["garage.read"],
    requiredCapabilities: ["garage.work_orders"],
    extensionName: "Garage & Workshop Management",
    optional: true,
  },
  {
    id: "simulator_overview",
    title: "Simulator bays & sessions",
    description: "Active simulator bays, booked sessions, and completion stats.",
    category: "Optional extensions",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["simulator.read"],
    requiredCapabilities: ["simulator.sessions"],
    extensionName: "Simulator Management",
    optional: true,
  },
  {
    id: "payroll_overview",
    title: "Staff payroll",
    description: "Current pay period runs, pending approvals, and net payouts.",
    category: "Optional extensions",
    defaultSize: "half",
    supportedSizes: ["small", "half"],
    requiredPermissions: ["payroll.read"],
    requiredCapabilities: ["staff.payroll"],
    extensionName: "Staff Management & Payroll",
    optional: true,
  },
  {
    id: "accounting_overview",
    title: "Accounting & ledgers",
    description: "Journal entries, net profit/loss, GST summary, and open receivables.",
    category: "Optional extensions",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["accounting.read"],
    requiredCapabilities: ["finance.ledgers"],
    extensionName: "Advanced Accounting",
    optional: true,
  },
  {
    id: "branch_overview",
    title: "Branch operations",
    description: "Active branches, cross-branch transfers, and branch utilization.",
    category: "Optional extensions",
    defaultSize: "half",
    supportedSizes: ["small", "half", "full"],
    requiredPermissions: ["branches.read"],
    requiredCapabilities: ["school.multi_branch"],
    extensionName: "Multi-Branch Operations",
    optional: true,
  },
];

export function resolveWidgetSize(
  def: WidgetDefinition,
  savedSize?: string | null,
): WidgetSize {
  if (
    savedSize &&
    (savedSize === "small" || savedSize === "half" || savedSize === "full") &&
    def.supportedSizes.includes(savedSize)
  ) {
    return savedSize;
  }
  return def.defaultSize;
}

export function getAuthorizedWidgets(
  school: ActiveSchoolContext | null,
): WidgetDefinition[] {
  if (!school) return [];
  return WIDGET_REGISTRY.filter(
    (w) =>
      w.requiredPermissions.every((p) => school.permissions.includes(p)) &&
      w.requiredCapabilities.every((c) => school.capabilities.includes(c)),
  );
}

export function getDefaultWidgetOrder(
  school: ActiveSchoolContext | null,
): string[] {
  if (!school) return [];
  const roles = new Set(school.roles);
  const authorizedIds = new Set(getAuthorizedWidgets(school).map((w) => w.id));

  let preset: string[];
  if (roles.has("owner") || roles.has("admin")) {
    preset = [
      "quick_links",
      "action_centre",
      "schedule_overview",
      "finance_overview",
      "fleet_overview",
      "notifications_summary",
    ];
  } else if (roles.has("office")) {
    preset = [
      "quick_links",
      "action_centre",
      "schedule_overview",
      "crm_overview",
      "documents_overview",
      "finance_overview",
    ];
  } else if (roles.has("mechanic") || roles.has("garage_manager")) {
    preset = [
      "quick_links",
      "garage_overview",
      "fleet_overview",
      "action_centre",
    ];
  } else if (roles.has("instructor")) {
    preset = [
      "quick_links",
      "action_centre",
      "schedule_overview",
      "learning_progress",
      "fleet_overview",
    ];
  } else if (roles.has("parent") || roles.has("student")) {
    preset = [
      "quick_links",
      "schedule_overview",
      "learning_progress",
      "licence_overview",
      "finance_overview",
    ];
  } else {
    preset = ["quick_links", "action_centre", "notifications_summary"];
  }

  return preset.filter((id) => authorizedIds.has(id));
}
