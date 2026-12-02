import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AnalysisResultsView } from "../features/AnalysisResultsView";
import {
  PREFERENCE_SCHEMA_VERSION,
  type AnalysisResult,
  type ExtractionResult,
  type ScoreAnalysisResponse,
} from "../lib/api";

const SAMPLE_PLAIN_TEXT =
  "1. Data Collection\n\nWe collect your email address at signup.\n\n" +
  "2. Data Retention\n\nWe retain data as long as necessary.";

const Q1 = "We collect your email address at signup.";
const Q1_START = SAMPLE_PLAIN_TEXT.indexOf(Q1);
const Q2 = "We retain data as long as necessary.";
const Q2_START = SAMPLE_PLAIN_TEXT.indexOf(Q2);

const SAMPLE_EXTRACTION: ExtractionResult = {
  title: "ClearCart Privacy Policy",
  source_type: "pdf",
  total_chars: SAMPLE_PLAIN_TEXT.length,
  total_pages: 2,
  sections: [
    {
      section_id: "sec-0001",
      heading: "1. Data Collection",
      page: 1,
      start_offset: 0,
      end_offset: Q1_START + Q1.length,
      text: Q1,
    },
    {
      section_id: "sec-0002",
      heading: "2. Data Retention",
      page: 2,
      start_offset: SAMPLE_PLAIN_TEXT.indexOf("2. Data Retention"),
      end_offset: SAMPLE_PLAIN_TEXT.length,
      text: Q2,
    },
  ],
  plain_text: SAMPLE_PLAIN_TEXT,
  warnings: [],
  quality_ok: true,
};

const SAMPLE_ANALYSIS: AnalysisResult = {
  document_title: "ClearCart Privacy Policy",
  summary: "Collects email addresses at signup with open-ended retention wording.",
  findings: [
    {
      finding_id: "find-0001",
      category: "data_collection",
      title: "Email address collection",
      summary: "Collects your email address when creating an account.",
      disclosure_status: "disclosed",
      evidence: [
        {
          quote: Q1,
          start_offset: Q1_START,
          end_offset: Q1_START + Q1.length,
          section_id: "sec-0001",
          heading: "1. Data Collection",
          page: 1,
          occurrence_index: 0,
        },
      ],
      uncertainty_note: null,
    },
    {
      finding_id: "find-0002",
      category: "data_retention",
      title: "Open-ended retention duration",
      summary: "States retention only as long as necessary without a fixed timeframe.",
      disclosure_status: "vague_or_ambiguous",
      evidence: [
        {
          quote: Q2,
          start_offset: Q2_START,
          end_offset: Q2_START + Q2.length,
          section_id: "sec-0002",
          heading: null,
          page: null,
          occurrence_index: 0,
        },
      ],
      uncertainty_note: "No concrete number of days, months, or years is stated.",
    },
  ],
  missing_disclosures: [
    {
      category: "childrens_privacy",
      topic: "Children's age limit",
      description: "Does not specify a minimum age or parental consent process.",
      status: "not_mentioned",
    },
  ],
  warnings: ["One minor extraction notice was propagated."],
};

describe("AnalysisResultsView", () => {
  it("renders summary, findings, disclosure statuses, uncertainty notes, missing disclosures, and warnings", () => {
    render(
      <AnalysisResultsView
        extraction={SAMPLE_EXTRACTION}
        analysis={SAMPLE_ANALYSIS}
        onBackToReview={vi.fn()}
        onStartOver={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "ClearCart Privacy Policy" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/2 verified findings/i)).toBeInTheDocument();
    expect(screen.getByText(SAMPLE_ANALYSIS.summary)).toBeInTheDocument();

    // Findings + disclosure statuses + uncertainty note
    expect(screen.getByText("Email address collection")).toBeInTheDocument();
    expect(screen.getByText("Disclosed")).toBeInTheDocument();
    expect(screen.getByText("Open-ended retention duration")).toBeInTheDocument();
    expect(screen.getByText("Vague or ambiguous")).toBeInTheDocument();
    expect(
      screen.getByText(/No concrete number of days, months, or years is stated/i),
    ).toBeInTheDocument();

    // Warnings still shown when findings exist
    expect(screen.getByText(/Analysis warnings \(1\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/One minor extraction notice was propagated/i),
    ).toBeInTheDocument();

    // Missing disclosures
    expect(screen.getByText("Children's age limit")).toBeInTheDocument();
    expect(screen.getByText("Not mentioned")).toBeInTheDocument();
  });

  it("expands supporting evidence, highlights exact offsets in document, and omits missing headings/pages", async () => {
    const { container } = render(
      <AnalysisResultsView
        extraction={SAMPLE_EXTRACTION}
        analysis={SAMPLE_ANALYSIS}
        onBackToReview={vi.fn()}
        onStartOver={vi.fn()}
      />,
    );

    const toggles = screen.getAllByRole("button", { name: /inspect supporting evidence/i });
    expect(toggles).toHaveLength(2);

    // Expand first finding and highlight quote
    await userEvent.click(toggles[0]);
    expect(
      screen.getByText(new RegExp(`chars ${Q1_START}–${Q1_START + Q1.length}`, "i")),
    ).toBeInTheDocument();
    expect(screen.getByText("p.1")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /view in document/i }));
    const mark = container.querySelector("mark");
    expect(mark).not.toBeNull();
    expect(mark?.textContent).toBe(Q1);

    // Expand second finding (which has heading: null, page: null) -> should not fabricate page or heading
    await userEvent.click(toggles[1]);
    expect(
      screen.getByText(new RegExp(`chars ${Q2_START}–${Q2_START + Q2.length}`, "i")),
    ).toBeInTheDocument();
    expect(screen.queryByText("p.2")).toBeNull();
  });

  it("handles zero findings and empty missing disclosures gracefully without misleading success messaging", async () => {
    const onBack = vi.fn();
    const emptyAnalysis: AnalysisResult = {
      document_title: "Empty Findings Doc",
      summary:
        "No verified findings could be confirmed from the document because all proposed findings failed evidence verification.",
      findings: [],
      missing_disclosures: [],
      warnings: [
        "All proposed findings failed evidence verification; the uncorroborated model summary was replaced.",
      ],
    };

    render(
      <AnalysisResultsView
        extraction={SAMPLE_EXTRACTION}
        analysis={emptyAnalysis}
        onBackToReview={onBack}
        onStartOver={vi.fn()}
      />,
    );

    expect(screen.getByText(/0 verified findings/i)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /no verified findings available/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No missing disclosures were flagged for this document/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/uncorroborated model summary was replaced/i),
    ).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: /return to extraction review/i }),
    );
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("displays separate Safety and Fit scores, navigates from factor to finding & EvidenceViewer, and handles missing evidence safely", async () => {
    const scoring: ScoreAnalysisResponse = {
      safety_score: {
        score: 48,
        status: "computed",
        explanation: "Evaluated 2 safety dimensions.",
        evaluated_dimensions: ["data_collection", "data_retention"],
        skipped_dimensions: ["security"],
        factors: [
          {
            dimension: "data_retention",
            label: "Data Retention & Deletion",
            category: "data_retention",
            practice_stance: "unclear",
            disclosure_status: "vague_or_ambiguous",
            alignment: null,
            points_awarded: 4.9,
            max_points: 14.0,
            explanation: "Retention duration uses open-ended wording.",
            finding_ids: ["find-0002"],
            evidence: [SAMPLE_ANALYSIS.findings[1].evidence[0]],
          },
          {
            dimension: "security",
            label: "Security Safeguards",
            category: "security",
            practice_stance: null,
            disclosure_status: "not_mentioned",
            alignment: null,
            points_awarded: 3.5,
            max_points: 10.0,
            explanation: "Policy omits security safeguards disclosure.",
            finding_ids: [],
            evidence: [],
          },
        ],
      },
      fit_score: {
        score: 25,
        status: "computed",
        explanation: "Evaluated 1 preference dimension.",
        profile_id: "local-default",
        evaluated_dimensions: ["data_retention"],
        skipped_dimensions: ["targeted_advertising"],
        factors: [
          {
            dimension: "data_retention",
            label: "Data Retention & Deletion",
            category: "data_retention",
            practice_stance: "unclear",
            disclosure_status: "vague_or_ambiguous",
            alignment: "conflict",
            points_awarded: 3.0,
            max_points: 12.0,
            explanation: "Open-ended retention conflicts with strict deletion expectation.",
            finding_ids: ["find-0002"],
            evidence: [SAMPLE_ANALYSIS.findings[1].evidence[0]],
          },
          {
            dimension: "targeted_advertising",
            label: "Targeted Advertising",
            category: null,
            practice_stance: null,
            disclosure_status: null,
            alignment: "skipped",
            points_awarded: 0,
            max_points: 0,
            explanation: "Excluded because preference is unanswered.",
            finding_ids: [],
            evidence: [],
          },
        ],
        coverage_report: {
          profile_id: "local-default",
          schema_version: PREFERENCE_SCHEMA_VERSION,
          evaluations: [],
          proposed_questions: [],
          covered_count: 0,
          unanswered_count: 1,
          clarification_count: 0,
          unresolved_count: 0,
        },
      },
      coverage_report: {
        profile_id: "local-default",
        schema_version: PREFERENCE_SCHEMA_VERSION,
        evaluations: [],
        proposed_questions: [],
        covered_count: 0,
        unanswered_count: 1,
        clarification_count: 0,
        unresolved_count: 0,
      },
      revalidation_warnings: [],
    };

    const { container } = render(
      <AnalysisResultsView
        extraction={SAMPLE_EXTRACTION}
        analysis={SAMPLE_ANALYSIS}
        scoring={scoring}
        onBackToReview={vi.fn()}
        onStartOver={vi.fn()}
      />,
    );

    const safetyCard = screen.getByRole("heading", { name: "Privacy Safety Score" }).closest("article")!;
    const fitCard = screen.getByRole("heading", { name: "Personal Privacy Fit Score" }).closest("article")!;
    expect(within(safetyCard).getByText("48")).toBeInTheDocument();
    expect(within(fitCard).getByText("25")).toBeInTheDocument();
    expect(within(fitCard).getByText("Conflict")).toBeInTheDocument();
    expect(within(fitCard).getByText("Skipped")).toBeInTheDocument();

    // Expand missing-evidence factor in Safety card -> shows unavailable message, no fabricated link
    const safetyDetailButtons = within(safetyCard).getAllByRole("button", {
      name: /details & evidence/i,
    });
    await userEvent.click(safetyDetailButtons[1]);
    expect(
      within(safetyCard).getByText(/Supporting policy quotation unavailable/i),
    ).toBeInTheDocument();

    // Expand Fit factor with evidence -> click "Inspect in document" -> expands finding & highlights quote
    const fitDetailButtons = within(fitCard).getAllByRole("button", {
      name: /details & evidence/i,
    });
    await userEvent.click(fitDetailButtons[0]);
    await userEvent.click(
      within(fitCard).getByRole("button", { name: /inspect in document/i }),
    );

    const mark = container.querySelector("mark");
    expect(mark).not.toBeNull();
    expect(mark?.textContent).toBe("We retain data as long as necessary.");
    const findingCard = document.getElementById("finding-find-0002");
    expect(findingCard).not.toBeNull();
    expect(
      within(findingCard!).getByRole("button", { name: /hide supporting evidence/i }),
    ).toBeInTheDocument();
  });

  it("renders insufficient_evidence and unanswered score states clearly without showing 0/100", () => {
    const nullScoring: ScoreAnalysisResponse = {
      safety_score: {
        score: null,
        status: "insufficient_evidence",
        explanation: "Privacy Safety Score unavailable due to insufficient verified findings.",
        evaluated_dimensions: [],
        skipped_dimensions: ["data_collection"],
        factors: [],
      },
      fit_score: {
        score: null,
        status: "unanswered",
        explanation: "Answer at least one privacy preference to calculate your Personal Privacy Fit Score.",
        profile_id: "local-default",
        evaluated_dimensions: [],
        skipped_dimensions: ["data_collection"],
        factors: [],
        coverage_report: null,
      },
      coverage_report: {
        profile_id: "local-default",
        schema_version: PREFERENCE_SCHEMA_VERSION,
        evaluations: [],
        proposed_questions: [],
        covered_count: 0,
        unanswered_count: 0,
        clarification_count: 0,
        unresolved_count: 0,
      },
      revalidation_warnings: [],
    };

    render(
      <AnalysisResultsView
        extraction={SAMPLE_EXTRACTION}
        analysis={{ ...SAMPLE_ANALYSIS, findings: [] }}
        scoring={nullScoring}
        onPreferenceProfileChange={vi.fn()}
        onClearPreferences={vi.fn()}
        onBackToReview={vi.fn()}
        onStartOver={vi.fn()}
      />,
    );

    expect(screen.getByText("Insufficient evidence")).toBeInTheDocument();
    expect(screen.getByText("Not answered")).toBeInTheDocument();
    expect(
      screen.getByText(/Answer at least one privacy preference to calculate/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /set preferences/i })).toBeInTheDocument();
  });
});
