import { useState, useCallback, useEffect, useRef } from "react";
import { Dropzone } from "../components/Dropzone";
import { ExtractionReview } from "../components/ExtractionReview";
import { Layout } from "../components/Layout";
import { PreferenceProfilePanel } from "../components/PreferenceProfilePanel";
import {
  AnalysisResult,
  ApiError,
  ExtractionResult,
  FollowUpQuestion,
  PreferenceLevel,
  PreferenceProfile,
  ScoreAnalysisResponse,
  analyzeExtraction,
  analyzePastedText,
  pasteDocument,
  scorePolicyAnalysis,
  uploadDocument,
} from "../lib/api";
import {
  CORE_DIMENSION_META,
  countAnsweredCoreDimensions,
  dismissFollowUpQuestion,
  upsertClarificationAnswer,
} from "../lib/preferenceDefinitions";
import {
  clearPreferenceProfile,
  createEmptyPreferenceProfile,
  loadPreferenceProfile,
  savePreferenceProfile,
} from "../lib/preferencesStorage";
import { AnalysisResultsView } from "./AnalysisResultsView";

type ReviewSnapshot = {
  result: ExtractionResult;
  editedText: string;
};

type Step =
  | { kind: "submit" }
  | { kind: "loading"; label: string }
  | { kind: "review"; result: ExtractionResult; editedText: string }
  | { kind: "analyzing"; result: ExtractionResult; editedText: string }
  | {
      kind: "results";
      extraction: ExtractionResult;
      analysis: AnalysisResult;
      reviewSnapshot: ReviewSnapshot;
      scoring: ScoreAnalysisResponse | null;
      recalculatingScore: boolean;
      scoringError: string | null;
    }
  | { kind: "error"; message: string; reviewSnapshot?: ReviewSnapshot };

type InputMode = "upload" | "paste";

export function DocumentSubmitPage() {
  const [step, setStep] = useState<Step>({ kind: "submit" });
  const [mode, setMode] = useState<InputMode>("upload");
  const [titleValue, setTitleValue] = useState("");
  const [pasteValue, setPasteValue] = useState("");
  const [preferenceProfile, setPreferenceProfile] = useState<PreferenceProfile | null>(
    () => loadPreferenceProfile(),
  );
  const [showPreAnalysisPreferences, setShowPreAnalysisPreferences] = useState(false);

  const preferenceProfileRef = useRef<PreferenceProfile | null>(preferenceProfile);
  preferenceProfileRef.current = preferenceProfile;

  const analysisAbortRef = useRef<AbortController | null>(null);
  const scoringAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      analysisAbortRef.current?.abort();
      scoringAbortRef.current?.abort();
    };
  }, []);

  const handleFile = useCallback(
    async (file: File) => {
      setStep({ kind: "loading", label: `Extracting "${file.name}"…` });
      try {
        const resp = await uploadDocument(file, titleValue);
        setStep({
          kind: "review",
          result: resp.extraction,
          editedText: resp.extraction.plain_text,
        });
      } catch (err) {
        const message =
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : "Upload failed. Please try again.";
        setStep({ kind: "error", message });
      }
    },
    [titleValue],
  );

  const handlePaste = useCallback(async () => {
    if (!pasteValue.trim()) return;
    setStep({ kind: "loading", label: "Processing pasted text…" });
    try {
      const resp = await pasteDocument(pasteValue, titleValue);
      setStep({
        kind: "review",
        result: resp.extraction,
        editedText: resp.extraction.plain_text,
      });
    } catch (err) {
      const message =
        err instanceof ApiError ? err.message : "Failed to process text. Please try again.";
      setStep({ kind: "error", message });
    }
  }, [pasteValue, titleValue]);

  const recalculateScore = useCallback(
    async (
      extraction: ExtractionResult,
      analysis: AnalysisResult,
      profileForScoring: PreferenceProfile | null,
    ) => {
      scoringAbortRef.current?.abort();
      const controller = new AbortController();
      scoringAbortRef.current = controller;

      setStep((prev) =>
        prev.kind === "results"
          ? { ...prev, recalculatingScore: true, scoringError: null }
          : prev,
      );

      try {
        const scoringResp = await scorePolicyAnalysis(
          {
            analysis,
            source_text: extraction.plain_text,
            extraction_quality_ok: extraction.quality_ok,
            preference_profile:
              profileForScoring ?? createEmptyPreferenceProfile(),
            sections: extraction.sections,
          },
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setStep((prev) =>
          prev.kind === "results"
            ? {
                ...prev,
                scoring: scoringResp,
                recalculatingScore: false,
                scoringError: null,
              }
            : prev,
        );
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        const message =
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : "Failed to recalculate scores.";
        setStep((prev) =>
          prev.kind === "results"
            ? { ...prev, recalculatingScore: false, scoringError: message }
            : prev,
        );
      } finally {
        if (scoringAbortRef.current === controller) {
          scoringAbortRef.current = null;
        }
      }
    },
    [],
  );

  const runAnalysis = useCallback(async (result: ExtractionResult, editedText: string) => {
    analysisAbortRef.current?.abort();
    scoringAbortRef.current?.abort();
    const controller = new AbortController();
    analysisAbortRef.current = controller;

    const reviewSnapshot: ReviewSnapshot = { result, editedText };
    setShowPreAnalysisPreferences(false);
    setStep({ kind: "analyzing", result, editedText });

    try {
      const wasEdited = editedText !== result.plain_text;
      const resp = wasEdited
        ? await analyzePastedText(editedText, result.title ?? null, controller.signal)
        : await analyzeExtraction(result, controller.signal);

      if (controller.signal.aborted) return;

      // Score deterministically using the latest saved profile (or empty profile) without another Gemini call.
      const latestProfile = loadPreferenceProfile() ?? preferenceProfileRef.current;
      let scoringResp: ScoreAnalysisResponse | null = null;
      let scoringError: string | null = null;
      try {
        scoringResp = await scorePolicyAnalysis(
          {
            analysis: resp.analysis,
            source_text: resp.extraction.plain_text,
            extraction_quality_ok: resp.extraction.quality_ok,
            preference_profile: latestProfile ?? createEmptyPreferenceProfile(),
            sections: resp.extraction.sections,
          },
          controller.signal,
        );
      } catch (scoreErr) {
        if (scoreErr instanceof DOMException && scoreErr.name === "AbortError") {
          return;
        }
        scoringError =
          scoreErr instanceof ApiError
            ? scoreErr.message
            : scoreErr instanceof Error
              ? scoreErr.message
              : "Failed to calculate policy scores.";
      }

      if (controller.signal.aborted) return;

      setStep({
        kind: "results",
        extraction: resp.extraction,
        analysis: resp.analysis,
        reviewSnapshot,
        scoring: scoringResp,
        recalculatingScore: false,
        scoringError,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      const message =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Policy analysis failed. Please try again.";
      setStep({ kind: "error", message, reviewSnapshot });
    } finally {
      if (analysisAbortRef.current === controller) {
        analysisAbortRef.current = null;
      }
    }
  }, []);

  function handleProfileChange(next: PreferenceProfile) {
    savePreferenceProfile(next);
    setPreferenceProfile(next);
    if (step.kind === "results") {
      void recalculateScore(step.extraction, step.analysis, next);
    }
  }

  function handleClearPreferences() {
    clearPreferenceProfile();
    setPreferenceProfile(null);
    if (step.kind === "results") {
      void recalculateScore(step.extraction, step.analysis, null);
    }
  }

  function handleAnswerFollowUp(question: FollowUpQuestion, level: PreferenceLevel) {
    const next = upsertClarificationAnswer(preferenceProfileRef.current, question, level);
    savePreferenceProfile(next);
    setPreferenceProfile(next);
    if (step.kind === "results") {
      void recalculateScore(step.extraction, step.analysis, next);
    }
  }

  function handleDismissFollowUp(questionKey: string) {
    const next = dismissFollowUpQuestion(preferenceProfileRef.current, questionKey);
    savePreferenceProfile(next);
    setPreferenceProfile(next);
    if (step.kind === "results") {
      void recalculateScore(step.extraction, step.analysis, next);
    }
  }

  function handleCancelAnalysis(result: ExtractionResult, editedText: string) {
    analysisAbortRef.current?.abort();
    analysisAbortRef.current = null;
    setStep({ kind: "review", result, editedText });
  }

  function returnToReview(snapshot: ReviewSnapshot) {
    scoringAbortRef.current?.abort();
    setStep({
      kind: "review",
      result: snapshot.result,
      editedText: snapshot.editedText,
    });
  }

  function reset() {
    analysisAbortRef.current?.abort();
    scoringAbortRef.current?.abort();
    analysisAbortRef.current = null;
    scoringAbortRef.current = null;
    setStep({ kind: "submit" });
    setTitleValue("");
    setPasteValue("");
  }

  const answeredCoreCount = preferenceProfile
    ? countAnsweredCoreDimensions(preferenceProfile)
    : 0;

  const containerWidthClass =
    step.kind === "results" ? "mx-auto max-w-5xl" : "mx-auto max-w-2xl";

  const headerPrefAction =
    step.kind === "submit" || step.kind === "review" ? (
      <button
        type="button"
        aria-expanded={showPreAnalysisPreferences}
        onClick={() => setShowPreAnalysisPreferences((v) => !v)}
        className="rounded border border-borderWarm bg-canvas px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-terracotta hover:text-terracotta"
      >
        Privacy preferences ({answeredCoreCount}/{CORE_DIMENSION_META.length})
      </button>
    ) : null;

  return (
    <Layout onBrandClick={reset} headerAction={headerPrefAction}>
      <div className={containerWidthClass}>
        {showPreAnalysisPreferences &&
          (step.kind === "submit" || step.kind === "review") && (
            <div className="mb-8">
              <PreferenceProfilePanel
                profile={preferenceProfile}
                onChange={handleProfileChange}
                onClear={handleClearPreferences}
                onClose={() => setShowPreAnalysisPreferences(false)}
                closeLabel="Done"
              />
            </div>
          )}
        {/* ---- Submit form ---- */}
        {step.kind === "submit" && (
          <section aria-labelledby="submit-heading" className="space-y-6">
            <div>
              <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
                Step 1 of 3
              </p>
              <h1 id="submit-heading" className="mt-2 text-2xl font-semibold text-ink">
                Submit your policy document
              </h1>
              <p className="mt-2 text-sm text-taupe">
                Upload a PDF, DOCX or TXT file, or paste the policy text directly. No account
                required.
              </p>
            </div>

            {/* Optional document/service title */}
            <div>
              <label
                htmlFor="document-title"
                className="block text-xs font-semibold uppercase tracking-wider text-taupe"
              >
                Document or service name (optional)
              </label>
              <input
                id="document-title"
                type="text"
                maxLength={200}
                placeholder="e.g., Acme Cloud Privacy Policy"
                value={titleValue}
                onChange={(e) => setTitleValue(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-borderWarm bg-surface px-3 py-2 text-sm text-ink placeholder:text-taupe/60 focus:border-terracotta focus:outline-none focus:ring-1 focus:ring-terracotta"
              />
            </div>

            {/* Mode tabs */}
            <div
              role="tablist"
              className="flex rounded-lg border border-borderWarm bg-surface p-1"
            >
              {(["upload", "paste"] as InputMode[]).map((m) => (
                <button
                  key={m}
                  role="tab"
                  aria-selected={mode === m}
                  onClick={() => setMode(m)}
                  className={[
                    "flex-1 rounded-md px-4 py-2 text-sm font-medium transition-colors",
                    mode === m
                      ? "bg-terracotta text-white shadow-sm"
                      : "text-taupe hover:text-ink",
                  ].join(" ")}
                >
                  {m === "upload" ? "Upload file" : "Paste text"}
                </button>
              ))}
            </div>

            {mode === "upload" && <Dropzone onFile={handleFile} />}

            {mode === "paste" && (
              <div className="space-y-3">
                <label htmlFor="paste-input" className="sr-only">
                  Paste policy text
                </label>
                <textarea
                  id="paste-input"
                  rows={16}
                  placeholder="Paste your privacy policy or terms of service here…"
                  className="w-full rounded-lg border border-borderWarm bg-surface px-3 py-2.5 text-sm text-ink font-mono leading-relaxed placeholder:text-taupe/60 focus:border-terracotta focus:outline-none focus:ring-1 focus:ring-terracotta"
                  value={pasteValue}
                  onChange={(e) => setPasteValue(e.target.value)}
                  spellCheck={false}
                />
                <div className="flex items-center justify-between gap-3">
                  <span className="text-xs text-taupe">
                    {pasteValue.length.toLocaleString()} / 500,000 characters
                  </span>
                  <button
                    type="button"
                    disabled={!pasteValue.trim()}
                    onClick={handlePaste}
                    className="rounded bg-terracotta px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-terracotta-hover disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Extract text →
                  </button>
                </div>
              </div>
            )}
          </section>
        )}

        {/* ---- Loading ---- */}
        {step.kind === "loading" && (
          <div className="flex flex-col items-center gap-4 py-20 text-center">
            <div
              aria-label="Loading"
              className="h-9 w-9 animate-spin rounded-full border-4 border-blush border-t-terracotta"
            />
            <p className="text-sm font-medium text-ink">{step.label}</p>
            <p className="text-xs text-taupe">
              Extracting text, detecting sections and checking quality…
            </p>
          </div>
        )}

        {/* ---- Analyzing ---- */}
        {step.kind === "analyzing" && (
          <div className="flex flex-col items-center gap-4 py-20 text-center">
            <div
              aria-label="Analysing policy"
              className="h-9 w-9 animate-spin rounded-full border-4 border-blush border-t-terracotta"
            />
            <p className="text-sm font-medium text-ink">
              Analysing policy against verified source text…
            </p>
            <p className="max-w-md text-xs text-taupe">
              Extracting findings and verifying verbatim quotations against the document. This
              can take up to a minute for longer policies.
            </p>
            <button
              type="button"
              onClick={() => handleCancelAnalysis(step.result, step.editedText)}
              className="mt-2 rounded border border-borderWarm bg-surface px-4 py-1.5 text-xs font-medium text-taupe transition-colors hover:border-terracotta hover:text-terracotta"
            >
              Cancel &amp; return to review
            </button>
          </div>
        )}

        {/* ---- Error ---- */}
        {step.kind === "error" && (
          <div className="space-y-4 rounded-lg border border-red-200 bg-red-50 p-6">
            <h2 className="text-base font-semibold text-red-800">
              {step.reviewSnapshot ? "Analysis failed" : "Submission failed"}
            </h2>
            <p className="text-sm text-red-700">{step.message}</p>
            {step.reviewSnapshot ? (
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  onClick={() =>
                    runAnalysis(step.reviewSnapshot!.result, step.reviewSnapshot!.editedText)
                  }
                  className="rounded bg-terracotta px-4 py-1.5 text-sm font-semibold text-white transition-colors hover:bg-terracotta-hover"
                >
                  Retry analysis
                </button>
                <button
                  type="button"
                  onClick={() => returnToReview(step.reviewSnapshot!)}
                  className="rounded border border-red-300 bg-white px-4 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50"
                >
                  ← Back to extraction review
                </button>
                <button
                  type="button"
                  onClick={reset}
                  className="rounded border border-borderWarm bg-white px-4 py-1.5 text-sm font-medium text-taupe hover:border-terracotta hover:text-terracotta"
                >
                  Start over
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={reset}
                className="rounded border border-red-300 bg-white px-4 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50"
              >
                ← Try again
              </button>
            )}
          </div>
        )}

        {/* ---- Extraction Review ---- */}
        {step.kind === "review" && (
          <ExtractionReview
            result={step.result}
            editedText={step.editedText}
            onEditedTextChange={(v) =>
              setStep((prev) =>
                prev.kind === "review" ? { ...prev, editedText: v } : prev,
              )
            }
            onConfirm={() => runAnalysis(step.result, step.editedText)}
            onReset={reset}
          />
        )}

        {/* ---- Analysis Results ---- */}
        {step.kind === "results" && (
          <AnalysisResultsView
            extraction={step.extraction}
            analysis={step.analysis}
            scoring={step.scoring}
            recalculatingScore={step.recalculatingScore}
            scoringError={step.scoringError}
            preferenceProfile={preferenceProfile}
            onPreferenceProfileChange={handleProfileChange}
            onClearPreferences={handleClearPreferences}
            onAnswerFollowUp={handleAnswerFollowUp}
            onDismissFollowUp={handleDismissFollowUp}
            onRetryScoring={() =>
              void recalculateScore(
                step.extraction,
                step.analysis,
                preferenceProfileRef.current,
              )
            }
            onBackToReview={() => returnToReview(step.reviewSnapshot)}
            onStartOver={reset}
          />
        )}
      </div>
    </Layout>
  );
}
