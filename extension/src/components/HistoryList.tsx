import { useCallback, useEffect, useState } from "react";
import { deleteAnalysis, getAnalysis, listAnalyses, type Analysis, type MediaKind } from "../services/analyses";
import { describeError } from "../services/http";
import { ErrorBanner } from "./ErrorBanner";
import { JobCard } from "./JobCard";

type Filter = "ALL" | MediaKind;
const FILTERS: { id: Filter; label: string }[] = [
  { id: "ALL", label: "All" },
  { id: "IMAGE", label: "Images" },
  { id: "VIDEO", label: "Videos" },
  { id: "PDF", label: "PDFs" },
];

export function HistoryList({ hiddenIds = [] }: { hiddenIds?: string[] }) {
  const [items, setItems] = useState<Analysis[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("ALL");
  const [detail, setDetail] = useState<Analysis | null>(null);
  const [opening, setOpening] = useState(false);

  const load = useCallback((signal?: AbortSignal) => {
    listAnalyses(50, signal)
      .then((list) => {
        setItems(list);
        setError(null);
      })
      .catch((err: unknown) => {
        if (signal?.aborted) return;
        setError(describeError(err));
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const remove = async (id: string) => {
    try {
      await deleteAnalysis(id);
      setItems((prev) => prev?.filter((a) => a.analysisId !== id) ?? null);
      setDetail((d) => (d?.analysisId === id ? null : d));
    } catch (err) {
      setError(describeError(err));
    }
  };

  const open = async (id: string) => {
    setOpening(true);
    setError(null);
    try {
      setDetail(await getAnalysis(id)); // the detail response carries per-frame results, heat maps and reports
    } catch (err) {
      setError(describeError(err));
    } finally {
      setOpening(false);
    }
  };

  if (detail) {
    return (
      <section aria-label="Analysis detail" className="space-y-2">
        <button
          type="button"
          onClick={() => setDetail(null)}
          className="rounded px-1.5 py-0.5 text-xs text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          ← Back to history
        </button>
        {error && <ErrorBanner message={error} />}
        <JobCard analysis={detail} onDelete={remove} />
      </section>
    );
  }

  const visible = items?.filter((a) => !hiddenIds.includes(a.analysisId)) ?? null;
  const shown = visible?.filter((a) => filter === "ALL" || a.mediaType === filter) ?? null;

  return (
    <section aria-label="Analysis history" className="space-y-2">
      <div role="group" aria-label="Filter by media type" className="flex gap-1">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={`rounded-full px-2.5 py-0.5 text-[11px] focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              filter === f.id ? "bg-accent text-bg" : "border border-line text-muted"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {error && <ErrorBanner message={error} />}
      {opening && <p role="status" className="text-xs text-muted">Opening…</p>}
      {items === null && !error && <p className="text-sm text-muted">Loading history…</p>}
      {visible?.length === 0 && <p className="text-sm text-muted">No analyses yet. Submitted files appear here.</p>}
      {visible && visible.length > 0 && shown?.length === 0 && (
        <p className="text-sm text-muted">No analyses of this type.</p>
      )}
      {shown?.map((a) => <JobCard key={a.analysisId} analysis={a} compact onDelete={remove} onOpen={open} />)}
    </section>
  );
}
