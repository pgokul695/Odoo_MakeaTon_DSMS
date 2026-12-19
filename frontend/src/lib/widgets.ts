import type { ActiveSchoolContext } from "./api";

export type WidgetSize = "compact" | "wide";

export type WidgetDefinition = {
  id: string;
  title: string;
  description: string;
  defaultSize: WidgetSize;
  requiredPermissions: string[];
  requiredCapabilities: string[];
  optional: boolean;
};

export const WIDGET_REGISTRY: WidgetDefinition[] = [
  {
    id: "quick_links",
    title: "Quick links",
    description: "Pin and reorder your most frequent destinations and actions.",
    defaultSize: "wide",
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: false,
  },
  {
    id: "action_centre",
    title: "Action centre",
    description: "Unresolved operational tasks requiring your attention.",
    defaultSize: "compact",
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: true,
  },
  {
    id: "notifications_summary",
    title: "Recent notifications",
    description: "Latest account, membership, and school updates.",
    defaultSize: "compact",
    requiredPermissions: ["notifications.read"],
    requiredCapabilities: ["core.notifications"],
    optional: true,
  },
  {
    id: "crm_overview",
    title: "Enquiries & follow-ups",
    description: "Open enquiries and overdue follow-up tasks.",
    defaultSize: "compact",
    requiredPermissions: ["enquiries.read"],
    requiredCapabilities: ["core.crm"],
    optional: true,
  },
  {
    id: "enrollment_overview",
    title: "Enrollments",
    description: "Active and pending course enrollments.",
    defaultSize: "compact",
    requiredPermissions: ["enrollments.read"],
    requiredCapabilities: ["core.enrollments"],
    optional: true,
  },
  {
    id: "referral_overview",
    title: "Referral performance",
    description: "Attributed enquiries and conversion rate.",
    defaultSize: "compact",
    requiredPermissions: ["referrals.read"],
    requiredCapabilities: ["core.referrals"],
    optional: true,
  },
  {
    id: "documents_overview",
    title: "Document review queue",
    description: "Documents awaiting human review or extraction retry.",
    defaultSize: "compact",
    requiredPermissions: ["documents.review"],
    requiredCapabilities: ["core.documents"],
    optional: true,
  },
  {
    id: "schedule_overview",
    title: "Lesson schedule",
    description: "Confirmed, completed, and disrupted lessons with recovery status.",
    defaultSize: "compact",
    requiredPermissions: ["scheduling.read"],
    requiredCapabilities: ["core.scheduling"],
    optional: true,
  },
  {
    id: "finance_overview",
    title: "Finance & collections",
    description: "Invoiced, collected, receivables, and cash awaiting handover.",
    defaultSize: "compact",
    requiredPermissions: ["finance.read"],
    requiredCapabilities: ["core.finance"],
    optional: true,
  },
  {
    id: "learning_progress",
    title: "Learning & readiness",
    description: "Competency coverage, mock test performance, and readiness status.",
    defaultSize: "compact",
    requiredPermissions: ["learning.read"],
    requiredCapabilities: ["core.learning"],
    optional: true,
  },
  {
    id: "licence_overview",
    title: "Licences & driving tests",
    description: "Expiring learner licences and first-attempt test pass rate.",
    defaultSize: "compact",
    requiredPermissions: ["licences.read"],
    requiredCapabilities: ["core.licences"],
    optional: true,
  },
  {
    id: "fleet_overview",
    title: "Fleet & compliance",
    description: "Operational vehicles, restrictions, and expiring documents.",
    defaultSize: "compact",
    requiredPermissions: ["fleet.read"],
    requiredCapabilities: ["core.fleet"],
    optional: true,
  },
  {
    id: "availability_overview",
    title: "Instructor availability",
    description: "Active instructors, shifts, and pending leave reviews.",
    defaultSize: "compact",
    requiredPermissions: ["availability.read"],
    requiredCapabilities: ["core.availability"],
    optional: true,
  },
  {
    id: "garage_overview",
    title: "Garage & work orders",
    description: "Open repair jobs, post-repair inspections, and low-stock parts.",
    defaultSize: "compact",
    requiredPermissions: ["garage.read"],
    requiredCapabilities: ["garage.work_orders"],
    optional: true,
  },
  {
    id: "user_management_summary",
    title: "School directory",
    description: "Live member and open invitation counts.",
    defaultSize: "compact",
    requiredPermissions: ["members.manage"],
    requiredCapabilities: ["core.members"],
    optional: true,
  },
  {
    id: "linked_learners",
    title: "Permitted learners",
    description: "Learners you are assigned to, sponsor, or manage.",
    defaultSize: "compact",
    requiredPermissions: ["learners.read"],
    requiredCapabilities: ["core.learners"],
    optional: true,
  },
  {
    id: "school_context",
    title: "School access",
    description: "Your active school roles, timezone, and enabled capabilities.",
    defaultSize: "compact",
    requiredPermissions: ["overview.read"],
    requiredCapabilities: [],
    optional: true,
  },
  {
    id: "account_security",
    title: "Account & preferences",
    description: "Signed-in identity and workspace customization status.",
    defaultSize: "compact",
    requiredPermissions: ["preferences.manage"],
    requiredCapabilities: ["core.workspace"],
    optional: true,
  },
];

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
      "licence_overview",
      "fleet_overview",
      "garage_overview",
      "availability_overview",
      "crm_overview",
      "enrollment_overview",
      "documents_overview",
      "referral_overview",
      "notifications_summary",
    ];
  } else if (roles.has("office")) {
    preset = [
      "quick_links",
      "action_centre",
      "schedule_overview",
      "finance_overview",
      "licence_overview",
      "fleet_overview",
      "availability_overview",
      "crm_overview",
      "enrollment_overview",
      "documents_overview",
      "notifications_summary",
    ];
  } else if (roles.has("mechanic") || roles.has("garage_manager")) {
    preset = [
      "quick_links",
      "garage_overview",
      "fleet_overview",
      "action_centre",
      "notifications_summary",
    ];
  } else if (roles.has("instructor")) {
    preset = [
      "quick_links",
      "action_centre",
      "schedule_overview",
      "learning_progress",
      "availability_overview",
      "fleet_overview",
      "linked_learners",
      "referral_overview",
      "notifications_summary",
    ];
  } else if (roles.has("parent") || roles.has("student")) {
    preset = [
      "quick_links",
      "schedule_overview",
      "learning_progress",
      "licence_overview",
      "enrollment_overview",
      "finance_overview",
      "linked_learners",
      "action_centre",
      "notifications_summary",
    ];
  } else {
    preset = ["quick_links", "action_centre", "notifications_summary"];
  }

  return preset.filter((id) => authorizedIds.has(id));
}
