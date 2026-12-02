import { useState } from "react";
import type {
  PreferenceDimension,
  PreferenceLevel,
  PreferenceProfile,
} from "../lib/api";
import {
  ADVANCED_DIMENSION_META,
  CORE_DIMENSION_META,
  LEVEL_LABELS,
  PREFERENCE_DIMENSIONS_META,
  SOURCE_LABELS,
  type PreferenceDimensionMeta,
  countAnsweredCoreDimensions,
  describePracticeContext,
  getContextualEntries,
  getGeneralEntry,
  removePreferenceEntry,
  upsertGeneralPreference,
} from "../lib/preferenceDefinitions";
import { createEmptyPreferenceProfile } from "../lib/preferencesStorage";

interface PreferenceProfilePanelProps {
  profile: PreferenceProfile | null;
  onChange: (next: PreferenceProfile) => void;
  onClear: () => void;
  onClose?: () => void;
  title?: string;
  closeLabel?: string;
}

const LEVELS: readonly PreferenceLevel[] = [
  "strict",
  "balanced",
  "relaxed",
  "unsure",
];

export function PreferenceProfilePanel({
  profile,
  onChange,
  onClear,
  onClose,
  title = "Your Privacy Preferences",
  closeLabel = "Done",
}: PreferenceProfilePanelProps) {
  const [showAdvanced, setShowAdvanced] = useState(false);

  const activeProfile = profile ?? createEmptyPreferenceProfile();
  const answeredCoreCount = countAnsweredCoreDimensions(activeProfile);
  const contextualEntries = getContextualEntries(activeProfile);
  const hasAnyStoredEntries =
    activeProfile.entries.length > 0 ||
    activeProfile.dismissed_question_keys.length > 0;

  function handleSelectLevel(
    dimension: PreferenceDimension,
    level: PreferenceLevel | null,
  ) {
    onChange(upsertGeneralPreference(activeProfile, dimension, level));
  }

  function handleRemoveEntry(preferenceId: string) {
    onChange(removePreferenceEntry(activeProfile, preferenceId));
  }

  return (
    <section
      aria-labelledby="preferences-panel-heading"
      className="space-y-6 rounded-lg border border-borderWarm bg-surface p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-borderWarm pb-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
            Optional Setup · {answeredCoreCount} of {CORE_DIMENSION_META.length} core answered
          </p>
          <h2
            id="preferences-panel-heading"
            className="mt-1 text-lg font-semibold text-ink"
          >
            {title}
          </h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-taupe">
            Answer only what matters to you—your choices are saved locally and reused
            across policies. Skipping or marking &ldquo;Unsure&rdquo; is never treated as
            consent.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hasAnyStoredEntries && (
            <button
              type="button"
              onClick={onClear}
              className="rounded border border-borderWarm bg-canvas px-3 py-1.5 text-xs font-medium text-taupe transition-colors hover:border-terracotta hover:text-terracotta"
            >
              Clear preferences
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="rounded bg-terracotta px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-terracotta-hover"
            >
              {closeLabel}
            </button>
          )}
        </div>
      </div>

      {/* Six core preference dimensions */}
      <div className="space-y-4">
        {CORE_DIMENSION_META.map((meta) => (
          <DimensionCard
            key={meta.dimension}
            meta={meta}
            entry={getGeneralEntry(activeProfile, meta.dimension)}
            onSelect={(lvl) => handleSelectLevel(meta.dimension, lvl)}
          />
        ))}
      </div>

      {/* Optional two advanced dimensions */}
      <div className="border-t border-borderWarm pt-4">
        <button
          type="button"
          aria-expanded={showAdvanced}
          onClick={() => setShowAdvanced((v) => !v)}
          className="text-xs font-semibold text-terracotta transition-colors hover:text-terracotta-hover"
        >
          {showAdvanced
            ? `Hide advanced preferences (${ADVANCED_DIMENSION_META.length})`
            : `Show optional advanced preferences (${ADVANCED_DIMENSION_META.length})`}
        </button>

        {showAdvanced && (
          <div className="mt-4 space-y-4">
            {ADVANCED_DIMENSION_META.map((meta) => (
              <DimensionCard
                key={meta.dimension}
                meta={meta}
                entry={getGeneralEntry(activeProfile, meta.dimension)}
                onSelect={(lvl) => handleSelectLevel(meta.dimension, lvl)}
              />
            ))}
          </div>
        )}
      </div>

      {/* Saved contextual policy clarifications */}
      {contextualEntries.length > 0 && (
        <div className="space-y-2.5 border-t border-borderWarm pt-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-taupe">
            Contextual clarifications ({contextualEntries.length})
          </h3>
          <p className="text-xs text-taupe">
            Specific answers saved for distinct purposes without overwriting your general
            preferences.
          </p>
          <ul className="space-y-2">
            {contextualEntries.map((entry) => {
              const dimTitle =
                PREFERENCE_DIMENSIONS_META.find((d) => d.dimension === entry.dimension)
                  ?.title ?? entry.dimension;
              const lvlText = entry.level ? LEVEL_LABELS[entry.level] : "Skipped";
              return (
                <li
                  key={entry.preference_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-borderWarm bg-canvas/70 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-semibold text-ink">{dimTitle}</span>
                    <span className="text-taupe">
                      {" "}
                      ({describePracticeContext(entry.context)})
                    </span>
                    <span className="ml-2 rounded border border-borderWarm bg-surface px-1.5 py-0.5 font-medium text-ink">
                      {lvlText}
                    </span>
                    <span className="ml-1.5 text-[11px] text-taupe">
                      · {SOURCE_LABELS[entry.source]}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleRemoveEntry(entry.preference_id)}
                    className="text-xs font-medium text-taupe underline-offset-2 hover:text-terracotta hover:underline"
                  >
                    Remove
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}

interface DimensionCardProps {
  meta: PreferenceDimensionMeta;
  entry: ReturnType<typeof getGeneralEntry>;
  onSelect: (level: PreferenceLevel | null) => void;
}

function DimensionCard({ meta, entry, onSelect }: DimensionCardProps) {
  const isUnconfirmedSuggested = entry?.source === "suggested_inferred";
  const selectedLevel = entry?.level ?? null;

  return (
    <fieldset className="rounded-lg border border-borderWarm bg-canvas/50 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <legend className="text-sm font-semibold text-ink">{meta.title}</legend>
        <div className="flex items-center gap-2">
          {entry && (
            <span className="text-[11px] text-taupe">
              {SOURCE_LABELS[entry.source]}
            </span>
          )}
          {selectedLevel !== null && (
            <button
              type="button"
              onClick={() => onSelect(null)}
              className="text-[11px] font-medium text-taupe underline-offset-2 hover:text-terracotta hover:underline"
            >
              Skip / clear
            </button>
          )}
        </div>
      </div>

      <p className="mt-1 text-xs leading-relaxed text-ink/80">{meta.question}</p>

      {isUnconfirmedSuggested && (
        <p className="mt-1.5 text-[11px] text-amber-800">
          Suggested value — choose an option below to explicitly confirm it.
        </p>
      )}

      <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {LEVELS.map((lvl) => {
          const active = selectedLevel === lvl && !isUnconfirmedSuggested;
          const desc =
            lvl === "unsure"
              ? "Leave unsure for now (not treated as consent)"
              : meta.choiceDescriptions[lvl];
          return (
            <button
              key={lvl}
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(lvl)}
              className={[
                "flex flex-col items-start rounded border px-3 py-2 text-left transition-colors",
                active
                  ? "border-terracotta bg-blush/50 text-ink"
                  : "border-borderWarm bg-surface text-ink/85 hover:border-terracotta/60",
              ].join(" ")}
            >
              <span className="text-xs font-semibold">
                {LEVEL_LABELS[lvl]}
              </span>
              <span className="mt-0.5 text-[11px] leading-snug text-taupe">
                {desc}
              </span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
