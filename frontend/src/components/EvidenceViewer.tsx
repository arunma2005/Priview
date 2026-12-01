import { useEffect, useRef } from "react";
import type { EvidenceReference } from "../lib/api";

interface EvidenceViewerProps {
  plainText: string;
  selectedEvidence: EvidenceReference | null;
  onClearSelection?: () => void;
}

export function EvidenceViewer({
  plainText,
  selectedEvidence,
  onClearSelection,
}: EvidenceViewerProps) {
  const markRef = useRef<HTMLElement>(null);

  const hasValidSpan =
    selectedEvidence !== null &&
    selectedEvidence.start_offset >= 0 &&
    selectedEvidence.end_offset > selectedEvidence.start_offset &&
    selectedEvidence.end_offset <= plainText.length;

  useEffect(() => {
    if (hasValidSpan && markRef.current) {
      markRef.current.scrollIntoView?.({ block: "center", behavior: "smooth" });
    }
  }, [hasValidSpan, selectedEvidence?.start_offset, selectedEvidence?.end_offset]);

  return (
    <section
      aria-labelledby="evidence-viewer-heading"
      className="rounded-lg border border-borderWarm bg-surface"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderWarm px-4 py-3">
        <div>
          <h3 id="evidence-viewer-heading" className="text-sm font-semibold text-ink">
            Document Evidence
          </h3>
          {hasValidSpan && selectedEvidence ? (
            <p className="mt-0.5 text-xs text-taupe">
              {selectedEvidence.heading && (
                <span className="font-medium text-terracotta">
                  {selectedEvidence.heading}
                </span>
              )}
              {selectedEvidence.heading && (selectedEvidence.page != null || selectedEvidence.section_id)
                ? " · "
                : ""}
              {selectedEvidence.page != null && <span>p.{selectedEvidence.page} · </span>}
              {selectedEvidence.section_id && (
                <span className="font-mono">{selectedEvidence.section_id} · </span>
              )}
              <span className="font-mono">
                chars {selectedEvidence.start_offset}–{selectedEvidence.end_offset}
              </span>
            </p>
          ) : (
            <p className="mt-0.5 text-xs text-taupe">
              Select a quotation from any finding to highlight it in the extracted text.
            </p>
          )}
        </div>

        {hasValidSpan && onClearSelection && (
          <button
            type="button"
            onClick={onClearSelection}
            className="rounded border border-borderWarm bg-canvas px-2.5 py-1 text-xs font-medium text-taupe transition-colors hover:border-terracotta hover:text-terracotta"
          >
            Clear highlight
          </button>
        )}
      </div>

      <div
        data-testid="evidence-document-text"
        className="max-h-[34rem] overflow-y-auto whitespace-pre-wrap px-4 py-3 font-mono text-xs leading-relaxed text-ink/90"
      >
        {hasValidSpan && selectedEvidence ? (
          <>
            <span>{plainText.slice(0, selectedEvidence.start_offset)}</span>
            <mark
              ref={markRef}
              className="rounded bg-blush px-0.5 font-semibold text-ink ring-1 ring-terracotta/50"
            >
              {plainText.slice(selectedEvidence.start_offset, selectedEvidence.end_offset)}
            </mark>
            <span>{plainText.slice(selectedEvidence.end_offset)}</span>
          </>
        ) : (
          <span>{plainText}</span>
        )}
      </div>
    </section>
  );
}
