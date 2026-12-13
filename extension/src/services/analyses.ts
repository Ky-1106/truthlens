import { request } from "./http";

export type AnalysisStatus = "QUEUED" | "PROCESSING" | "COMPLETED" | "FAILED";
export type MediaKind = "IMAGE" | "VIDEO" | "PDF";

/** Mirrors the backend Analysis response (shared/api-contracts/openapi.yaml). */
export interface Analysis {
  requestId: string;
  analysisId: string;
  status: AnalysisStatus;
  mediaType: MediaKind;
  originalFilename: string;
  fileSize: number;
  createdAt: string;
  expiresAt: string;
  /** MOCK = placeholder values testing service communication; MODEL = trained model. */
  inferenceMode: "MOCK" | "MODEL" | null;
  modelVersion: string | null;
  preprocessingVersion: string | null;
  truthScore: number | null;
  confidence: number | null;
  predictedClass: "REAL_LIKE" | "MANIPULATED_LIKE" | "INCONCLUSIVE" | null;
  riskBand: "LOW" | "MEDIUM" | "HIGH" | null;
  itemsAnalysed: number | null;
  itemsTotal: number | null;
  /** Items the model could score (usable face found). */
  itemsScored: number | null;
  /** Video length in seconds (videos only), for the timeline axis. */
  durationSeconds: number | null;
  notice: string | null;
  /** How to read the heat maps; present only when explanation images exist. */
  explanationNotice: string | null;
  errorCode: string | null;
  failureMessage: string | null;
  /** Per-frame / per-page results; only present on the single-analysis detail response. */
  items: AnalysisItem[] | null;
  /** Reports already generated for this analysis (downloadable / deletable). */
  reports: ReportInfo[];
  /** Face/neck seam check (pasted-face indicator); absent on analyses made before the check existed. */
  paste?: PasteFinding | null;
}

export interface PasteFinding {
  status: "FLAGGED" | "NOT_FLAGGED" | "NOT_ASSESSABLE";
  score: number | null;
  assessedItems: number | null;
  flaggedItems: number | null;
  /** The overall assessment was raised because of this finding. */
  raisedVerdict: boolean;
  message: string;
}

export interface ItemSeam {
  assessable: boolean | null;
  flagged: boolean | null;
  score: number | null;
}

export interface ReportInfo {
  format: string;
  generatedAt: string;
  sizeBytes: number;
  sha256: string;
}

export interface AnalysisItem {
  sequenceNumber: number;
  timestampSeconds: number | null;
  pageNumber: number | null;
  /** Null when the item could not be scored (e.g. no face detected). */
  truthScore: number | null;
  confidence: number;
  predictedClass: string;
  note: string | null;
  /** Relative API paths of the stored heat-map images; null when none were produced. */
  explanation: ExplanationLinks | null;
  seam?: ItemSeam | null;
}

export interface ExplanationLinks {
  face: string;
  /** Overlays are null when not produced (an item can have only the face/neck mismatch map). */
  gradcam: string | null;
  attention: string | null;
  seam?: string | null;
}

export async function createAnalysis(file: File, consent: boolean, signal?: AbortSignal): Promise<Analysis> {
  const form = new FormData();
  form.append("file", file);
  form.append("consent", String(consent));
  const response = await request("/api/v1/analyses", { method: "POST", body: form, signal });
  return (await response.json()) as Analysis;
}

export async function getAnalysis(id: string, signal?: AbortSignal): Promise<Analysis> {
  const response = await request(`/api/v1/analyses/${encodeURIComponent(id)}`, { signal });
  return (await response.json()) as Analysis;
}

export async function listAnalyses(limit = 20, signal?: AbortSignal): Promise<Analysis[]> {
  const response = await request(`/api/v1/analyses?limit=${limit}`, { signal });
  return (await response.json()) as Analysis[];
}

export async function deleteAnalysis(id: string): Promise<void> {
  await request(`/api/v1/analyses/${encodeURIComponent(id)}`, { method: "DELETE" });
}
