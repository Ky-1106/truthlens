import type { Analysis, AnalysisItem } from "../services/analyses";
import { CLASS_LABEL } from "../services/labels";

function markerTone(item: AnalysisItem): string {
  if (item.truthScore === null) return "border-2 border-dashed border-muted bg-transparent";
  if (item.predictedClass === "MANIPULATED_LIKE") return "bg-bad border-bad";
  if (item.predictedClass === "REAL_LIKE") return "bg-ok border-ok";
  return "bg-warn border-warn";
}

function describe(item: AnalysisItem): string {
  const t = `${(item.timestampSeconds ?? 0).toFixed(1)} s`;
  if (item.truthScore === null) return `Frame at ${t}: not scored (${item.note ?? "no usable face"})`;
  return `Frame at ${t}: authenticity score ${Math.round(item.truthScore)}, ${CLASS_LABEL[item.predictedClass] ?? item.predictedClass}`;
}

interface Props {
  analysis: Analysis;
  selectedSequence: number | null;
  onSelect: (sequence: number) => void;
}

/** Positions every analysed frame on the video's time axis, coloured by its calibrated class. */
export function VideoTimeline({ analysis, selectedSequence, onSelect }: Props) {
  const items = (analysis.items ?? []).filter((i) => i.timestampSeconds !== null);
  if (items.length === 0) return null;

  const lastTs = Math.max(...items.map((i) => i.timestampSeconds ?? 0));
  const duration = Math.max(analysis.durationSeconds ?? 0, lastTs, 0.001);
  const scored = items.filter((i) => i.truthScore !== null);
  const worst = scored.length ? scored.reduce((a, b) => ((a.truthScore ?? 100) <= (b.truthScore ?? 100) ? a : b)) : null;
  const selected = items.find((i) => i.sequenceNumber === selectedSequence) ?? null;
  const suspicious = [...scored].sort((a, b) => (a.truthScore ?? 100) - (b.truthScore ?? 100)).slice(0, 3);

  return (
    <section aria-label="Video timeline" className="space-y-2 rounded-md border border-line p-2">
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Video timeline</h3>

      <div className="px-2 pb-5 pt-3">
        <div className="relative h-3">
          <div aria-hidden="true" className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded bg-line" />
          {items.map((item) => {
            const left = Math.min(100, Math.max(0, ((item.timestampSeconds ?? 0) / duration) * 100));
            const isSel = item.sequenceNumber === selectedSequence;
            const isWorst = worst !== null && item.sequenceNumber === worst.sequenceNumber;
            return (
              <button
                key={item.sequenceNumber}
                type="button"
                aria-label={describe(item) + (item.explanation ? ", heat maps available" : "") + (isWorst ? ", most suspicious frame" : "")}
                aria-pressed={isSel}
                title={describe(item)}
                onClick={() => onSelect(item.sequenceNumber)}
                style={{ left: `${left}%` }}
                className={`absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${markerTone(item)} ${
                  isSel ? "ring-2 ring-fg" : ""
                } ${isWorst ? "scale-125" : ""}`}
              >
                {item.explanation && <span aria-hidden="true" className="absolute -bottom-3 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-accent" />}
              </button>
            );
          })}
        </div>
        <div aria-hidden="true" className="mt-4 flex justify-between text-[10px] text-muted">
          <span>0 s</span>
          <span>{(duration / 2).toFixed(1)} s</span>
          <span>{duration.toFixed(1)} s</span>
        </div>
      </div>

      <ul aria-label="Timeline legend" className="flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-muted">
        <li><span className="mr-1 inline-block h-2 w-2 rounded-full bg-ok" />{CLASS_LABEL.REAL_LIKE}</li>
        <li><span className="mr-1 inline-block h-2 w-2 rounded-full bg-warn" />Inconclusive</li>
        <li><span className="mr-1 inline-block h-2 w-2 rounded-full bg-bad" />Manipulated-like</li>
        <li><span className="mr-1 inline-block h-2 w-2 rounded-full border border-dashed border-muted" />No face / not scored</li>
        <li><span className="mr-1 inline-block h-1 w-1 rounded-full bg-accent" />Heat maps available</li>
      </ul>

      <p role="status" className="min-h-[2.5rem] text-xs text-muted">
        {selected ? describe(selected) : "Select a frame on the timeline to see its result."}
        {selected && !selected.explanation && selected.truthScore !== null && " Heat maps are only made for the most suspicious frames."}
      </p>

      {suspicious.length > 0 && (
        <div>
          <p className="text-[11px] font-medium text-muted">Most suspicious frames</p>
          <ol className="mt-1 space-y-0.5 text-xs">
            {suspicious.map((item) => (
              <li key={item.sequenceNumber}>
                <button
                  type="button"
                  onClick={() => onSelect(item.sequenceNumber)}
                  className="flex w-full justify-between rounded px-1.5 py-0.5 text-left hover:bg-muted/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  <span>{(item.timestampSeconds ?? 0).toFixed(1)} s</span>
                  <span className="text-muted">
                    score {Math.round(item.truthScore ?? 0)} · {CLASS_LABEL[item.predictedClass] ?? item.predictedClass}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
