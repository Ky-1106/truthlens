import type { Analysis, AnalysisItem } from "../services/analyses";
import { CLASS_LABEL, CLASS_TEXT_TONE as CLASS_TONE } from "../services/labels";

/** Pages of the document that were NOT analysed, derived from the analysed page numbers. */
export function skippedPages(analysed: number[], total: number | null): number[] {
  if (total === null || total <= 0) return [];
  const have = new Set(analysed);
  const out: number[] = [];
  for (let p = 1; p <= total; p++) if (!have.has(p)) out.push(p);
  return out;
}

interface Props {
  analysis: Analysis;
  selectedSequence: number | null;
  onSelect: (sequence: number) => void;
}

/** Page-by-page results for a PDF, with the analysis coverage stated explicitly. */
export function PageResults({ analysis, selectedSequence, onSelect }: Props) {
  const pages = (analysis.items ?? []).filter((i) => i.pageNumber !== null);
  if (pages.length === 0) return null;
  const skipped = skippedPages(pages.map((p) => p.pageNumber as number), analysis.itemsTotal);
  const withFace = pages.filter((p) => p.truthScore !== null).length;

  return (
    <section aria-label="Page results" className="space-y-2 rounded-md border border-line p-2">
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Pages</h3>

      <p className="text-xs text-muted">
        {pages.length} of {analysis.itemsTotal ?? pages.length} pages analysed ({withFace} with a detectable face).
        {skipped.length > 0 && <> Not analysed: {skipped.join(", ")}.</>}
      </p>

      <ul className="divide-y divide-line text-xs">
        {pages.map((page: AnalysisItem) => {
          const scored = page.truthScore !== null;
          return (
            <li key={page.sequenceNumber} className="flex items-center justify-between gap-2 py-1">
              <span className="font-medium">Page {page.pageNumber}</span>
              {scored ? (
                <span className={`flex-1 text-right ${CLASS_TONE[page.predictedClass] ?? "text-muted"}`}>
                  score {Math.round(page.truthScore ?? 0)} · {CLASS_LABEL[page.predictedClass] ?? page.predictedClass}
                </span>
              ) : (
                <span className="flex-1 text-right text-muted">No face detected, not scored</span>
              )}
              {page.explanation && (
                <button
                  type="button"
                  aria-pressed={page.sequenceNumber === selectedSequence}
                  onClick={() => onSelect(page.sequenceNumber)}
                  className="rounded border border-line px-1.5 py-0.5 text-[11px] hover:bg-muted/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  aria-label={`View heat maps for page ${page.pageNumber}`}
                >
                  Heat maps
                </button>
              )}
            </li>
          );
        })}
      </ul>

      <p className="text-[11px] text-muted">
        TruthLens renders each analysed page and looks for faces (for example photos in a document). Text, layout,
        signatures and document provenance are not verified, and pages without a face cannot be scored.
      </p>
    </section>
  );
}
