import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AnalysisResultsView } from "../features/AnalysisResultsView";
import type { AnalysisResult, ExtractionResult } from "../lib/api";

const SAMPLE_PLAIN_TEXT =
  "1. Data Collection\n\nWe collect your email address at signup.\n\n" +
  "2. Data Retention\n\nWe retain data as long as necessary.";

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
      end_offset: 59,
      text: "We collect your email address at signup.",
    },
    {
      section_id: "sec-0002",
      heading: "2. Data Retention",
      page: 2,
      start_offset: 61,
      end_offset: SAMPLE_PLAIN_TEXT.length,
      text: "We retain data as long as necessary.",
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
          quote: "We collect your email address at signup.",
          start_offset: 20,
          end_offset: 60,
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
          quote: "We retain data as long as necessary.",
          start_offset: 80,
          end_offset: 116,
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
    expect(screen.getByText(/chars 20–60/i)).toBeInTheDocument();
    expect(screen.getByText("p.1")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /view in document/i }));
    const mark = container.querySelector("mark");
    expect(mark).not.toBeNull();
    expect(mark?.textContent).toBe(SAMPLE_PLAIN_TEXT.slice(20, 60));

    // Expand second finding (which has heading: null, page: null) -> should not fabricate page or heading
    await userEvent.click(toggles[1]);
    expect(screen.getByText(/chars 80–116/i)).toBeInTheDocument();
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
});
