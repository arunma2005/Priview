import { useState } from "react";
import {
  formatCategoryLabel,
  getAlignmentDisplay,
  getDisclosureStatusDisplay,
  getPracticeStanceDisplay,
} from "../lib/analysisLabels";
import type {
  EvidenceReference,
  PersonalPrivacyFitScore,
  PrivacySafetyScore,
  ScoreFactor,
} from "../lib/api";

interface ScoreSummarySectionProps {
  safetyScore: PrivacySafetyScore | null;
  fitScore: PersonalPrivacyFitScore | null;
  recalculating?: boolean;
  scoringError?: string | null;
  onRetryScoring?: () => void;
  onOpenPreferences?: () => void;
  onInspectFactor: (factor: ScoreFactor, evidence?: EvidenceReference) => void;
}

export function ScoreSummarySection({
  safetyScore,
  fitScore,
  recalculating = false,
  scoringError = null,
  onRetryScoring,
  onOpenPreferences,
  onInspectFactor,
}: ScoreSummarySectionProps) {
  const [expandedSafety, setExpandedSafety] = useState<Record<string, boolean>>({});
  const [expandedFit, setExpandedFit] = useState<Record<string, boolean>>({});

  function toggleSafetyFactor(dim: string) {
    setExpandedSafety((prev) => ({ ...prev, [dim]: !prev[dim] }));
  }

  function toggleFitFactor(dim: string) {
    setExpandedFit((prev) => ({ ...prev, [dim]: !prev[dim] }));
  }

  return (
    <section aria-labelledby="scores-section-heading" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 id="scores-section-heading" className="text-lg font-semibold text-ink">
            Policy Scores
          </h2>
          <p className="text-xs text-taupe">
            Calculated deterministically from verified policy disclosures only—not legal
            advice or proof of real-world company behaviour.
          </p>
        </div>

        {recalculating && (
          <span
            role="status"
            className="rounded border border-borderWarm bg-surface px-2.5 py-1 text-xs font-medium text-terracotta"
          >
            Recalculating scores…
          </span>
        )}
      </div>

      {scoringError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          <span>Could not calculate scores: {scoringError}</span>
          {onRetryScoring && (
            <button
              type="button"
              onClick={onRetryScoring}
              className="rounded border border-red-300 bg-white px-3 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
            >
              Retry scoring
            </button>
          )}
        </div>
      )}

      {(safetyScore || fitScore) && (
        <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
          {/* Privacy Safety Score (preference-independent) */}
          {safetyScore && (
            <article
              aria-labelledby="safety-score-heading"
              className="space-y-4 rounded-lg border border-borderWarm bg-surface p-5"
            >
              <div className="flex items-start justify-between gap-4 border-b border-borderWarm pb-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-taupe">
                    Independent Assessment
                  </p>
                  <h3
                    id="safety-score-heading"
                    className="mt-1 text-base font-semibold text-ink"
                  >
                    Privacy Safety Score
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-taupe">
                    How protective are the privacy practices disclosed in this policy?
                  </p>
                </div>

                <ScoreBadge
                  score={safetyScore.score}
                  status={safetyScore.status}
                  emptyLabel="Insufficient evidence"
                />
              </div>

              <p className="text-xs leading-relaxed text-ink/90">
                {safetyScore.explanation}
              </p>

              {safetyScore.factors.length > 0 && (
                <div className="space-y-2.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-taupe">
                    Safety breakdown ({safetyScore.evaluated_dimensions.length} evaluated)
                  </h4>
                  <ul className="space-y-2">
                    {safetyScore.factors.map((factor) => (
                      <FactorRow
                        key={`safety-${factor.dimension}`}
                        factor={factor}
                        expanded={Boolean(expandedSafety[factor.dimension])}
                        onToggle={() => toggleSafetyFactor(factor.dimension)}
                        onInspectFactor={onInspectFactor}
                      />
                    ))}
                  </ul>
                </div>
              )}

              {safetyScore.skipped_dimensions.length > 0 && (
                <p className="text-[11px] text-taupe">
                  Not addressed in this policy:{" "}
                  {safetyScore.skipped_dimensions
                    .map((d) => d.replace(/_/g, " "))
                    .join(", ")}
                  .
                </p>
              )}
            </article>
          )}

          {/* Personal Privacy Fit Score (preference-dependent) */}
          {fitScore && (
            <article
              aria-labelledby="fit-score-heading"
              className="space-y-4 rounded-lg border border-borderWarm bg-surface p-5"
            >
              <div className="flex items-start justify-between gap-4 border-b border-borderWarm pb-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-terracotta">
                    Tailored to Your Profile
                  </p>
                  <h3
                    id="fit-score-heading"
                    className="mt-1 text-base font-semibold text-ink"
                  >
                    Personal Privacy Fit Score
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-taupe">
                    How well do the practices disclosed in this policy match your privacy
                    preferences?
                  </p>
                </div>

                <ScoreBadge
                  score={fitScore.score}
                  status={fitScore.status}
                  emptyLabel={
                    fitScore.status === "unanswered"
                      ? "Not answered"
                      : "Insufficient evidence"
                  }
                />
              </div>

              <p className="text-xs leading-relaxed text-ink/90">
                {fitScore.explanation}
              </p>

              {fitScore.status === "unanswered" && onOpenPreferences && (
                <div className="rounded border border-borderWarm bg-blush/30 p-3 text-xs text-ink">
                  <p className="leading-relaxed">
                    Answer at least one preference to see how this policy fits your
                    personal rules. A high fit score reflects alignment with your choices
                    and does not mean a policy is broadly privacy-protective.
                  </p>
                  <button
                    type="button"
                    onClick={onOpenPreferences}
                    className="mt-2.5 rounded bg-terracotta px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-terracotta-hover"
                  >
                    Set preferences
                  </button>
                </div>
              )}

              {fitScore.status === "computed" && (
                <p className="text-[11px] text-taupe">
                  Note: High preference fit reflects alignment with your answers—not
                  broad privacy safety.
                </p>
              )}

              {fitScore.factors.length > 0 && (
                <FitSummaryPills factors={fitScore.factors} />
              )}

              {fitScore.factors.length > 0 && (
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-taupe">
                      Fit breakdown ({fitScore.evaluated_dimensions.length} evaluated)
                    </h4>
                    {onOpenPreferences && fitScore.status !== "unanswered" && (
                      <button
                        type="button"
                        onClick={onOpenPreferences}
                        className="text-xs font-medium text-terracotta hover:text-terracotta-hover"
                      >
                        Edit preferences
                      </button>
                    )}
                  </div>
                  <ul className="space-y-2">
                    {fitScore.factors.map((factor) => (
                      <FactorRow
                        key={`fit-${factor.dimension}`}
                        factor={factor}
                        expanded={Boolean(expandedFit[factor.dimension])}
                        onToggle={() => toggleFitFactor(factor.dimension)}
                        onInspectFactor={onInspectFactor}
                      />
                    ))}
                  </ul>
                </div>
              )}
            </article>
          )}
        </div>
      )}
    </section>
  );
}

function ScoreBadge({
  score,
  status,
  emptyLabel,
}: {
  score: number | null;
  status: string;
  emptyLabel: string;
}) {
  if (status === "computed" && score !== null) {
    return (
      <div className="shrink-0 rounded-lg border border-borderWarm bg-blush/40 px-3.5 py-2 text-right">
        <span className="text-2xl font-semibold tabular-nums text-ink">{score}</span>
        <span className="text-xs text-taupe"> / 100</span>
      </div>
    );
  }
  return (
    <div className="shrink-0 rounded-lg border border-borderWarm bg-canvas px-3 py-1.5 text-xs font-medium text-taupe">
      {emptyLabel}
    </div>
  );
}

function FitSummaryPills({ factors }: { factors: ScoreFactor[] }) {
  const counts = {
    aligned: 0,
    partial_or_unclear: 0,
    conflict: 0,
    skipped: 0,
  };
  for (const f of factors) {
    if (f.alignment && f.alignment in counts) {
      counts[f.alignment as keyof typeof counts] += 1;
    }
  }
  return (
    <div className="flex flex-wrap gap-2 text-[11px]">
      <span className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-medium text-emerald-800">
        {counts.aligned} aligned
      </span>
      <span className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-medium text-amber-800">
        {counts.partial_or_unclear} partial / unclear
      </span>
      <span className="rounded border border-red-200 bg-red-50 px-2 py-0.5 font-medium text-red-800">
        {counts.conflict} conflict
      </span>
      <span className="rounded border border-borderWarm bg-canvas px-2 py-0.5 font-medium text-taupe">
        {counts.skipped} skipped
      </span>
    </div>
  );
}

interface FactorRowProps {
  factor: ScoreFactor;
  expanded: boolean;
  onToggle: () => void;
  onInspectFactor: (factor: ScoreFactor, evidence?: EvidenceReference) => void;
}

function FactorRow({
  factor,
  expanded,
  onToggle,
  onInspectFactor,
}: FactorRowProps) {
  const stanceDisplay = factor.practice_stance
    ? getPracticeStanceDisplay(factor.practice_stance)
    : null;
  const disclosureDisplay = factor.disclosure_status
    ? getDisclosureStatusDisplay(factor.disclosure_status)
    : null;
  const alignmentDisplay = factor.alignment
    ? getAlignmentDisplay(factor.alignment)
    : null;

  const isSkipped = factor.alignment === "skipped";

  return (
    <li className="rounded border border-borderWarm bg-canvas/60 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold text-ink">{factor.label}</span>
            {alignmentDisplay && (
              <span
                className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${alignmentDisplay.badgeClass}`}
              >
                {alignmentDisplay.label}
              </span>
            )}
            {stanceDisplay && (
              <span
                className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${stanceDisplay.badgeClass}`}
              >
                {stanceDisplay.label}
              </span>
            )}
          </div>
          <p className="text-xs leading-relaxed text-ink/85">{factor.explanation}</p>
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1">
          {!isSkipped && factor.max_points > 0 && (
            <span className="font-mono text-[11px] text-taupe">
              {factor.points_awarded.toFixed(1)} / {factor.max_points.toFixed(1)} pts
            </span>
          )}
          <button
            type="button"
            aria-expanded={expanded}
            onClick={onToggle}
            className="text-[11px] font-semibold text-terracotta hover:text-terracotta-hover"
          >
            {expanded ? "Hide details" : "Details & evidence"}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="mt-3 space-y-2 border-t border-borderWarm pt-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-taupe">
            {factor.category && (
              <span>Category: {formatCategoryLabel(factor.category)}</span>
            )}
            {disclosureDisplay && (
              <span>Clarity: {disclosureDisplay.label}</span>
            )}
          </div>

          {factor.evidence.length > 0 ? (
            <div className="space-y-2">
              {factor.evidence.map((ev, idx) => (
                <div
                  key={`${ev.start_offset}-${ev.end_offset}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-borderWarm bg-surface px-2.5 py-2"
                >
                  <span className="line-clamp-2 font-mono text-[11px] text-ink/90">
                    &ldquo;{ev.quote}&rdquo;
                  </span>
                  <button
                    type="button"
                    onClick={() => onInspectFactor(factor, ev)}
                    className="shrink-0 rounded border border-borderWarm bg-canvas px-2 py-1 text-[11px] font-medium text-terracotta hover:border-terracotta"
                  >
                    Inspect in document
                  </button>
                </div>
              ))}
            </div>
          ) : factor.finding_ids.length > 0 ? (
            <button
              type="button"
              onClick={() => onInspectFactor(factor)}
              className="rounded border border-borderWarm bg-surface px-2.5 py-1 text-[11px] font-medium text-terracotta hover:border-terracotta"
            >
              Jump to finding
            </button>
          ) : (
            <p className="text-[11px] italic text-taupe">
              Supporting policy quotation unavailable for this factor.
            </p>
          )}
        </div>
      )}
    </li>
  );
}
