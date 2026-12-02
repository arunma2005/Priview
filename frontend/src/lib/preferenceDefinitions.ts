/**
 * Metadata and pure profile-update helpers for M3 privacy preferences.
 *
 * All preference evaluation and question generation remain in the backend
 * (M3.1 coverage engine). This module only defines plain-language UI metadata
 * and safe, non-destructive mutations of PreferenceProfile.
 */

import type {
  FollowUpQuestion,
  PracticeContext,
  PreferenceDimension,
  PreferenceEntry,
  PreferenceLevel,
  PreferenceProfile,
  PreferenceSource,
} from "./api";
import { createEmptyPreferenceProfile } from "./preferencesStorage";

export interface PreferenceDimensionMeta {
  dimension: PreferenceDimension;
  title: string;
  question: string;
  tier: "core" | "advanced";
  choiceDescriptions: Record<Exclude<PreferenceLevel, "unsure">, string>;
}

export const PREFERENCE_DIMENSIONS_META: readonly PreferenceDimensionMeta[] = [
  {
    dimension: "data_collection",
    title: "Data collection minimisation",
    question:
      "How comfortable are you with services collecting personal details beyond what is strictly needed?",
    tier: "core",
    choiceDescriptions: {
      strict: "Collect only what is strictly required",
      balanced: "Core service details and basic diagnostics are fine",
      relaxed: "Broad data collection is acceptable if disclosed",
    },
  },
  {
    dimension: "location_device_tracking",
    title: "Location & device tracking",
    question:
      "How comfortable are you with services tracking your physical location or device identifiers?",
    tier: "core",
    choiceDescriptions: {
      strict: "Avoid location or device tracking",
      balanced: "Acceptable only for essential delivery or navigation",
      relaxed: "Location and device tracking are fine if disclosed",
    },
  },
  {
    dimension: "targeted_advertising",
    title: "Targeted advertising",
    question:
      "How comfortable are you with your browsing or activity being used for targeted or behavioural ads?",
    tier: "core",
    choiceDescriptions: {
      strict: "No targeted advertising or ad profiling",
      balanced: "Only minimal non-intrusive measurement",
      relaxed: "Targeted advertising is acceptable",
    },
  },
  {
    dimension: "third_party_sharing",
    title: "Third-party sharing",
    question:
      "How comfortable are you with your data being shared with external partners or third parties?",
    tier: "core",
    choiceDescriptions: {
      strict: "Do not share with third parties",
      balanced: "Acceptable only with essential processors (e.g. payments, delivery)",
      relaxed: "Sharing with partners is acceptable if disclosed",
    },
  },
  {
    dimension: "data_retention",
    title: "Data retention & deletion",
    question:
      "How strict are you about requiring concrete deletion timeframes rather than open-ended storage?",
    tier: "core",
    choiceDescriptions: {
      strict: "Require short, concrete deletion timeframes",
      balanced: "Reasonable operational retention periods are fine",
      relaxed: "Open-ended retention is acceptable if stated",
    },
  },
  {
    dimension: "user_rights",
    title: "User rights & control",
    question:
      "How important are clear, accessible rights to view, export, opt out, and delete your data?",
    tier: "core",
    choiceDescriptions: {
      strict: "Expect strong, self-service access and deletion controls",
      balanced: "Standard request-based rights are acceptable",
      relaxed: "Minimal controls are acceptable",
    },
  },
  {
    dimension: "secondary_use_profiling",
    title: "Secondary use, AI & profiling",
    question:
      "How comfortable are you with your data being used for automated profiling or AI model training?",
    tier: "advanced",
    choiceDescriptions: {
      strict: "Do not use my data for profiling or AI training",
      balanced: "Limited personalisation within the app is fine",
      relaxed: "Secondary use and AI training are acceptable if disclosed",
    },
  },
  {
    dimension: "international_transfers",
    title: "International transfers",
    question:
      "How comfortable are you with your personal data being transferred or stored across international borders?",
    tier: "advanced",
    choiceDescriptions: {
      strict: "Require strong cross-border safeguards or local storage",
      balanced: "Transfers with standard legal safeguards are acceptable",
      relaxed: "Cross-border transfers are acceptable if disclosed",
    },
  },
];

export const CORE_DIMENSION_META = PREFERENCE_DIMENSIONS_META.filter(
  (d) => d.tier === "core",
);

export const ADVANCED_DIMENSION_META = PREFERENCE_DIMENSIONS_META.filter(
  (d) => d.tier === "advanced",
);

export const LEVEL_LABELS: Record<PreferenceLevel, string> = {
  strict: "Strict",
  balanced: "Balanced",
  relaxed: "Relaxed",
  unsure: "Unsure",
};

export const SOURCE_LABELS: Record<PreferenceSource, string> = {
  explicit_user: "Your choice",
  confirmed_preset: "Confirmed preset",
  policy_clarification: "Policy clarification",
  suggested_inferred: "Suggested (unconfirmed)",
};

export function isAuthoritativeEntry(entry: PreferenceEntry): boolean {
  return (
    entry.level !== null &&
    entry.level !== "unsure" &&
    entry.source !== "suggested_inferred"
  );
}

export function getGeneralEntry(
  profile: PreferenceProfile,
  dimension: PreferenceDimension,
): PreferenceEntry | undefined {
  const matches = profile.entries.filter(
    (e) => e.dimension === dimension && e.scope === "general",
  );
  return matches.length > 0 ? matches[matches.length - 1] : undefined;
}

export function getContextualEntries(profile: PreferenceProfile): PreferenceEntry[] {
  return profile.entries.filter((e) => e.scope === "contextual");
}

export function countAnsweredCoreDimensions(profile: PreferenceProfile): number {
  return CORE_DIMENSION_META.filter((meta) => {
    const entry = getGeneralEntry(profile, meta.dimension);
    return entry !== undefined && isAuthoritativeEntry(entry);
  }).length;
}

export function describePracticeContext(ctx: PracticeContext | null | undefined): string {
  if (!ctx) return "Specific context";
  const parts: string[] = [];
  if (ctx.data_category && ctx.data_category !== "unspecified") {
    parts.push(ctx.data_category.replace(/_/g, " "));
  }
  if (ctx.purpose && ctx.purpose !== "unspecified") {
    parts.push(ctx.purpose.replace(/_/g, " "));
  }
  if (ctx.recipient && ctx.recipient !== "none" && ctx.recipient !== "unspecified") {
    parts.push(ctx.recipient.replace(/_/g, " "));
  }
  if (parts.length === 0 && ctx.context_key) {
    parts.push(ctx.context_key.replace(/[_:]/g, " "));
  }
  return parts.join(" · ") || "Specific context";
}

export function upsertGeneralPreference(
  profile: PreferenceProfile | null,
  dimension: PreferenceDimension,
  level: PreferenceLevel | null,
): PreferenceProfile {
  const base = profile ?? createEmptyPreferenceProfile();
  const now = new Date().toISOString();
  const prefId = `pref-${dimension}-general`;

  // Preserve all contextual entries and other general entries intact.
  const withoutExistingGeneral = base.entries.filter(
    (e) => !(e.dimension === dimension && e.scope === "general"),
  );

  const nextEntries =
    level === null
      ? withoutExistingGeneral
      : [
          ...withoutExistingGeneral,
          {
            preference_id: prefId,
            dimension,
            level,
            source: "explicit_user" as const,
            scope: "general" as const,
            context: null,
            updated_at: now,
          },
        ];

  const generalKey = `${dimension}:general`;
  const nextDismissed =
    level !== null && level !== "unsure"
      ? base.dismissed_question_keys.filter((k) => k !== generalKey)
      : base.dismissed_question_keys;

  return {
    ...base,
    entries: nextEntries,
    dismissed_question_keys: nextDismissed,
    updated_at: now,
  };
}

export function upsertClarificationAnswer(
  profile: PreferenceProfile | null,
  question: FollowUpQuestion,
  level: PreferenceLevel,
): PreferenceProfile {
  const base = profile ?? createEmptyPreferenceProfile();
  const now = new Date().toISOString();

  const hasContextAxes = Boolean(
    question.suggested_context &&
      (question.suggested_context.purpose ||
        question.suggested_context.recipient ||
        question.suggested_context.data_category ||
        question.suggested_context.context_key),
  );
  const scope =
    question.scope === "contextual" && hasContextAxes ? "contextual" : "general";

  const prefId =
    scope === "general"
      ? `pref-${question.dimension}-general`
      : `pref-clarify-${question.question_key}`.slice(0, 80);

  // Never overwrite a general preference when saving a contextual clarification.
  const remaining = base.entries.filter((e) => {
    if (scope === "general") {
      return !(e.dimension === question.dimension && e.scope === "general");
    }
    return e.preference_id !== prefId;
  });

  const entry: PreferenceEntry = {
    preference_id: prefId,
    dimension: question.dimension,
    level,
    source: "policy_clarification",
    scope,
    context: scope === "contextual" ? question.suggested_context : null,
    updated_at: now,
  };

  const nextDismissed =
    level === "unsure"
      ? base.dismissed_question_keys.includes(question.question_key)
        ? base.dismissed_question_keys
        : [...base.dismissed_question_keys, question.question_key]
      : base.dismissed_question_keys.filter((k) => k !== question.question_key);

  return {
    ...base,
    entries: [...remaining, entry],
    dismissed_question_keys: nextDismissed,
    updated_at: now,
  };
}

export function dismissFollowUpQuestion(
  profile: PreferenceProfile | null,
  questionKey: string,
): PreferenceProfile {
  const base = profile ?? createEmptyPreferenceProfile();
  const now = new Date().toISOString();
  const nextDismissed = base.dismissed_question_keys.includes(questionKey)
    ? base.dismissed_question_keys
    : [...base.dismissed_question_keys, questionKey];

  return {
    ...base,
    dismissed_question_keys: nextDismissed,
    updated_at: now,
  };
}

export function removePreferenceEntry(
  profile: PreferenceProfile,
  preferenceId: string,
): PreferenceProfile {
  return {
    ...profile,
    entries: profile.entries.filter((e) => e.preference_id !== preferenceId),
    updated_at: new Date().toISOString(),
  };
}
