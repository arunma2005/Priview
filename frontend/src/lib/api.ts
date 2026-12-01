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
