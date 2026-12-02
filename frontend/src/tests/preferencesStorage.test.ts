import { afterEach, describe, expect, it, vi } from "vitest";
import {
  PREFERENCE_SCHEMA_VERSION,
  scorePolicyAnalysis,
  type PreferenceProfile,
  type ScoreAnalysisRequest,
} from "../lib/api";
import {
  PREFERENCE_STORAGE_KEY,
  clearPreferenceProfile,
  createEmptyPreferenceProfile,
  loadPreferenceProfile,
  savePreferenceProfile,
} from "../lib/preferencesStorage";

function makeMemoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key: string) {
      return store.get(key) ?? null;
    },
    key(index: number) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key: string) {
      store.delete(key);
    },
    setItem(key: string, value: string) {
      store.set(key, value);
    },
  };
}

describe("preferencesStorage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("saves and loads a versioned PreferenceProfile preserving sources and unanswered entries", () => {
    const storage = makeMemoryStorage();
    const profile: PreferenceProfile = {
      schema_version: PREFERENCE_SCHEMA_VERSION,
      profile_id: "local-1",
      entries: [
        {
          preference_id: "pref-ads",
          dimension: "targeted_advertising",
          level: "strict",
          source: "explicit_user",
          scope: "general",
          updated_at: "2026-12-02T10:00:00.000Z",
        },
        {
          preference_id: "pref-loc-delivery",
          dimension: "location_device_tracking",
          level: "relaxed",
          source: "policy_clarification",
          scope: "contextual",
          context: {
            purpose: "order_fulfilment",
            recipient: "essential_processors",
            data_category: "location_device",
          },
          updated_at: "2026-12-02T10:01:00.000Z",
        },
        {
          preference_id: "pref-ret-unanswered",
          dimension: "data_retention",
          level: null,
          source: "confirmed_preset",
          scope: "general",
          updated_at: "2026-12-02T10:02:00.000Z",
        },
        {
          preference_id: "pref-inferred",
          dimension: "secondary_use_profiling",
          level: "relaxed",
          source: "suggested_inferred",
          scope: "general",
          updated_at: "2026-12-02T10:03:00.000Z",
        },
      ],
      dismissed_question_keys: ["user_rights:general"],
      created_at: "2026-12-02T10:00:00.000Z",
      updated_at: "2026-12-02T10:03:00.000Z",
    };

    expect(savePreferenceProfile(profile, storage)).toBe(true);
    const loaded = loadPreferenceProfile(storage);
    expect(loaded).toEqual(profile);
    // Inferred preference source must never be promoted to explicit_user
    expect(loaded?.entries[3].source).toBe("suggested_inferred");
    expect(loaded?.entries[2].level).toBeNull();
  });

  it("returns null when no profile is stored", () => {
    const storage = makeMemoryStorage();
    expect(loadPreferenceProfile(storage)).toBeNull();
  });

  it("handles malformed JSON and unsupported schema versions safely", () => {
    const storage = makeMemoryStorage();

    storage.setItem(PREFERENCE_STORAGE_KEY, "{not valid json");
    expect(loadPreferenceProfile(storage)).toBeNull();

    const wrongVersion = {
      ...createEmptyPreferenceProfile(),
      schema_version: 99,
    };
    storage.setItem(PREFERENCE_STORAGE_KEY, JSON.stringify(wrongVersion));
    expect(loadPreferenceProfile(storage)).toBeNull();

    // Invalid contextual entry missing context axes
    const badEntry = {
      ...createEmptyPreferenceProfile(),
      entries: [
        {
          preference_id: "bad-ctx",
          dimension: "targeted_advertising",
          level: "strict",
          source: "explicit_user",
          scope: "contextual",
          context: null,
          updated_at: "2026-12-02T10:00:00.000Z",
        },
      ],
    };
    storage.setItem(PREFERENCE_STORAGE_KEY, JSON.stringify(badEntry));
    expect(loadPreferenceProfile(storage)).toBeNull();
  });

  it("handles unavailable or throwing localStorage without crashing", () => {
    const throwingStorage: Storage = {
      length: 0,
      clear: () => {},
      key: () => null,
      getItem: () => {
        throw new Error("SecurityError: storage disabled");
      },
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
      removeItem: () => {
        throw new Error("SecurityError");
      },
    };

    expect(loadPreferenceProfile(null)).toBeNull();
    expect(loadPreferenceProfile(throwingStorage)).toBeNull();
    expect(savePreferenceProfile(createEmptyPreferenceProfile(), null)).toBe(false);
    expect(savePreferenceProfile(createEmptyPreferenceProfile(), throwingStorage)).toBe(
      false,
    );
    expect(clearPreferenceProfile(null)).toBe(false);
    expect(clearPreferenceProfile(throwingStorage)).toBe(false);
  });

  it("clears stored profile cleanly", () => {
    const storage = makeMemoryStorage();
    const profile = createEmptyPreferenceProfile();
    expect(savePreferenceProfile(profile, storage)).toBe(true);
    expect(loadPreferenceProfile(storage)).not.toBeNull();

    expect(clearPreferenceProfile(storage)).toBe(true);
    expect(loadPreferenceProfile(storage)).toBeNull();
  });
});

describe("scorePolicyAnalysis API helper", () => {
  afterEach(() => vi.restoreAllMocks());

  it("calls POST /api/v1/analysis/score without invoking analysis/paste or analysis/analyze", async () => {
    const mockResponse = {
      safety_score: {
        score: 72,
        status: "computed",
        explanation: "Computed independently.",
        evaluated_dimensions: ["data_collection"],
        skipped_dimensions: [],
        factors: [],
      },
      fit_score: {
        score: 100,
        status: "computed",
        explanation: "Aligned.",
        profile_id: "local-default",
        evaluated_dimensions: ["data_collection"],
        skipped_dimensions: [],
        factors: [],
        coverage_report: null,
      },
      coverage_report: {
        profile_id: "local-default",
        schema_version: 1,
        evaluations: [],
        proposed_questions: [],
        covered_count: 1,
        unanswered_count: 0,
        clarification_count: 0,
        unresolved_count: 0,
      },
      revalidation_warnings: [],
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockResponse), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const request: ScoreAnalysisRequest = {
      analysis: {
        document_title: "Test Policy",
        summary: "Summary.",
        findings: [],
        missing_disclosures: [],
        warnings: [],
      },
      source_text: "We collect your email address.",
      extraction_quality_ok: true,
      preference_profile: createEmptyPreferenceProfile(),
      sections: null,
    };

    const out = await scorePolicyAnalysis(request);
    expect(out.safety_score.score).toBe(72);
    expect(out.fit_score.score).toBe(100);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringMatching(/\/analysis\/score$/),
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json" },
      }),
    );
  });

  it("throws ApiError matching existing error-handling convention on 413/422", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ detail: "source_text cannot be empty or whitespace-only." }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(
      scorePolicyAnalysis({
        analysis: {
          document_title: null,
          summary: "Summary",
          findings: [],
          missing_disclosures: [],
          warnings: [],
        },
        source_text: "   ",
        extraction_quality_ok: true,
      }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
    });
  });
});
