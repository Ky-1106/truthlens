import { useEffect, useState } from "react";
import { getAnalysis, type Analysis } from "../services/analyses";

const INTERVAL_MS = 3000;
const MAX_POLLS = 40; // stop after ~2 minutes; the user can reopen from History

/** Follows a job until it leaves QUEUED/PROCESSING. Status is measured, never simulated. */
export function useAnalysisPolling(initial: Analysis | null): Analysis | null {
  const [current, setCurrent] = useState<Analysis | null>(initial);

  useEffect(() => {
    setCurrent(initial);
    if (!initial || (initial.status !== "QUEUED" && initial.status !== "PROCESSING")) return;

    const controller = new AbortController();
    let polls = 0;
    const timer = setInterval(() => {
      polls += 1;
      getAnalysis(initial.analysisId, controller.signal)
        .then((next) => {
          setCurrent(next);
          if (next.status === "COMPLETED" || next.status === "FAILED") clearInterval(timer);
        })
        .catch(() => {
          /* transient errors are ignored; the next poll retries */
        });
      if (polls >= MAX_POLLS) clearInterval(timer);
    }, INTERVAL_MS);

    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [initial]);

  // Until the effect syncs, never show a previous job's data for a newly submitted one.
  return initial && current?.analysisId !== initial.analysisId ? initial : current;
}
