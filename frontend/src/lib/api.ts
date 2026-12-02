/**
 * Typed API client for all Priview backend endpoints.
 */

import { env } from "./env";

// ---- Shared types ----

export interface ExtractionWarning {
  code: string;
  message: string;
  severity: "info" | "warning" | "error";
}

export interface DocumentSection {
  section_id: string;
  heading: string | null;
  page: number | null;
  start_offset: number;
  end_offset: number;
  text: string;
}

export interface ExtractionResult {
  title?: string | null;
  source_type: "pdf" | "docx" | "txt" | "paste" | "unknown";
  total_chars: number;
  total_pages: number | null;
  sections: DocumentSection[];
  plain_text: string;
  warnings: ExtractionWarning[];
  quality_ok: boolean;
}

export interface ExtractionResponse {
  extraction: ExtractionResult;
}

export type FindingCategory =
  | "data_collection"
  | "data_use"
  | "data_sharing"
  | "data_retention"
  | "user_rights"
  | "security"
  | "cookies_tracking"
  | "childrens_privacy"
  | "international_transfers"
  | "policy_changes"
  | "contact_governance";

export type DisclosureStatus =
  | "disclosed"
  | "vague_or_ambiguous"
  | "not_mentioned"
  | "uncertain";

export type PracticeStance =
  | "protective"
  | "necessary_or_standard"
  | "intrusive_or_broad"
  | "unclear";

export type PracticePurpose =
  | "essential_service"
  | "service_delivery"
  | "order_fulfilment"
  | "security_fraud"
  | "analytics"
  | "personalisation"
  | "advertising"
  | "behavioural_advertising"
  | "data_brokerage"
  | "ai_training"
  | "model_training"
  | "cross_border"
  | "user_control"
  | "unspecified";

export type RecipientType =
  | "none"
  | "essential_processors"
  | "payment_processor"
  | "delivery_provider"
  | "affiliates"
  | "analytics_partners"
  | "advertising_partners"
  | "advertising_partner"
  | "data_brokers"
  | "ai_provider"
  | "public_authorities"
  | "unspecified";

export type DataCategory =
  | "account_contact"
  | "payment_billing"
  | "usage_browsing"
  | "location_device"
  | "sensitive_data"
  | "communications_content"
  | "general_personal"
  | "unspecified";

export interface PracticeContext {
  purpose?: PracticePurpose | null;
  recipient?: RecipientType | null;
  data_category?: DataCategory | null;
  context_key?: string | null;
  policy_scope_id?: string | null;
}

export interface EvidenceReference {
  quote: string;
  start_offset: number;
  end_offset: number;
  section_id: string | null;
  heading: string | null;
  page: number | null;
  occurrence_index: number;
}

export interface PolicyFinding {
  finding_id: string;
  category: FindingCategory;
  title: string;
  summary: string;
  disclosure_status: DisclosureStatus;
  practice_stance?: PracticeStance;
  context?: PracticeContext | null;
  evidence: EvidenceReference[];
  uncertainty_note: string | null;
}

export interface MissingInformationDisclosure {
  category: FindingCategory;
  topic: string;
  description: string;
  status: DisclosureStatus;
}

export interface AnalysisResult {
  document_title: string | null;
  summary: string;
  findings: PolicyFinding[];
  missing_disclosures: MissingInformationDisclosure[];
  warnings: string[];
}

export interface PolicyAnalysisResponse {
  extraction: ExtractionResult;
  analysis: AnalysisResult;
}

// ---- Preferences & coverage types (M3.1) ----

export const PREFERENCE_SCHEMA_VERSION = 1 as const;

export type PreferenceDimension =
  | "data_collection"
  | "location_device_tracking"
  | "targeted_advertising"
  | "third_party_sharing"
  | "data_retention"
  | "user_rights"
  | "secondary_use_profiling"
  | "international_transfers";

export type PreferenceLevel = "strict" | "balanced" | "relaxed" | "unsure";

export type PreferenceSource =
  | "explicit_user"
  | "confirmed_preset"
  | "policy_clarification"
  | "suggested_inferred";

export type PreferenceScope = "general" | "contextual";

export interface PreferenceEntry {
  preference_id: string;
  dimension: PreferenceDimension;
  level: PreferenceLevel | null;
  source: PreferenceSource;
  scope: PreferenceScope;
  context?: PracticeContext | null;
  note?: string | null;
  updated_at: string;
}

export interface PreferenceProfile {
  schema_version: number;
  profile_id: string;
  entries: PreferenceEntry[];
  dismissed_question_keys: string[];
  created_at: string;
  updated_at: string;
}

export type CoverageStatus =
  | "covered_by_contextual"
  | "covered_by_general"
  | "unanswered"
  | "material_new_variation"
  | "insufficient_policy_info"
  | "unsupported_practice";

export interface FollowUpQuestion {
  question_key: string;
  dimension: PreferenceDimension;
  scope: PreferenceScope;
  prompt: string;
  reason: string;
  suggested_context: PracticeContext | null;
  options: PreferenceLevel[];
  related_practice_ids: string[];
}

export interface PracticeCoverageResult {
  practice_id: string;
  coverage_status: CoverageStatus;
  is_covered: boolean;
  matched_preference: PreferenceEntry | null;
  needs_follow_up: boolean;
  follow_up_question: FollowUpQuestion | null;
  reason: string;
  dimension: PreferenceDimension | null;
  context: PracticeContext | null;
}

export interface PolicyCoverageReport {
  profile_id: string;
  schema_version: number;
  evaluations: PracticeCoverageResult[];
  proposed_questions: FollowUpQuestion[];
  covered_count: number;
  unanswered_count: number;
  clarification_count: number;
  unresolved_count: number;
}

// ---- Scoring types (M3.2 / M3.3) ----

export type ScoreStatus = "computed" | "insufficient_evidence" | "unanswered";

export type AlignmentResult =
  | "aligned"
  | "partial_or_unclear"
  | "conflict"
  | "skipped";

export interface ScoreFactor {
  dimension: string;
  label: string;
  category: FindingCategory | null;
  practice_stance: PracticeStance | null;
  disclosure_status: DisclosureStatus | null;
  alignment: AlignmentResult | null;
  points_awarded: number;
  max_points: number;
  explanation: string;
  finding_ids: string[];
  evidence: EvidenceReference[];
}

export interface PrivacySafetyScore {
  score: number | null;
  status: ScoreStatus;
  explanation: string;
  evaluated_dimensions: string[];
  skipped_dimensions: string[];
  factors: ScoreFactor[];
}

export interface PersonalPrivacyFitScore {
  score: number | null;
  status: ScoreStatus;
  explanation: string;
  profile_id: string;
  evaluated_dimensions: string[];
  skipped_dimensions: string[];
  factors: ScoreFactor[];
  coverage_report: PolicyCoverageReport | null;
}

export interface ScoreAnalysisRequest {
  analysis: AnalysisResult;
  source_text: string;
  extraction_quality_ok: boolean;
  preference_profile?: PreferenceProfile | null;
  sections?: DocumentSection[] | null;
}

export interface ScoreAnalysisResponse {
  safety_score: PrivacySafetyScore;
  fit_score: PersonalPrivacyFitScore;
  coverage_report: PolicyCoverageReport;
  revalidation_warnings: string[];
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  database: string;
  supabase_configured: boolean;
  ai_provider: string;
}

// ---- Error helper ----

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (typeof body.detail === "object") detail = JSON.stringify(body.detail);
    } catch {
      // ignore
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

// ---- Health ----

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const res = await fetch(`${env.apiBaseUrl}/health`, { signal });
  return handleResponse<HealthResponse>(res);
}

// ---- Document upload ----

export async function uploadDocument(
  file: File,
  title?: string,
  signal?: AbortSignal,
): Promise<ExtractionResponse> {
  const form = new FormData();
  form.append("file", file);
  const trimmedTitle = title?.trim();
  if (trimmedTitle) {
    form.append("title", trimmedTitle);
  }
  const res = await fetch(`${env.apiBaseUrl}/documents/upload`, {
    method: "POST",
    body: form,
    signal,
  });
  return handleResponse<ExtractionResponse>(res);
}

// ---- Document paste ----

export async function pasteDocument(
  text: string,
  title?: string,
  signal?: AbortSignal,
): Promise<ExtractionResponse> {
  const trimmedTitle = title?.trim();
  const payload: { text: string; title?: string } = { text };
  if (trimmedTitle) {
    payload.title = trimmedTitle;
  }
  const res = await fetch(`${env.apiBaseUrl}/documents/paste`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  return handleResponse<ExtractionResponse>(res);
}

// ---- Policy analysis ----

export async function analyzeExtraction(
  extraction: ExtractionResult,
  signal?: AbortSignal,
): Promise<PolicyAnalysisResponse> {
  const res = await fetch(`${env.apiBaseUrl}/analysis/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ extraction }),
    signal,
  });
  return handleResponse<PolicyAnalysisResponse>(res);
}

export async function analyzePastedText(
  text: string,
  title?: string | null,
  signal?: AbortSignal,
): Promise<PolicyAnalysisResponse> {
  const trimmedTitle = title?.trim();
  const payload: { text: string; title?: string } = { text };
  if (trimmedTitle) {
    payload.title = trimmedTitle;
  }
  const res = await fetch(`${env.apiBaseUrl}/analysis/paste`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  return handleResponse<PolicyAnalysisResponse>(res);
}

// ---- Deterministic policy scoring (no LLM call) ----

export async function scorePolicyAnalysis(
  request: ScoreAnalysisRequest,
  signal?: AbortSignal,
): Promise<ScoreAnalysisResponse> {
  const res = await fetch(`${env.apiBaseUrl}/analysis/score`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  return handleResponse<ScoreAnalysisResponse>(res);
}
