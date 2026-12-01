import { useState } from "react";
import { EvidenceViewer } from "../components/EvidenceViewer";
import { formatCategoryLabel, getDisclosureStatusDisplay } from "../lib/analysisLabels";
import type {
  AnalysisResult,
  EvidenceReference,
  ExtractionResult,
  PolicyFinding,
} from "../lib/api";

interface AnalysisResultsViewProps {
  extraction: ExtractionResult;
  analysis: AnalysisResult;
  onBackToReview: () => void;
  onStartOver: () => void;
}

const SOURCE_LABEL: Record<string, string> = {
  pdf: "PDF",
  docx: "DOCX",
  txt: "Plain text",
  paste: "Pasted text",
  unknown: "Unknown",
};

function isSameEvidence(a: EvidenceReference | null, b: EvidenceReference): boolean {
  return (
    a !== null &&
    a.start_offset === b.start_offset &&
    a.end_offset === b.end_offset &&
    a.quote === b.quote
  );
}

export function AnalysisResultsView({
  extraction,
  analysis,
  onBackToReview,
  onStartOver,
}: AnalysisResultsViewProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceReference | null>(null);

  const documentTitle = analysis.document_title ?? extraction.title ?? "Untitled Policy";
  const findingCount = analysis.findings.length;

  function toggleFinding(findingId: string) {
    setExpandedIds((prev) => ({ ...prev, [findingId]: !prev[findingId] }));
  }

  return (
    <div className="space-y-8">
      {/* A. Results header */}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-borderWarm pb-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-terracotta">
            Step 3 of 3 · Policy Analysis
          </p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink">
            {documentTitle}
          </h1>
          <dl className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-taupe">
            <div>
              <dt className="inline">Source: </dt>
              <dd className="inline font-medium text-ink">
                {SOURCE_LABEL[extraction.source_type] ?? extraction.source_type}
              </dd>
            </div>
            <div>
              <dt className="inline">Characters: </dt>
              <dd className="inline font-medium text-ink">
                {extraction.total_chars.toLocaleString()}
              </dd>
            </div>
            {extraction.total_pages != null && (
              <div>
                <dt className="inline">Pages: </dt>
                <dd className="inline font-medium text-ink">{extraction.total_pages}</dd>
              </div>
            )}
            <div>
              <dt className="inline">Sections: </dt>
              <dd className="inline font-medium text-ink">{extraction.sections.length}</dd>
            </div>
          </dl>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={onBackToReview}
            className="rounded border border-borderWarm bg-surface px-3.5 py-1.5 text-sm font-medium text-ink transition-colors hover:border-terracotta hover:text-terracotta"
          >
            ← Back to extraction review
          </button>
          <button
            type="button"
            onClick={onStartOver}
            className="rounded border border-borderWarm bg-canvas px-3.5 py-1.5 text-sm font-medium text-taupe transition-colors hover:border-terracotta hover:text-terracotta"
          >
            Analyse another document
          </button>
        </div>
      </header>

      {/* F. Warnings */}
      {analysis.warnings.length > 0 && (
        <section
          aria-labelledby="analysis-warnings-heading"
          className="space-y-2 rounded-lg border border-amber-200 bg-amber-50/70 p-4"
        >
          <h2
            id="analysis-warnings-heading"
            className="text-xs font-semibold uppercase tracking-wider text-amber-900"
          >
            Analysis warnings ({analysis.warnings.length})
          </h2>
          <ul className="space-y-1.5 text-sm text-amber-900">
            {analysis.warnings.map((warning, index) => (
              <li key={index} className="leading-relaxed">
                • {warning}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* B. Analysis summary */}
      <section
        aria-labelledby="analysis-summary-heading"
        className="rounded-lg border border-borderWarm bg-blush/35 p-6"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2
            id="analysis-summary-heading"
            className="text-xs font-semibold uppercase tracking-wider text-taupe"
          >
            Policy Summary
          </h2>
          <p className="text-xs font-medium text-ink">
            {findingCount} {findingCount === 1 ? "verified finding" : "verified findings"}
            {analysis.missing_disclosures.length > 0 && (
              <span className="text-taupe">
                {" "}
                · {analysis.missing_disclosures.length} missing{" "}
                {analysis.missing_disclosures.length === 1 ? "disclosure" : "disclosures"}
              </span>
            )}
          </p>
        </div>
        <p className="mt-2.5 text-sm leading-relaxed text-ink">{analysis.summary}</p>
      </section>

      {/* Main findings + evidence workspace */}
      <div className="grid gap-6 lg:grid-cols-12 lg:items-start">
        <div className="space-y-8 lg:col-span-7">
          {/* C. Privacy findings / G. Empty state */}
          <section aria-labelledby="findings-heading" className="space-y-4">
            <h2 id="findings-heading" className="text-lg font-semibold text-ink">
              Verified Findings
            </h2>

            {findingCount === 0 ? (
              <div className="space-y-3 rounded-lg border border-borderWarm bg-surface p-6">
                <h3 className="text-base font-semibold text-ink">
                  No verified findings available
                </h3>
                <p className="text-sm leading-relaxed text-taupe">
                  No privacy policy claims could be corroborated against exact quotations in
                  the extracted text. Review any warnings above, inspect the extracted text,
                  or submit a clearer policy document.
                </p>
                <div className="flex flex-wrap gap-2.5 pt-1">
                  <button
                    type="button"
                    onClick={onBackToReview}
                    className="rounded border border-borderWarm bg-canvas px-3.5 py-1.5 text-xs font-medium text-ink hover:border-terracotta hover:text-terracotta"
                  >
                    Return to extraction review
                  </button>
                  <button
                    type="button"
                    onClick={onStartOver}
                    className="rounded border border-borderWarm bg-surface px-3.5 py-1.5 text-xs font-medium text-taupe hover:border-terracotta hover:text-terracotta"
                  >
                    Try another document
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                {analysis.findings.map((finding) => (
                  <FindingCard
                    key={finding.finding_id}
                    finding={finding}
                    expanded={Boolean(expandedIds[finding.finding_id])}
                    selectedEvidence={selectedEvidence}
                    onToggle={() => toggleFinding(finding.finding_id)}
                    onSelectEvidence={setSelectedEvidence}
                  />
                ))}
              </div>
            )}
          </section>

          {/* E. Missing disclosures */}
          <section aria-labelledby="missing-disclosures-heading" className="space-y-3">
            <h2
              id="missing-disclosures-heading"
              className="text-lg font-semibold text-ink"
            >
              Missing Disclosures
            </h2>

            {analysis.missing_disclosures.length === 0 ? (
              <p className="rounded-lg border border-borderWarm bg-surface px-4 py-3 text-sm text-taupe">
                No missing disclosures were flagged for this document.
              </p>
            ) : (
              <ul className="space-y-3">
                {analysis.missing_disclosures.map((item, idx) => {
                  const statusDisplay = getDisclosureStatusDisplay(item.status);
                  return (
                    <li
                      key={`${item.category}-${item.topic}-${idx}`}
                      className="rounded-lg border border-borderWarm bg-surface p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold uppercase tracking-wider text-taupe">
                          {formatCategoryLabel(item.category)}
                        </span>
                        <span
                          className={`rounded border px-2 py-0.5 text-xs font-medium ${statusDisplay.badgeClass}`}
                        >
                          {statusDisplay.label}
                        </span>
                      </div>
                      <h3 className="mt-1.5 text-sm font-semibold text-ink">{item.topic}</h3>
                      <p className="mt-1 text-sm leading-relaxed text-ink/85">
                        {item.description}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>

        {/* D. Evidence viewer */}
        <div className="lg:col-span-5 lg:sticky lg:top-6">
          <EvidenceViewer
            plainText={extraction.plain_text}
            selectedEvidence={selectedEvidence}
            onClearSelection={() => setSelectedEvidence(null)}
          />
        </div>
      </div>
    </div>
  );
}

interface FindingCardProps {
  finding: PolicyFinding;
  expanded: boolean;
  selectedEvidence: EvidenceReference | null;
  onToggle: () => void;
  onSelectEvidence: (evidence: EvidenceReference) => void;
}

function FindingCard({
  finding,
  expanded,
  selectedEvidence,
  onToggle,
  onSelectEvidence,
}: FindingCardProps) {
  const statusDisplay = getDisclosureStatusDisplay(finding.disclosure_status);
  const evidenceCount = finding.evidence.length;

  return (
    <article className="rounded-lg border border-borderWarm bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-terracotta">
          {formatCategoryLabel(finding.category)}
        </span>
        <span
          className={`rounded border px-2 py-0.5 text-xs font-medium ${statusDisplay.badgeClass}`}
        >
          {statusDisplay.label}
        </span>
      </div>

      <h3 className="mt-2 text-base font-semibold text-ink">{finding.title}</h3>
      <p className="mt-1.5 text-sm leading-relaxed text-ink/90">{finding.summary}</p>

      {finding.uncertainty_note && (
        <div className="mt-3 rounded border border-borderWarm bg-canvas px-3 py-2 text-xs leading-relaxed text-ink/85">
          <span className="font-semibold text-taupe">Clarity note: </span>
          {finding.uncertainty_note}
        </div>
      )}

      <div className="mt-4 border-t border-borderWarm pt-3">
        <button
          type="button"
          aria-expanded={expanded}
          onClick={onToggle}
          className="text-xs font-semibold text-terracotta transition-colors hover:text-terracotta-hover"
        >
          {expanded
            ? `Hide supporting evidence (${evidenceCount})`
            : `Inspect supporting evidence (${evidenceCount})`}
        </button>

        {expanded && (
          <ul className="mt-3 space-y-2.5">
            {finding.evidence.map((ev, index) => {
              const active = isSameEvidence(selectedEvidence, ev);
              return (
                <li
                  key={`${ev.start_offset}-${ev.end_offset}-${index}`}
                  className={[
                    "rounded border p-3 transition-colors",
                    active
                      ? "border-terracotta bg-blush/35"
                      : "border-borderWarm bg-canvas/70",
                  ].join(" ")}
                >
                  <blockquote className="font-mono text-xs leading-relaxed text-ink">
                    &ldquo;{ev.quote}&rdquo;
                  </blockquote>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-taupe">
                      {ev.heading && (
                        <span className="font-medium text-ink/80">{ev.heading}</span>
                      )}
                      {ev.page != null && <span>p.{ev.page}</span>}
                      {ev.section_id && <span className="font-mono">{ev.section_id}</span>}
                      <span className="font-mono">
                        chars {ev.start_offset}–{ev.end_offset}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => onSelectEvidence(ev)}
                      className={[
                        "rounded border px-2.5 py-1 text-xs font-medium transition-colors",
                        active
                          ? "border-terracotta bg-terracotta text-white"
                          : "border-borderWarm bg-surface text-terracotta hover:border-terracotta",
                      ].join(" ")}
                    >
                      {active ? "Highlighted in document" : "View in document"}
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </article>
  );
}
