import { useState } from "react";
import type { Analysis, AnalysisItem } from "../services/analyses";
import { explanationUrl } from "../services/explanations";

type View = "face" | "gradcam" | "attention" | "seam";

const VIEWS: { id: View; label: string; heading: string; caption: string }[] = [
  {
    id: "face",
    label: "Original",
    heading: "Original face",
    caption: "The face crop the model analysed. Nothing is overlaid.",
  },
  {
    id: "gradcam",
    label: "Grad-CAM",
    heading: "Grad-CAM · EfficientNet-B0 (local features)",
    caption: "Warmer colours mark regions that raised the manipulated-like score.",
  },
  {
    id: "attention",
    label: "Attention",
    heading: "Attention rollout · ViT-B/16 (global features)",
    caption: "Warmer colours mark where the transformer looked. This is not Grad-CAM, and attention does not necessarily mean influence.",
  },
  {
    id: "seam",
    label: "Neck/jaw",
    heading: "Neck/jaw seam map · pasted-face check",
    caption:
      "Warmer colours mark the suspected seam at the jawline, chin and neck, found by the pasted-face check (a skin-mismatch measurement and a detector trained on synthetic pastes). An indicator, not proof.",
  },
];

function itemLabel(item: AnalysisItem, mediaType: Analysis["mediaType"]): string {
  if (mediaType === "VIDEO") return `${(item.timestampSeconds ?? 0).toFixed(1)} s`;
  if (mediaType === "PDF") return `Page ${item.pageNumber ?? item.sequenceNumber + 1}`;
  return "Image";
}

interface Props {
  analysis: Analysis;
  /** Optional controlled selection (shared with the video timeline / page list). */
  selectedSequence?: number | null;
  onSelect?: (sequence: number) => void;
}

/** Original vs heat-map comparison for the most suspicious analysed faces. */
export function ExplanationViewer({ analysis, selectedSequence: controlledSeq, onSelect }: Props) {
  const explained = (analysis.items ?? []).filter((i) => i.explanation !== null && i.truthScore !== null);
  // Most suspicious first (lowest authenticity score).
  const pasteFlagged = analysis.paste?.status === "FLAGGED";
  explained.sort(
    (a, b) =>
      (pasteFlagged ? Number(!!b.explanation?.seam) - Number(!!a.explanation?.seam) : 0) ||
      (a.truthScore ?? 100) - (b.truthScore ?? 100),
  );

  const [internalSeq, setInternalSeq] = useState<number | null>(explained[0]?.sequenceNumber ?? null);
  const selectedSeq = controlledSeq !== undefined ? controlledSeq : internalSeq;
  const setSelectedSeq = (seq: number) => {
    onSelect?.(seq);
    setInternalSeq(seq);
  };
  const [chosenView, setChosenView] = useState<View | null>(null);
  const [failed, setFailed] = useState<Set<string>>(new Set());

  if (explained.length === 0) return null;
  const current = explained.find((i) => i.sequenceNumber === selectedSeq) ?? explained[0];
  const links = current.explanation!;
  const available = VIEWS.filter((v) => !!links[v.id]);
  const preferred: View = chosenView ?? (pasteFlagged && links.seam ? "seam" : "gradcam");
  const view: View = links[preferred] ? preferred : links.seam ? "seam" : "face";
  const meta = VIEWS.find((v) => v.id === view)!;
  const src = explanationUrl(links[view] as string);
  const key = `${current.sequenceNumber}:${view}`;

  return (
    <section aria-label="Visual explanation" className="space-y-2 rounded-md border border-line p-2">
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Visual explanation</h3>

      {explained.length > 1 && (
        <div role="group" aria-label="Choose an analysed item" className="flex flex-wrap gap-1">
          {explained.map((it) => (
            <button
              key={it.sequenceNumber}
              type="button"
              aria-pressed={it.sequenceNumber === current.sequenceNumber}
              onClick={() => setSelectedSeq(it.sequenceNumber)}
              className={`rounded px-2 py-0.5 text-[11px] focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                it.sequenceNumber === current.sequenceNumber ? "bg-accent text-bg" : "border border-line text-muted"
              }`}
            >
              {itemLabel(it, analysis.mediaType)} · {Math.round(it.truthScore ?? 0)}
            </button>
          ))}
        </div>
      )}

      <div role="group" aria-label="Choose a view" className="flex gap-1">
        {available.map((v) => (
          <button
            key={v.id}
            type="button"
            aria-pressed={v.id === view}
            onClick={() => setChosenView(v.id)}
            className={`flex-1 rounded px-2 py-1 text-xs font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              v.id === view ? "bg-surface text-fg ring-1 ring-line" : "text-muted hover:text-fg"
            }`}
          >
            {v.label}
          </button>
        ))}
      </div>

      <figure className="space-y-1">
        {failed.has(key) ? (
          <p role="alert" className="rounded bg-muted/10 px-2 py-6 text-center text-xs text-muted">
            This image is no longer available (it may have been deleted or expired).
          </p>
        ) : (
          <img
            src={src}
            alt={`${meta.heading} for ${itemLabel(current, analysis.mediaType)}`}
            width={224}
            height={224}
            onError={() => setFailed((prev) => new Set(prev).add(key))}
            className="mx-auto h-56 w-56 rounded border border-line object-cover"
          />
        )}
        <figcaption className="text-center text-[11px] text-muted">
          <span className="font-medium text-fg">{meta.heading}</span>
          <br />
          {meta.caption}
        </figcaption>
      </figure>

      {view !== "face" && (
        <div aria-hidden="true" className="mx-auto flex w-56 items-center gap-2 text-[10px] text-muted">
          <span>low</span>
          <span className="h-2 flex-1 rounded bg-gradient-to-r from-blue-700 via-yellow-400 to-red-600" />
          <span>high</span>
        </div>
      )}

      {analysis.explanationNotice && <p className="text-[11px] text-muted">{analysis.explanationNotice}</p>}
    </section>
  );
}
