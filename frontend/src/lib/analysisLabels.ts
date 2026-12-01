import type { DisclosureStatus, FindingCategory } from "./api";

const CATEGORY_LABELS: Record<FindingCategory, string> = {
  data_collection: "Data Collection",
  data_use: "Data Use",
  data_sharing: "Third-Party Sharing",
  data_retention: "Data Retention",
  user_rights: "User Rights",
  security: "Security",
  cookies_tracking: "Cookies & Tracking",
  childrens_privacy: "Children's Privacy",
  international_transfers: "International Transfers",
  policy_changes: "Policy Updates",
  contact_governance: "Contact & Governance",
};

interface StatusDisplay {
  label: string;
  badgeClass: string;
}

const STATUS_DISPLAY: Record<DisclosureStatus, StatusDisplay> = {
  disclosed: {
    label: "Disclosed",
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  vague_or_ambiguous: {
    label: "Vague or ambiguous",
    badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
  },
  uncertain: {
    label: "Uncertain",
    badgeClass: "border-borderWarm bg-blush/70 text-ink",
  },
  not_mentioned: {
    label: "Not mentioned",
    badgeClass: "border-borderWarm bg-canvas text-taupe",
  },
};

export function formatCategoryLabel(category: FindingCategory | string): string {
  return CATEGORY_LABELS[category as FindingCategory] ?? category.replace(/_/g, " ");
}

export function getDisclosureStatusDisplay(status: DisclosureStatus | string): StatusDisplay {
  return (
    STATUS_DISPLAY[status as DisclosureStatus] ?? {
      label: status.replace(/_/g, " "),
      badgeClass: "border-borderWarm bg-canvas text-taupe",
    }
  );
}
