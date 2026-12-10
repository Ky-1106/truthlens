import { useState } from "react";
import type { Analysis, ReportInfo } from "../services/analyses";
import { formatBytes, formatDateTime } from "../services/format";
import { describeError } from "../services/http";
import { deleteReport, downloadReport, saveBlob, type ReportFormat } from "../services/reports";
import { ErrorBanner } from "./ErrorBanner";

interface Props {
  analysis: Analysis;
}

/** Forensic report downloads (PDF and JSON) and deletion of the stored report. */
export function ReportPanel({ analysis }: Props) {
  const [reports, setReports] = useState<ReportInfo[]>(analysis.reports ?? []);
  const [busy, setBusy] = useState<ReportFormat | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  if (analysis.status !== "COMPLETED") return null;

  const download = async (format: ReportFormat) => {
    setBusy(format);
    setError(null);
    setMessage(null);
    try {
      const file = await downloadReport(analysis.analysisId, format);
      saveBlob(file.blob, file.filename);
      setMessage(`${format.toUpperCase()} report downloaded as ${file.filename}.`);
      setReports((prev) => [
        ...prev.filter((r) => r.format !== format),
        {
          format,
          generatedAt: new Date().toISOString(),
          sizeBytes: file.blob.size,
          sha256: file.sha256 ?? "",
        },
      ]);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    setBusy("delete");
    setError(null);
    setMessage(null);
    try {
      await deleteReport(analysis.analysisId);
      setReports([]);
      setMessage("Stored report files were deleted. You can generate them again at any time.");
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  };

  const button =
    "rounded-md border border-line px-3 py-1.5 text-xs font-medium hover:bg-muted/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <section aria-label="Forensic report" className="space-y-2 rounded-md border border-line p-2">
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Forensic report</h3>
      <p className="text-[11px] text-muted">
        A document with the file details, scores, coverage, heat maps, model version and limitations. It is an
        automated assessment, not forensic or legal proof.
      </p>

      <div className="flex flex-wrap gap-2">
        <button type="button" className={button} disabled={busy !== null} onClick={() => download("pdf")}>
          {busy === "pdf" ? "Preparing PDF…" : "Download PDF report"}
        </button>
        <button type="button" className={button} disabled={busy !== null} onClick={() => download("json")}>
          {busy === "json" ? "Preparing JSON…" : "Download JSON report"}
        </button>
      </div>

      {error && <ErrorBanner message={error} />}
      {message && (
        <p role="status" className="text-xs text-ok">
          {message}
        </p>
      )}

      {reports.length > 0 && (
        <div className="space-y-1">
          <ul aria-label="Stored reports" className="space-y-0.5 text-[11px] text-muted">
            {reports.map((r) => (
              <li key={r.format}>
                {r.format.toUpperCase()} · {formatBytes(r.sizeBytes)} · generated {formatDateTime(r.generatedAt)}
                {r.sha256 && <span title={r.sha256}> · SHA-256 {r.sha256.slice(0, 12)}…</span>}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="rounded px-1.5 py-0.5 text-xs text-bad hover:bg-bad/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-bad disabled:opacity-50"
            disabled={busy !== null}
            onClick={remove}
          >
            {busy === "delete" ? "Deleting…" : "Delete stored report"}
          </button>
        </div>
      )}
    </section>
  );
}
