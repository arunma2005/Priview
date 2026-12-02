/**
 * Local-first browser persistence for Priview's versioned PreferenceProfile (M3.3).
 *
 * Uses localStorage with strict schema validation and safe fallbacks when
 * storage is unavailable, malformed, or from an unsupported schema version.
 */

import {
  PREFERENCE_SCHEMA_VERSION,
  type PracticeContext,
  type PreferenceDimension,
  type PreferenceEntry,
  type PreferenceLevel,
  type PreferenceProfile,
  type PreferenceScope,
  type PreferenceSource,
} from "./api";

export const PREFERENCE_STORAGE_KEY = `priview.preference_profile.v${PREFERENCE_SCHEMA_VERSION}`;

const VALID_DIMENSIONS = new Set<PreferenceDimension>([
  "data_collection",
  "location_device_tracking",
  "targeted_advertising",
  "third_party_sharing",
  "data_retention",
  "user_rights",
  "secondary_use_profiling",
  "international_transfers",
]);

const VALID_LEVELS = new Set<PreferenceLevel>([
  "strict",
  "balanced",
  "relaxed",
  "unsure",
]);

const VALID_SOURCES = new Set<PreferenceSource>([
  "explicit_user",
  "confirmed_preset",
  "policy_clarification",
  "suggested_inferred",
]);

const VALID_SCOPES = new Set<PreferenceScope>(["general", "contextual"]);

function resolveStorage(explicit?: Storage | null): Storage | null {
  if (explicit !== undefined) return explicit;
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
  } catch {
    return null;
  }
  return null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasContextAxes(ctx: PracticeContext | null | undefined): boolean {
  if (!ctx) return false;
  return Boolean(
    ctx.purpose || ctx.recipient || ctx.data_category || ctx.context_key,
  );
}

function isValidContext(raw: unknown): raw is PracticeContext {
  if (!isRecord(raw)) return false;
  for (const key of [
    "purpose",
    "recipient",
    "data_category",
    "context_key",
    "policy_scope_id",
  ] as const) {
    const val = raw[key];
    if (val !== undefined && val !== null && typeof val !== "string") {
      return false;
    }
  }
  return true;
}

function isValidEntry(raw: unknown): raw is PreferenceEntry {
  if (!isRecord(raw)) return false;
  if (typeof raw.preference_id !== "string" || !raw.preference_id.trim()) {
    return false;
  }
  if (!VALID_DIMENSIONS.has(raw.dimension as PreferenceDimension)) {
    return false;
  }
  if (raw.level !== null && !VALID_LEVELS.has(raw.level as PreferenceLevel)) {
    return false;
  }
  if (!VALID_SOURCES.has(raw.source as PreferenceSource)) {
    return false;
  }
  if (!VALID_SCOPES.has(raw.scope as PreferenceScope)) {
    return false;
  }
  if (typeof raw.updated_at !== "string" || !raw.updated_at.trim()) {
    return false;
  }
  if (raw.note !== undefined && raw.note !== null && typeof raw.note !== "string") {
    return false;
  }
  if (raw.context !== undefined && raw.context !== null) {
    if (!isValidContext(raw.context)) return false;
  }

  const ctx = (raw.context as PracticeContext | null | undefined) ?? null;
  if (raw.scope === "contextual" && !hasContextAxes(ctx)) {
    return false;
  }
  if (raw.scope === "general" && (hasContextAxes(ctx) || Boolean(ctx?.policy_scope_id))) {
    return false;
  }

  return true;
}

export function isValidPreferenceProfile(raw: unknown): raw is PreferenceProfile {
  if (!isRecord(raw)) return false;
  if (raw.schema_version !== PREFERENCE_SCHEMA_VERSION) return false;
  if (typeof raw.profile_id !== "string" || !raw.profile_id.trim()) return false;
  if (typeof raw.created_at !== "string" || !raw.created_at.trim()) return false;
  if (typeof raw.updated_at !== "string" || !raw.updated_at.trim()) return false;
  if (!Array.isArray(raw.entries) || !Array.isArray(raw.dismissed_question_keys)) {
    return false;
  }
  if (!raw.dismissed_question_keys.every((k) => typeof k === "string")) {
    return false;
  }

  const seenIds = new Set<string>();
  for (const entry of raw.entries) {
    if (!isValidEntry(entry)) return false;
    if (seenIds.has(entry.preference_id)) return false;
    seenIds.add(entry.preference_id);
  }
  return true;
}

export function createEmptyPreferenceProfile(
  profileId = "local-default",
): PreferenceProfile {
  const now = new Date().toISOString();
  return {
    schema_version: PREFERENCE_SCHEMA_VERSION,
    profile_id: profileId,
    entries: [],
    dismissed_question_keys: [],
    created_at: now,
    updated_at: now,
  };
}

/**
 * Load and validate the stored PreferenceProfile from localStorage.
 * Returns null if absent, malformed, unsupported version, or storage is unavailable.
 */
export function loadPreferenceProfile(
  storage?: Storage | null,
): PreferenceProfile | null {
  const target = resolveStorage(storage);
  if (!target) return null;

  try {
    const raw = target.getItem(PREFERENCE_STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isValidPreferenceProfile(parsed)) return null;
    return parsed;
  } catch {
    return null;
  }
}

/**
 * Save a validated PreferenceProfile to localStorage without mutating source
 * metadata or unanswered entries. Returns false if invalid or storage throws.
 */
export function savePreferenceProfile(
  profile: PreferenceProfile,
  storage?: Storage | null,
): boolean {
  if (!isValidPreferenceProfile(profile)) return false;
  const target = resolveStorage(storage);
  if (!target) return false;

  try {
    target.setItem(PREFERENCE_STORAGE_KEY, JSON.stringify(profile));
    return true;
  } catch {
    return false;
  }
}

/**
 * Remove any stored PreferenceProfile from localStorage safely.
 */
export function clearPreferenceProfile(storage?: Storage | null): boolean {
  const target = resolveStorage(storage);
  if (!target) return false;

  try {
    target.removeItem(PREFERENCE_STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}
