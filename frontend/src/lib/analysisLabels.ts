import type {
  AlignmentResult,
  DisclosureStatus,
  FindingCategory,
  PracticeStance,
} from "./api";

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

const STANCE_DISPLAY: Record<PracticeStance, StatusDisplay> = {
  protective: {
    label: "Protective",
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  necessary_or_standard: {
    label: "Standard operational",
    badgeClass: "border-borderWarm bg-canvas text-ink",
  },
  intrusive_or_broad: {
    label: "Intrusive or broad",
    badgeClass: "border-red-200 bg-red-50 text-red-800",
  },
  unclear: {
    label: "Unclear scope",
    badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
  },
};

export function getPracticeStanceDisplay(stance: PracticeStance | string): StatusDisplay {
  return (
    STANCE_DISPLAY[stance as PracticeStance] ?? {
      label: stance.replace(/_/g, " "),
      badgeClass: "border-borderWarm bg-canvas text-taupe",
    }
  );
}

const ALIGNMENT_DISPLAY: Record<AlignmentResult, StatusDisplay> = {
  aligned: {
    label: "Aligned",
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  partial_or_unclear: {
    label: "Partial / Unclear",
    badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
  },
  conflict: {
    label: "Conflict",
    badgeClass: "border-red-200 bg-red-50 text-red-800",
  },
  skipped: {
    label: "Skipped",
    badgeClass: "border-borderWarm bg-canvas text-taupe",
  },
};

export function getAlignmentDisplay(alignment: AlignmentResult | string): StatusDisplay {
  return (
    ALIGNMENT_DISPLAY[alignment as AlignmentResult] ?? {
      label: alignment.replace(/_/g, " "),
      badgeClass: "border-borderWarm bg-canvas text-taupe",
    }
  );
}
