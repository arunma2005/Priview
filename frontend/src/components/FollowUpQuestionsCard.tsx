import type { FollowUpQuestion, PreferenceLevel } from "../lib/api";
import {
  LEVEL_LABELS,
  PREFERENCE_DIMENSIONS_META,
  describePracticeContext,
} from "../lib/preferenceDefinitions";

interface FollowUpQuestionsCardProps {
  questions: FollowUpQuestion[];
  dismissedQuestionKeys: string[];
  disabled?: boolean;
  onAnswer: (question: FollowUpQuestion, level: PreferenceLevel) => void;
  onDismiss: (questionKey: string) => void;
}

export function FollowUpQuestionsCard({
  questions,
  dismissedQuestionKeys,
  disabled = false,
  onAnswer,
  onDismiss,
}: FollowUpQuestionsCardProps) {
  // Defensive deduplication + dismissed-key filtering; never invents new questions.
  const dismissedSet = new Set(dismissedQuestionKeys);
  const seenKeys = new Set<string>();
  const visibleQuestions: FollowUpQuestion[] = [];

  for (const q of questions) {
    if (dismissedSet.has(q.question_key) || seenKeys.has(q.question_key)) {
      continue;
    }
    seenKeys.add(q.question_key);
    visibleQuestions.push(q);
  }

  if (visibleQuestions.length === 0) {
    return null;
  }

  return (
    <section
      aria-labelledby="followup-questions-heading"
      className="space-y-3 rounded-lg border border-borderWarm bg-blush/25 p-5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
            Clarifications Needed ({visibleQuestions.length})
          </p>
          <h2
            id="followup-questions-heading"
            className="mt-0.5 text-base font-semibold text-ink"
          >
            Answer only what this policy newly raises
          </h2>
        </div>
        <p className="text-xs text-taupe">
          Dismissing or choosing &ldquo;Unsure&rdquo; is never treated as consent.
        </p>
      </div>

      <ul className="space-y-3">
        {visibleQuestions.map((question) => {
          const dimTitle =
            PREFERENCE_DIMENSIONS_META.find((d) => d.dimension === question.dimension)
              ?.title ?? question.dimension;
          const options: PreferenceLevel[] =
            question.options.length > 0
              ? question.options
              : ["strict", "balanced", "relaxed", "unsure"];

          return (
            <li
              key={question.question_key}
              className="rounded-lg border border-borderWarm bg-surface p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-terracotta">
                    {dimTitle}
                  </span>
                  <span className="rounded border border-borderWarm bg-canvas px-2 py-0.5 text-[11px] font-medium text-taupe">
                    {question.scope === "contextual"
                      ? `Contextual · ${describePracticeContext(question.suggested_context)}`
                      : "General preference"}
                  </span>
                </div>

                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onDismiss(question.question_key)}
                  className="text-xs font-medium text-taupe underline-offset-2 hover:text-ink hover:underline disabled:opacity-50"
                >
                  Dismiss
                </button>
              </div>

              <p className="mt-2 text-sm font-medium text-ink">{question.prompt}</p>
              <p className="mt-1 text-xs leading-relaxed text-taupe">{question.reason}</p>

              <div className="mt-3 flex flex-wrap gap-2">
                {options.map((lvl) => (
                  <button
                    key={lvl}
                    type="button"
                    disabled={disabled}
                    onClick={() => onAnswer(question, lvl)}
                    className="rounded border border-borderWarm bg-canvas px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-terracotta hover:bg-blush/40 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {LEVEL_LABELS[lvl]}
                  </button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
