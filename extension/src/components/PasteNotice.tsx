import type { PasteFinding } from "../services/analyses";

/** Result of the face/neck seam check (indicator of a pasted face). Never presented as proof. */
export function PasteNotice({ paste }: { paste: PasteFinding }) {
  if (paste.status === "FLAGGED") {
    return (
      <div role="note" aria-label="Pasted-face check" className="space-y-1 rounded-md border border-bad/50 bg-bad/10 px-2 py-1.5 text-xs text-fg">
        <p className="font-semibold text-bad">Possible pasted face</p>
        <p>{paste.message}</p>
        {paste.raisedVerdict && <p className="font-medium">The assessment above was raised because of this finding.</p>}
        <p className="text-muted">Open the “Neck/jaw” view below to see where the mismatch is.</p>
      </div>
    );
  }
  return (
    <p role="note" aria-label="Pasted-face check" className="text-xs text-muted">
      Pasted-face check:{" "}
      {paste.status === "NOT_FLAGGED" ? "no face/neck mismatch found where the neck was visible." : paste.message}
    </p>
  );
}
