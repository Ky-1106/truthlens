import { request } from "./http";

export type ReportFormat = "pdf" | "json";

export interface DownloadedReport {
  blob: Blob;
  filename: string;
  /** SHA-256 of the file as computed by the backend (X-Report-Sha256). */
  sha256: string | null;
}

/** Download (generating on first request) a forensic report. Throws ApiError for 404 / 409 etc. */
export async function downloadReport(analysisId: string, format: ReportFormat): Promise<DownloadedReport> {
  const response = await request(`/api/v1/analyses/${encodeURIComponent(analysisId)}/report?format=${format}`);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? `truthlens-report.${format}`,
    sha256: response.headers.get("X-Report-Sha256"),
  };
}

/** Delete the stored report files of an analysis (the analysis itself is kept). */
export async function deleteReport(analysisId: string): Promise<void> {
  await request(`/api/v1/analyses/${encodeURIComponent(analysisId)}/report`, { method: "DELETE" });
}

/** Hand a blob to the browser's download mechanism. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
