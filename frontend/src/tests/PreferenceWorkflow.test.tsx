import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PreferenceProfilePanel } from "../components/PreferenceProfilePanel";
import { DocumentSubmitPage } from "../features/DocumentSubmitPage";
import {
  PREFERENCE_SCHEMA_VERSION,
  type FollowUpQuestion,
  type PreferenceProfile,
  type ScoreAnalysisResponse,
} from "../lib/api";
import {
  PREFERENCE_STORAGE_KEY,
  createEmptyPreferenceProfile,
  loadPreferenceProfile,
  savePreferenceProfile,
} from "../lib/preferencesStorage";

function makeSampleExtraction() {
  const plain =
    "1. Location Tracking\n\nLocation history is shared with advertising partners.\n\n" +
    "2. Retention\n\nWe retain personal information for as long as necessary.";
  return {
    extraction: {
      title: "ClearCart Policy",
      source_type: "paste" as const,
      total_chars: plain.length,
      total_pages: null,
      sections: [
        {
          section_id: "sec-0001",
          heading: "1. Location Tracking",
          page: null,
          start_offset: 0,
          end_offset: 74,
          text: "Location history is shared with advertising partners.",
        },
        {
          section_id: "sec-0002",
          heading: "2. Retention",
          page: null,
          start_offset: 76,
          end_offset: plain.length,
          text: "We retain personal information for as long as necessary.",
        },
      ],
      plain_text: plain,
      warnings: [],
      quality_ok: true,
    },
  };
}

function makeSampleAnalysisResponse() {
  const ext = makeSampleExtraction().extraction;
  const q1 = "Location history is shared with advertising partners.";
  const q2 = "We retain personal information for as long as necessary.";
  return {
    extraction: ext,
    analysis: {
      document_title: "ClearCart Policy",
      summary: "Shares location with ad partners and retains data as long as necessary.",
      findings: [
        {
          finding_id: "find-0001",
          category: "cookies_tracking" as const,
          title: "Location history shared with ad partners",
          summary: "Uses location history for behavioural advertising.",
          disclosure_status: "disclosed" as const,
          practice_stance: "intrusive_or_broad" as const,
          context: {
            purpose: "behavioural_advertising" as const,
            recipient: "advertising_partner" as const,
            data_category: "location_device" as const,
          },
          evidence: [
            {
              quote: q1,
              start_offset: ext.plain_text.indexOf(q1),
              end_offset: ext.plain_text.indexOf(q1) + q1.length,
              section_id: "sec-0001",
              heading: "1. Location Tracking",
              page: null,
              occurrence_index: 0,
            },
          ],
          uncertainty_note: null,
        },
        {
          finding_id: "find-0002",
          category: "data_retention" as const,
          title: "Open-ended retention",
          summary: "Retains personal information as long as necessary.",
          disclosure_status: "vague_or_ambiguous" as const,
          practice_stance: "unclear" as const,
          context: null,
          evidence: [
            {
              quote: q2,
              start_offset: ext.plain_text.indexOf(q2),
              end_offset: ext.plain_text.indexOf(q2) + q2.length,
              section_id: "sec-0002",
              heading: "2. Retention",
              page: null,
              occurrence_index: 0,
            },
          ],
          uncertainty_note: "No concrete timeframe stated.",
        },
      ],
      missing_disclosures: [],
      warnings: [],
    },
  };
}

function makeScoreResponse({
  safetyScore = 35,
  fitScore = null as number | null,
  questions = [] as FollowUpQuestion[],
}: {
  safetyScore?: number | null;
  fitScore?: number | null;
  questions?: FollowUpQuestion[];
} = {}): ScoreAnalysisResponse {
  return {
    safety_score: {
      score: safetyScore,
      status: safetyScore === null ? "insufficient_evidence" : "computed",
      explanation: "Computed independently from verified findings.",
      evaluated_dimensions: ["tracking_and_advertising", "data_retention"],
      skipped_dimensions: [],
      factors: [],
    },
    fit_score: {
      score: fitScore,
      status: fitScore === null ? "unanswered" : "computed",
      explanation:
        fitScore === null
          ? "Answer at least one privacy preference to calculate your Personal Privacy Fit Score."
          : "Computed from your saved preferences.",
      profile_id: "local-default",
      evaluated_dimensions: fitScore === null ? [] : ["location_device_tracking"],
      skipped_dimensions: [],
      factors: [],
      coverage_report: {
        profile_id: "local-default",
        schema_version: PREFERENCE_SCHEMA_VERSION,
        evaluations: [],
        proposed_questions: questions,
        covered_count: fitScore === null ? 0 : 1,
        unanswered_count: questions.length,
        clarification_count: 0,
        unresolved_count: 0,
      },
    },
    coverage_report: {
      profile_id: "local-default",
      schema_version: PREFERENCE_SCHEMA_VERSION,
      evaluations: [],
      proposed_questions: questions,
      covered_count: fitScore === null ? 0 : 1,
      unanswered_count: questions.length,
      clarification_count: 0,
      unresolved_count: 0,
    },
    revalidation_warnings: [],
  };
}

describe("PreferenceProfilePanel", () => {
  it("renders 6 core dimensions, expands 2 optional advanced dimensions, supports partial saving and clearing", async () => {
    let currentProfile: PreferenceProfile | null = null;
    const onChange = vi.fn((next: PreferenceProfile) => {
      currentProfile = next;
    });
    const onClear = vi.fn();

    const { rerender } = render(
      <PreferenceProfilePanel
        profile={currentProfile}
        onChange={onChange}
        onClear={onClear}
      />,
    );

    expect(screen.getByText("Data collection minimisation")).toBeInTheDocument();
    expect(screen.getByText("Location & device tracking")).toBeInTheDocument();
    expect(screen.getByText("Targeted advertising")).toBeInTheDocument();
    expect(screen.getByText("Third-party sharing")).toBeInTheDocument();
    expect(screen.getByText("Data retention & deletion")).toBeInTheDocument();
    expect(screen.getByText("User rights & control")).toBeInTheDocument();

    // Advanced dimensions collapsed initially
    expect(screen.queryByText("Secondary use, AI & profiling")).toBeNull();
    await userEvent.click(
      screen.getByRole("button", { name: /show optional advanced preferences \(2\)/i }),
    );
    expect(screen.getByText("Secondary use, AI & profiling")).toBeInTheDocument();
    expect(screen.getByText("International transfers")).toBeInTheDocument();

    // Select "Strict" on Targeted advertising (partial profile save)
    const adsLegend = screen.getByText("Targeted advertising").closest("fieldset")!;
    await userEvent.click(within(adsLegend).getByRole("button", { name: /^Strict/i }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(currentProfile!.entries).toHaveLength(1);
    expect(currentProfile!.entries[0].dimension).toBe("targeted_advertising");
    expect(currentProfile!.entries[0].level).toBe("strict");
    expect(currentProfile!.entries[0].source).toBe("explicit_user");

    // Rerender with updated profile -> verify Unsure + Clear button
    rerender(
      <PreferenceProfilePanel
        profile={currentProfile}
        onChange={onChange}
        onClear={onClear}
      />,
    );
    expect(screen.getByText(/1 of 6 core answered/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /clear preferences/i }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("displays suggested_inferred entries as unconfirmed until explicitly confirmed", () => {
    const inferredProfile: PreferenceProfile = {
      ...createEmptyPreferenceProfile(),
      entries: [
        {
          preference_id: "inf-1",
          dimension: "targeted_advertising",
          level: "relaxed",
          source: "suggested_inferred",
          scope: "general",
          updated_at: "2026-12-02T10:00:00.000Z",
        },
      ],
    };

    render(
      <PreferenceProfilePanel
        profile={inferredProfile}
        onChange={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    expect(screen.getByText(/Suggested value — choose an option below/i)).toBeInTheDocument();
    const adsLegend = screen.getByText("Targeted advertising").closest("fieldset")!;
    const relaxedBtn = within(adsLegend).getByRole("button", { name: /^Relaxed/i });
    expect(relaxedBtn).toHaveAttribute("aria-pressed", "false");
  });
});

describe("M3.4 + M3.5 End-to-End Preference & Scoring Workflow", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("loads saved profile, calls /analysis/score after analysis without second Gemini call, and preserves contextual clarifications separately from general preferences", async () => {
    const initialProfile: PreferenceProfile = {
      ...createEmptyPreferenceProfile(),
      entries: [
        {
          preference_id: "pref-location_device_tracking-general",
          dimension: "location_device_tracking",
          level: "balanced",
          source: "explicit_user",
          scope: "general",
          context: null,
          updated_at: "2026-12-02T10:00:00.000Z",
        },
      ],
    };
    savePreferenceProfile(initialProfile);

    const followUp: FollowUpQuestion = {
      question_key: "location_device_tracking:behavioural_advertising:advertising_partner:location_device",
      dimension: "location_device_tracking",
      scope: "contextual",
      prompt: "This policy shares location history for behavioural advertising. What is your comfort level?",
      reason: "Existing balanced preference covers navigation, not cross-platform advertising.",
      suggested_context: {
        purpose: "behavioural_advertising",
        recipient: "advertising_partner",
        data_category: "location_device",
      },
      options: ["strict", "balanced", "relaxed", "unsure"],
      related_practice_ids: ["find-0001"],
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleExtraction()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleAnalysisResponse()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(makeScoreResponse({ safetyScore: 35, fitScore: 50, questions: [followUp] })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(makeScoreResponse({ safetyScore: 35, fitScore: 0, questions: [] })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(<DocumentSubmitPage />);

    // Saved preference count loaded immediately on start
    expect(
      screen.getByRole("button", { name: /privacy preferences \(1\/6\)/i }),
    ).toBeInTheDocument();

    // Submit & review
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    await userEvent.type(
      screen.getByPlaceholderText(/paste your privacy policy/i),
      "Location history is shared with advertising partners.",
    );
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm extraction/i }));

    // Verify Safety & Fit scores + targeted contextual clarification appear
    expect(await screen.findByText("35")).toBeInTheDocument();
    expect(screen.getByText("50")).toBeInTheDocument();
    expect(screen.getByText(followUp.prompt)).toBeInTheDocument();

    // Answer the contextual clarification with Strict -> saves as contextual policy_clarification,
    // recalculates via /analysis/score ONLY (no second /analysis/analyze call!)
    const clarifySection = screen.getByRole("heading", {
      name: /answer only what this policy newly raises/i,
    }).closest("section")!;
    await userEvent.click(within(clarifySection).getByRole("button", { name: "Strict" }));

    await waitFor(() => {
      expect(screen.getByText("0")).toBeInTheDocument();
    });

    // Only 4 fetch calls total: /documents/paste, /analysis/analyze, /analysis/score, /analysis/score
    expect(fetchSpy).toHaveBeenCalledTimes(4);
    expect(String(fetchSpy.mock.calls[2][0])).toMatch(/\/analysis\/score$/);
    expect(String(fetchSpy.mock.calls[3][0])).toMatch(/\/analysis\/score$/);

    // Saved localStorage profile keeps BOTH the original general preference and the new contextual clarification
    const persisted = loadPreferenceProfile()!;
    expect(persisted.entries).toHaveLength(2);
    const general = persisted.entries.find((e) => e.scope === "general")!;
    const contextual = persisted.entries.find((e) => e.scope === "contextual")!;
    expect(general.level).toBe("balanced");
    expect(contextual.source).toBe("policy_clarification");
    expect(contextual.level).toBe("strict");
    expect(contextual.context?.purpose).toBe("behavioural_advertising");
  });

  it("handles missing profile (null Fit Score without blocking Safety Score), dismissal, clearing, and scoring failure gracefully", async () => {
    const retentionQ: FollowUpQuestion = {
      question_key: "data_retention:general",
      dimension: "data_retention",
      scope: "general",
      prompt: "How strict are your preferences regarding data retention?",
      reason: "Policy does not specify a clear retention period.",
      suggested_context: null,
      options: ["strict", "balanced", "relaxed", "unsure"],
      related_practice_ids: ["find-0002"],
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleExtraction()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleAnalysisResponse()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(makeScoreResponse({ safetyScore: 35, fitScore: null, questions: [retentionQ] })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        // Dismissal recalculation still returns same question from mock, but frontend hides dismissed key
        new Response(
          JSON.stringify(makeScoreResponse({ safetyScore: 35, fitScore: null, questions: [retentionQ] })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        // Scoring API error on manual preference edit
        new Response(JSON.stringify({ detail: "Scoring failed temporarily." }), {
          status: 500,
          headers: { "Content-Type": "application/json" },
        }),
      );

    render(<DocumentSubmitPage />);
    expect(window.localStorage.getItem(PREFERENCE_STORAGE_KEY)).toBeNull();

    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    await userEvent.type(
      screen.getByPlaceholderText(/paste your privacy policy/i),
      "We retain personal information for as long as necessary.",
    );
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm extraction/i }));

    // Safety Score computed, Fit Score unanswered
    expect(await screen.findByText("35")).toBeInTheDocument();
    expect(screen.getByText("Not answered")).toBeInTheDocument();
    expect(screen.getByText(retentionQ.prompt)).toBeInTheDocument();

    // Dismiss follow-up question -> hidden immediately & persisted in dismissed_question_keys
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => {
      expect(screen.queryByText(retentionQ.prompt)).toBeNull();
    });
    expect(loadPreferenceProfile()?.dismissed_question_keys).toContain(
      "data_retention:general",
    );

    // Open inline preferences editor, click Strict -> 5th fetch fails with 500 ->
    // analysis findings AND preferences remain preserved without crashing
    await userEvent.click(screen.getByRole("button", { name: /set preferences/i }));
    const colFieldset = screen.getByText("Data collection minimisation").closest("fieldset")!;
    await userEvent.click(within(colFieldset).getByRole("button", { name: /^Strict/i }));

    expect(
      await screen.findByText(/Could not calculate scores: Scoring failed temporarily/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Location history shared with ad partners")).toBeInTheDocument();
    expect(loadPreferenceProfile()?.entries.some((e) => e.dimension === "data_collection")).toBe(
      true,
    );

    // Clear preferences does not wipe analysis results
    await userEvent.click(screen.getByRole("button", { name: /clear preferences/i }));
    expect(loadPreferenceProfile()).toBeNull();
    expect(screen.getByText("Location history shared with ad partners")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalled();
  });

  it("does not submit duplicate /analysis/score requests across UI re-renders", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleExtraction()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(makeSampleAnalysisResponse()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify(makeScoreResponse({ safetyScore: 35, fitScore: null })),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(<DocumentSubmitPage />);
    await userEvent.click(screen.getByRole("tab", { name: /paste text/i }));
    await userEvent.type(
      screen.getByPlaceholderText(/paste your privacy policy/i),
      "Location history is shared with advertising partners.",
    );
    await userEvent.click(screen.getByRole("button", { name: /extract text/i }));
    await userEvent.click(await screen.findByRole("button", { name: /confirm extraction/i }));

    expect(await screen.findByText("35")).toBeInTheDocument();

    // Toggle UI elements that re-render results without changing preferences
    await userEvent.click(screen.getByRole("button", { name: /edit preferences/i }));
    await userEvent.click(screen.getByRole("button", { name: /done editing/i }));
    const evidenceToggles = screen.getAllByRole("button", {
      name: /inspect supporting evidence/i,
    });
    await userEvent.click(evidenceToggles[0]);

    const scoreCalls = fetchSpy.mock.calls.filter(([url]) =>
      String(url).endsWith("/analysis/score"),
    );
    expect(scoreCalls).toHaveLength(1);
  });
});
