// Popup preferences kept in the browser only (nothing about them is sent to the service).
// Storage can throw (private windows, blocked storage): every function falls back to a safe default.

const KEEP_HISTORY_KEY = "truthlens.keepHistory";
const TRANSIENT_KEY = "truthlens.transientIds";

/** "Keep analyses in History" is on unless the user turned it off. */
export function loadKeepHistory(): boolean {
  try {
    return localStorage.getItem(KEEP_HISTORY_KEY) !== "off";
  } catch {
    return true;
  }
}

export function saveKeepHistory(keep: boolean): void {
  try {
    localStorage.setItem(KEEP_HISTORY_KEY, keep ? "on" : "off");
  } catch {
    /* preference simply isn't remembered */
  }
}

/**
 * Ids of analyses made while History was off. They are deleted from the service when the user leaves the result, and any that were
 * left behind (the popup was closed first) are deleted the next time the popup opens. They are never listed in History meanwhile.
 */
export function loadTransient(): string[] {
  try {
    const raw = localStorage.getItem(TRANSIENT_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function saveTransient(ids: string[]): void {
  try {
    localStorage.setItem(TRANSIENT_KEY, JSON.stringify(ids));
  } catch {
    /* cleanup at next start-up is best effort */
  }
}

export function addTransient(id: string): void {
  const ids = loadTransient();
  if (!ids.includes(id)) saveTransient([...ids, id]);
}

export function removeTransient(id: string): void {
  saveTransient(loadTransient().filter((x) => x !== id));
}
