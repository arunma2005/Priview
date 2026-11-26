import { useState, useCallback } from "react";
import { Dropzone } from "../components/Dropzone";
import { ExtractionReview } from "../components/ExtractionReview";
import { Layout } from "../components/Layout";
import { ApiError, ExtractionResult, pasteDocument, uploadDocument } from "../lib/api";

type Step =
  | { kind: "submit" }
  | { kind: "loading"; label: string }
  | { kind: "review"; result: ExtractionResult; editedText: string }
  | { kind: "confirmed"; text: string; title: string | null }
  | { kind: "error"; message: string };

type InputMode = "upload" | "paste";

export function DocumentSubmitPage() {
  const [step, setStep] = useState<Step>({ kind: "submit" });
  const [mode, setMode] = useState<InputMode>("upload");
  const [titleValue, setTitleValue] = useState("");
  const [pasteValue, setPasteValue] = useState("");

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

  function handleConfirm(editedText: string, title: string | null) {
    setStep({ kind: "confirmed", text: editedText, title });
  }

  function reset() {
    setStep({ kind: "submit" });
    setTitleValue("");
    setPasteValue("");
  }

  return (
    <Layout onBrandClick={reset}>
      <div className="mx-auto max-w-2xl">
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

        {/* ---- Error ---- */}
        {step.kind === "error" && (
          <div className="space-y-4 rounded-lg border border-red-200 bg-red-50 p-6">
            <h2 className="text-base font-semibold text-red-800">Submission failed</h2>
            <p className="text-sm text-red-700">{step.message}</p>
            <button
              type="button"
              onClick={reset}
              className="rounded border border-red-300 bg-white px-4 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50"
            >
              ← Try again
            </button>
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
            onConfirm={() => handleConfirm(step.editedText, step.result.title ?? null)}
            onReset={reset}
          />
        )}

        {/* ---- Confirmed (placeholder for M2) ---- */}
        {step.kind === "confirmed" && (
          <div className="space-y-4 rounded-lg border border-borderWarm bg-surface p-8 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-blush">
              <svg
                aria-hidden
                className="h-6 w-6 text-terracotta"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                viewBox="0 0 24 24"
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="m4.5 12.75 6 6 9-13.5" />
              </svg>
            </div>
            <div>
              <h2 className="text-lg font-semibold text-ink">Extraction confirmed</h2>
              {step.title && (
                <p className="mt-1 text-sm font-medium text-terracotta">{step.title}</p>
              )}
              <p className="mt-1 text-sm text-taupe">
                {step.text.length.toLocaleString()} characters ready for analysis. Preference
                questions and analysis will be available in M2.
              </p>
            </div>
            <button
              type="button"
              onClick={reset}
              className="rounded border border-borderWarm bg-canvas px-4 py-1.5 text-sm font-medium text-taupe hover:border-terracotta hover:text-terracotta"
            >
              ← Analyse another document
            </button>
          </div>
        )}
      </div>
    </Layout>
  );
}
