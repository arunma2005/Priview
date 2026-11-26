import { ExtractionResult } from "../lib/api";
import { WarningBadge } from "./WarningBadge";

interface ExtractionReviewProps {
  result: ExtractionResult;
  editedText: string;
  onEditedTextChange: (v: string) => void;
  onConfirm: () => void;
  onReset: () => void;
}

const SOURCE_LABEL: Record<string, string> = {
  pdf: "PDF",
  docx: "DOCX",
  txt: "Plain text",
  paste: "Pasted text",
  unknown: "Unknown",
};

export function ExtractionReview({
  result,
  editedText,
  onEditedTextChange,
  onConfirm,
  onReset,
}: ExtractionReviewProps) {
  const hasErrors = result.warnings.some((w) => w.severity === "error");
  const hasWarnings = result.warnings.some((w) => w.severity === "warning");

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-ink">Extraction Review</h2>
          {result.title && (
            <p className="mt-1 text-sm font-medium text-terracotta">{result.title}</p>
          )}
          <p className="mt-1 text-sm text-taupe">
            Inspect the extracted text below before confirming. You may edit it
            directly—edits are reflected in the analysis.
          </p>
        </div>
        <button
          type="button"
          onClick={onReset}
          className="rounded border border-borderWarm bg-surface px-3 py-1.5 text-sm font-medium text-taupe transition-colors hover:border-terracotta hover:text-terracotta"
        >
          ← Start over
        </button>
      </div>

      {/* Quality metrics */}
      <div className="grid grid-cols-2 gap-3 rounded-lg border border-borderWarm bg-surface p-4 sm:grid-cols-4">
        <Metric label="Source" value={SOURCE_LABEL[result.source_type] ?? result.source_type} />
        <Metric label="Characters" value={result.total_chars.toLocaleString()} />
        {result.total_pages != null && (
          <Metric label="Pages" value={String(result.total_pages)} />
        )}
        <Metric label="Sections" value={String(result.sections.length)} />
        <Metric
          label="Quality"
          value={result.quality_ok ? "OK" : hasErrors ? "Poor" : "Partial"}
          valueClass={
            result.quality_ok
              ? "text-green-700"
              : hasErrors
                ? "text-red-700"
                : "text-amber-700"
          }
        />
      </div>

      {/* Warnings */}
      {result.warnings.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-taupe">
            Extraction notices
          </h3>
          {result.warnings.map((w, i) => (
            <WarningBadge key={i} warning={w} />
          ))}
        </div>
      )}

      {/* Sections panel */}
      {result.sections.length > 0 && (
        <details className="rounded-lg border border-borderWarm">
          <summary className="cursor-pointer select-none rounded-lg bg-surface px-4 py-3 text-sm font-medium text-ink hover:bg-blush/30">
            Detected sections ({result.sections.length})
          </summary>
          <ul className="divide-y divide-borderWarm px-4 pb-2 pt-1">
            {result.sections.map((s) => (
              <li key={s.section_id} className="py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-terracotta">
                    {s.heading ?? "§ (no heading)"}
                  </span>
                  {s.page != null && (
                    <span className="text-xs text-taupe">p.{s.page}</span>
                  )}
                  <span className="text-[11px] font-mono text-taupe/80">
                    {s.section_id} · chars {s.start_offset}–{s.end_offset}
                  </span>
                </div>
                <p className="mt-0.5 line-clamp-2 text-xs text-ink/70">{s.text}</p>
              </li>
            ))}
          </ul>
        </details>
      )}

      {/* Editable full text */}
      <div>
        <label htmlFor="extracted-text" className="block text-xs font-semibold uppercase tracking-wider text-taupe">
          Full extracted text
        </label>
        <textarea
          id="extracted-text"
          rows={18}
          className="mt-1.5 w-full rounded-lg border border-borderWarm bg-surface px-3 py-2.5 text-sm text-ink font-mono leading-relaxed focus:border-terracotta focus:outline-none focus:ring-1 focus:ring-terracotta disabled:cursor-not-allowed disabled:opacity-60"
          value={editedText}
          onChange={(e) => onEditedTextChange(e.target.value)}
          disabled={hasErrors && result.total_chars === 0}
          spellCheck={false}
        />
        <p className="mt-1 text-xs text-taupe">
          {editedText.length.toLocaleString()} characters · edits are local and not stored yet
        </p>
      </div>

      {/* Action row */}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onConfirm}
          disabled={!editedText.trim() || (hasErrors && result.total_chars === 0)}
          className="rounded bg-terracotta px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-terracotta-hover disabled:cursor-not-allowed disabled:opacity-50"
        >
          Confirm extraction →
        </button>
        {hasErrors && (
          <p className="text-xs text-red-700">
            Extraction failed or produced no text. Please try a different file or paste the text
            directly.
          </p>
        )}
        {!hasErrors && hasWarnings && (
          <p className="text-xs text-amber-700">
            Review warnings above before confirming.
          </p>
        )}
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  valueClass,
}: {
  label: string;
  value: string;
  valueClass?: string;
}) {
  return (
    <div>
      <dt className="text-xs text-taupe">{label}</dt>
      <dd className={`mt-0.5 text-sm font-semibold ${valueClass ?? "text-ink"}`}>{value}</dd>
    </div>
  );
}
