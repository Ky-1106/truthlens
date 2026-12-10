import { useEffect, useState } from "react";
import { fetchHealth, type HealthResponse } from "../services/health";
import { StatusBadge } from "./StatusBadge";

type State =
  | { kind: "loading" }
  | { kind: "ready"; health: HealthResponse }
  | { kind: "error"; message: string };

export function SystemStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((health) => setState({ kind: "ready", health }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setState({ kind: "error", message: err instanceof Error ? err.message : "Unknown error" });
      });
    return () => controller.abort();
  }, []);

  return (
    <section aria-live="polite" className="rounded-lg border border-line bg-surface p-3">
      <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">System status</h2>
      {state.kind === "loading" && <p className="text-sm">Checking services…</p>}
      {state.kind === "error" && (
        <div className="space-y-2">
          <StatusBadge tone="bad" label="Backend unreachable" />
          <p className="text-sm text-muted">{state.message}</p>
        </div>
      )}
      {state.kind === "ready" && (
        <ul className="space-y-2 text-sm">
          <li className="flex items-center justify-between">
            <span>Backend</span>
            <StatusBadge tone={state.health.status === "UP" ? "ok" : "warn"} label={state.health.status} />
          </li>
          <li className="flex items-center justify-between">
            <span>AI service</span>
            <StatusBadge tone={state.health.aiService.status === "UP" ? "ok" : "bad"} label={state.health.aiService.status} />
          </li>
          <li className="flex items-center justify-between">
            <span>Detection model</span>
            <StatusBadge
              tone={state.health.aiService.modelLoaded ? "ok" : "neutral"}
              label={state.health.aiService.modelLoaded ? "Loaded" : "Not available yet"}
            />
          </li>
        </ul>
      )}
    </section>
  );
}
