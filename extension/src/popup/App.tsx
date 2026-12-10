import { useEffect, useState } from "react";
import { DropZone } from "../components/DropZone";
import { ErrorBanner } from "../components/ErrorBanner";
import { Header } from "../components/Header";
import { HistoryList } from "../components/HistoryList";
import { JobCard } from "../components/JobCard";
import { SystemStatus } from "../components/SystemStatus";
import { createAnalysis, deleteAnalysis, type Analysis } from "../services/analyses";
import { formatBytes } from "../services/format";
import { describeError } from "../services/http";
import { takePending } from "../services/pendingImage";
import { addTransient, loadKeepHistory, loadTransient, removeTransient, saveKeepHistory } from "../services/preferences";
import { applyTheme, loadTheme, saveTheme, type Theme } from "../services/theme";
import { validateFile } from "../services/validation";
import { useAnalysisPolling } from "./useAnalysisPolling";

type Tab = "analyse" | "history";

export function App() {
  const [theme, setTheme] = useState<Theme>(loadTheme);
  const [tab, setTab] = useState<Tab>("analyse");
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState<Analysis | null>(null);
  const [pendingNote, setPendingNote] = useState<string | null>(null);
  const [keepHistory, setKeepHistory] = useState<boolean>(loadKeepHistory);
  const job = useAnalysisPolling(submitted);

  useEffect(() => {
    applyTheme(theme);
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    saveKeepHistory(keepHistory);
  }, [keepHistory]);

  // Analyses made while History was off and left behind (popup closed before the result was left) are deleted now.
  useEffect(() => {
    for (const id of loadTransient()) {
      void deleteAnalysis(id).then(() => removeTransient(id), () => {
        /* already gone or service down: try again next time */
      });
    }
  }, []);

  const choose = (picked: File) => {
    const result = validateFile(picked);
    if (!result.ok) {
      setFile(null);
      setError(result.message);
      return;
    }
    setError(null);
    setFile(picked);
  };

  // An image sent from the page's right-click menu: pre-select it, but never submit it. The user still reviews it,
  // gives consent and presses Analyse (no silent analysis, FR-02).
  useEffect(() => {
    void takePending().then((pending) => {
      if (!pending) return;
      if (pending.kind === "error") {
        setError(pending.message);
        return;
      }
      setTab("analyse");
      choose(new File([pending.blob], pending.name, { type: pending.type }));
      setPendingNote(`Image from ${pending.sourceHost}. Review it, tick the consent box and press "Analyse media" to analyse it.`);
    });
    try {
      chrome.action?.setBadgeText?.({ text: "" });
    } catch {
      /* not running as an extension (tests, preview) */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submit = async () => {
    if (!file || !consent) return;
    setUploading(true);
    setError(null);
    try {
      const created = await createAnalysis(file, consent);
      if (!keepHistory) addTransient(created.analysisId);
      setSubmitted(created);
      setFile(null);
      setConsent(false);
      setPendingNote(null);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setUploading(false);
    }
  };

  // With History off, leaving a result deletes it from the service (the 24 h expiry would otherwise keep it).
  const leaveResult = () => {
    if (!keepHistory && submitted) {
      const id = submitted.analysisId;
      void deleteAnalysis(id).then(() => removeTransient(id), () => {
        /* stays in the transient list and is retried when the popup next opens */
      });
    }
    setSubmitted(null);
  };

  const toggleKeepHistory = () => {
    const next = !keepHistory;
    setKeepHistory(next);
    if (submitted) {
      if (next) removeTransient(submitted.analysisId);
      else addTransient(submitted.analysisId);
    }
  };

  const removeSubmitted = async (id: string) => {
    try {
      await deleteAnalysis(id);
      removeTransient(id);
      setSubmitted(null);
    } catch (err) {
      setError(describeError(err));
    }
  };

  const tabClass = (t: Tab) =>
    `flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
      tab === t ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg"
    }`;

  return (
    <main className="w-[420px] space-y-3 bg-bg p-4 text-fg">
      <Header theme={theme} onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))} />

      <div role="tablist" aria-label="Sections" className="flex gap-1 rounded-lg border border-line bg-bg p-1">
        <button role="tab" type="button" aria-selected={tab === "analyse"} className={tabClass("analyse")} onClick={() => setTab("analyse")}>
          Analyse
        </button>
        <button role="tab" type="button" aria-selected={tab === "history"} className={tabClass("history")} onClick={() => setTab("history")}>
          History
        </button>
      </div>

      <div className="flex items-center justify-between gap-2 text-xs text-muted">
        <span id="keep-history-label">Keep analyses in History</span>
        <button
          type="button"
          role="switch"
          aria-checked={keepHistory}
          aria-labelledby="keep-history-label"
          onClick={toggleKeepHistory}
          className={`rounded-full border px-2.5 py-0.5 text-[11px] focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
            keepHistory ? "border-accent bg-accent text-bg" : "border-line text-muted"
          }`}
        >
          {keepHistory ? "On" : "Off"}
        </button>
      </div>
      {!keepHistory && (
        <p role="note" className="rounded-md border border-line bg-surface px-2 py-1.5 text-xs text-muted">
          History is off. New results are deleted from the service when you leave them, and are not listed here. Older analyses stay until they expire or you delete them.
        </p>
      )}

      {tab === "analyse" && (
        <div className="space-y-3">
          {error && <ErrorBanner message={error} />}

          {submitted && job ? (
            <>
              <h2 className="text-xs font-medium uppercase tracking-wide text-muted">Submitted file</h2>
              <JobCard analysis={job} onDelete={removeSubmitted} />
              <button
                type="button"
                onClick={leaveResult}
                className="w-full rounded-md border border-line px-3 py-1.5 text-sm hover:bg-surface focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                Analyse another file
              </button>
            </>
          ) : (
            <>
              <DropZone
                onFile={(f) => {
                  setPendingNote(null);
                  choose(f);
                }}
                disabled={uploading}
              />
              {pendingNote && (
                <p role="status" className="rounded-md border border-accent/40 bg-accent/10 px-2 py-1.5 text-xs">
                  {pendingNote}
                </p>
              )}

              {file && (
                <p className="truncate text-sm" title={file.name}>
                  Selected: <span className="font-medium">{file.name}</span>{" "}
                  <span className="text-muted">({formatBytes(file.size)})</span>
                </p>
              )}

              <label className="flex items-start gap-2 text-xs text-muted">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  className="mt-0.5 accent-[rgb(var(--accent))]"
                />
                <span>
                  I agree to send this file to the TruthLens service for analysis. It is stored temporarily and
                  deleted automatically, and is not used for model training.
                </span>
              </label>

              <button
                type="button"
                onClick={submit}
                disabled={!file || !consent || uploading}
                className="w-full rounded-md bg-accent px-3 py-2 text-sm font-semibold text-bg transition-opacity hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg disabled:cursor-not-allowed disabled:opacity-40"
              >
                {uploading ? "Uploading…" : "Analyse media"}
              </button>
              <p role="status" className="sr-only">
                {uploading ? "Uploading file" : ""}
              </p>
            </>
          )}
        </div>
      )}

      {tab === "history" && <HistoryList hiddenIds={loadTransient()} />}

      <SystemStatus />

      <p className="text-[11px] text-muted">
        Results are automated assessments of detected faces: indicative, can be wrong, and not forensic or legal
        proof. Files without a detectable face cannot be scored. Placeholder values are always labelled MOCK.
      </p>
    </main>
  );
}
