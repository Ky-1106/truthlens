import type { Analysis, AnalysisStatus } from "../services/analyses";
import { formatBytes, formatDateTime } from "../services/format";
import { useState } from "react";
import { ExplanationViewer } from "./ExplanationViewer";
import { PasteNotice } from "./PasteNotice";
import { PageResults } from "./PageResults";
import { ReportPanel } from "./ReportPanel";
import { VideoTimeline } from "./VideoTimeline";
import { CLASS_LABEL, MODEL_LIMITATION, NOT_PROOF_OF_AUTHENTICITY } from "../services/labels";
import { StatusBadge, type Tone } from "./StatusBadge";

const STATUS: Record<AnalysisStatus, { tone: Tone; label: string }> = {
  QUEUED: { tone: "neutral", label: "Queued" },
  PROCESSING: { tone: "warn", label: "Processing" },
  COMPLETED: { tone: "ok", label: "Completed" },
  FAILED: { tone: "bad", label: "Failed" },
};

interface Props {
  analysis: Analysis;
  onDelete?: (id: string) => void;
  /** Compact cards (history list) can open the full result. */
  onOpen?: (id: string) => void;
  compact?: boolean;
}

function coverageText(a: Analysis): string | null {
  if (a.itemsAnalysed === null) return null;
  const unit = a.mediaType === "VIDEO" ? "frames" : a.mediaType === "PDF" ? "pages" : "image";
  let text =
    a.mediaType === "IMAGE"
      ? "1 image analysed"
      : a.itemsTotal !== null
        ? `${a.itemsAnalysed} of ${a.itemsTotal} ${unit} analysed`
        : `${a.itemsAnalysed} ${unit} analysed`;
  if (a.inferenceMode === "MODEL" && a.itemsScored !== null && a.mediaType !== "IMAGE") {
    text += `, ${a.itemsScored} with a usable face`;
  }
  if (a.mediaType === "VIDEO" && typeof a.durationSeconds === "number") text += ` (video length ${a.durationSeconds.toFixed(1)} s, evenly spaced samples)`;
  return text;
}

export function JobCard({ analysis, onDelete, onOpen, compact }: Props) {
  const s = STATUS[analysis.status];
  const isMock = analysis.inferenceMode === "MOCK";
  const coverage = coverageText(analysis);
  const [selected, setSelected] = useState<number | null>(null);

  return (
    <article className="rounded-lg border border-line bg-surface p-3" aria-label={analysis.originalFilename}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium" title={analysis.originalFilename}>
            {analysis.originalFilename}
          </p>
          <p className="text-[11px] text-muted">
            {analysis.mediaType} · {formatBytes(analysis.fileSize)} · {formatDateTime(analysis.createdAt)}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <StatusBadge tone={s.tone} label={s.label} />
          {isMock && <StatusBadge tone="warn" label="MOCK" />}
        </div>
      </div>

      {!compact && analysis.status === "QUEUED" && (
        <p className="mt-2 rounded-md bg-muted/10 px-2 py-1.5 text-xs text-muted">Waiting in the queue…</p>
      )}
      {!compact && analysis.status === "PROCESSING" && (
        <p role="status" className="mt-2 rounded-md bg-muted/10 px-2 py-1.5 text-xs text-muted">
          Analysing the file…
        </p>
      )}
      {!compact && analysis.status === "FAILED" && (
        <p role="alert" className="mt-2 text-xs text-bad">
          {analysis.failureMessage ?? "Analysis failed."}
        </p>
      )}

      {!compact && analysis.status === "COMPLETED" && (
        <div className="mt-2 space-y-2">
          {isMock && (
            <div role="note" className="rounded-md border border-warn/50 bg-warn/10 px-2 py-1.5 text-xs text-warn">
              <strong>MOCK RESULT.</strong> {(analysis.notice ?? "").replace(/^MOCK RESULT:\s*/, "")} Do not use this
              value to judge the file.
            </div>
          )}
          {analysis.truthScore !== null && (
            <p className="text-xs text-muted">
              {isMock ? "Placeholder value (not a real score)" : "AI authenticity score"}:{" "}
              <span className="font-semibold text-fg">{Math.round(analysis.truthScore)}</span> / 100
              {!isMock && " (indicative, can be wrong)"}
            </p>
          )}
          {!isMock && analysis.predictedClass && (
            <p className="text-xs text-muted">
              Assessment: <span className="font-semibold text-fg">{CLASS_LABEL[analysis.predictedClass]}</span>
              {analysis.riskBand && <> · Manipulation risk: {analysis.riskBand.toLowerCase()}</>}
              {analysis.confidence !== null && analysis.truthScore !== null && (
                <> · Model confidence: {Math.round(analysis.confidence * 100)}%</>
              )}
            </p>
          )}
          {!isMock && analysis.paste && <PasteNotice paste={analysis.paste} />}
          {!isMock && analysis.inferenceMode === "MODEL" && analysis.truthScore !== null && (
            <div role="note" className="space-y-1 rounded-md border border-warn/40 bg-warn/5 px-2 py-1.5 text-xs text-fg">
              <p>
                <strong>Read this result with care.</strong> {MODEL_LIMITATION}
              </p>
              {analysis.predictedClass === "REAL_LIKE" && <p className="font-medium">{NOT_PROOF_OF_AUTHENTICITY}</p>}
            </div>
          )}
          {!isMock && analysis.inferenceMode === "MODEL" && analysis.truthScore === null && (
            <p role="note" className="rounded-md bg-muted/10 px-2 py-1.5 text-xs text-muted">
              No face was detected, so this file cannot be scored. The result is inconclusive, which is not the same
              as authentic.
            </p>
          )}
          {!isMock && analysis.notice && <p className="text-[11px] text-muted">{analysis.notice}</p>}
          {coverage && <p className="text-xs text-muted">Coverage: {coverage}</p>}
          {!isMock && analysis.mediaType === "VIDEO" && (
            <VideoTimeline analysis={analysis} selectedSequence={selected} onSelect={setSelected} />
          )}
          {!isMock && analysis.mediaType === "PDF" && (
            <PageResults analysis={analysis} selectedSequence={selected} onSelect={setSelected} />
          )}
          {!isMock && <ExplanationViewer analysis={analysis} selectedSequence={selected} onSelect={setSelected} />}
          {isMock && analysis.items && analysis.items.length > 1 && (
            <details className="text-xs text-muted">
              <summary className="cursor-pointer">
                {analysis.mediaType === "PDF" ? "Page-level results" : "Frame-level results"}
              </summary>
              <ul className="mt-1 space-y-0.5">
                {analysis.items.map((it) => (
                  <li key={it.sequenceNumber} className="flex justify-between">
                    <span>
                      {it.pageNumber !== null ? `Page ${it.pageNumber}` : `${(it.timestampSeconds ?? 0).toFixed(1)} s`}
                    </span>
                    <span>
                      {it.truthScore === null
                        ? (it.note ?? "not scored")
                        : `${isMock ? "placeholder " : ""}${Math.round(it.truthScore)}`}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {!compact && <div className="mt-2"><ReportPanel analysis={analysis} /></div>}

      <div className="mt-2 flex items-center justify-between">
        <p className="text-[11px] text-muted">Deleted automatically {formatDateTime(analysis.expiresAt)}</p>
        {compact && onOpen && (
          <button
            type="button"
            onClick={() => onOpen(analysis.analysisId)}
            aria-label={`View details of ${analysis.originalFilename}`}
            className="rounded px-1.5 py-0.5 text-xs text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            View details
          </button>
        )}
        {onDelete && (
          <button
            type="button"
            onClick={() => onDelete(analysis.analysisId)}
            aria-label={`Delete ${analysis.originalFilename}`}
            className="rounded px-1.5 py-0.5 text-xs text-bad hover:bg-bad/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-bad"
          >
            Delete
          </button>
        )}
      </div>
    </article>
  );
}
