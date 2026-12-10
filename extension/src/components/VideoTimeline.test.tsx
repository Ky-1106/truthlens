import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Analysis, AnalysisItem } from "../services/analyses";
import { PageResults, skippedPages } from "./PageResults";
import { VideoTimeline } from "./VideoTimeline";

function frame(seq: number, t: number, score: number | null, cls = "INCONCLUSIVE", explained = false): AnalysisItem {
  return {
    sequenceNumber: seq, timestampSeconds: t, pageNumber: null, truthScore: score, confidence: score === null ? 0 : 0.8,
    predictedClass: score === null ? "INCONCLUSIVE" : cls, note: score === null ? "No face detected" : null,
    explanation: explained ? { face: "/f", gradcam: "/g", attention: "/a" } : null,
  };
}

function page(seq: number, p: number, score: number | null, cls = "INCONCLUSIVE", explained = false): AnalysisItem {
  return { ...frame(seq, 0, score, cls, explained), timestampSeconds: null, pageNumber: p };
}

function analysis(items: AnalysisItem[], over: Partial<Analysis> = {}): Analysis {
  return {
    requestId: "r", analysisId: "a1", status: "COMPLETED", mediaType: "VIDEO", originalFilename: "clip.mp4", fileSize: 1,
    createdAt: "2026-11-16T10:00:00Z", expiresAt: "2026-11-17T10:00:00Z", inferenceMode: "MODEL", modelVersion: "m",
    preprocessingVersion: "p", truthScore: 30, confidence: 0.8, predictedClass: "MANIPULATED_LIKE", riskBand: "HIGH",
    itemsAnalysed: items.length, itemsTotal: 300, itemsScored: items.filter((i) => i.truthScore !== null).length,
    durationSeconds: 10, notice: "n", explanationNotice: null, errorCode: null, failureMessage: null, items, reports: [], ...over,
  };
}

describe("VideoTimeline", () => {
  const items = [frame(0, 0, 80, "REAL_LIKE"), frame(1, 2.5, 10, "MANIPULATED_LIKE", true), frame(2, 5, null), frame(3, 10, 50)];

  it("places each frame on the time axis proportionally to its timestamp", () => {
    render(<VideoTimeline analysis={analysis(items)} selectedSequence={null} onSelect={() => {}} />);
    const markers = screen.getAllByRole("button", { name: /^Frame at/ });
    expect(markers).toHaveLength(4);
    expect(markers.map((m) => (m as HTMLElement).style.left)).toEqual(["0%", "25%", "50%", "100%"]);
    expect(within(screen.getByRole("region", { name: "Video timeline" })).getAllByText("10.0 s").length).toBeGreaterThan(0); // axis end = video length
  });

  it("describes unscored frames honestly and marks the most suspicious one", () => {
    render(<VideoTimeline analysis={analysis(items)} selectedSequence={null} onSelect={() => {}} />);
    expect(screen.getByRole("button", { name: /Frame at 5.0 s: not scored \(No face detected\)/ })).toBeInTheDocument();
    const worst = screen.getByRole("button", { name: /Frame at 2.5 s.*most suspicious frame/ });
    expect(worst).toHaveAccessibleName(/heat maps available/);
  });

  it("reports the selected frame and calls onSelect when a marker or a suspicious-frame row is clicked", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const { rerender } = render(<VideoTimeline analysis={analysis(items)} selectedSequence={null} onSelect={onSelect} />);
    expect(screen.getByRole("status")).toHaveTextContent("Select a frame");

    await user.click(screen.getByRole("button", { name: /Frame at 0.0 s/ }));
    expect(onSelect).toHaveBeenCalledWith(0);

    await user.click(within(screen.getByText("Most suspicious frames").parentElement as HTMLElement).getAllByRole("button")[0]);
    expect(onSelect).toHaveBeenLastCalledWith(1); // lowest score first

    rerender(<VideoTimeline analysis={analysis(items)} selectedSequence={3} onSelect={onSelect} />);
    expect(screen.getByRole("status")).toHaveTextContent("Frame at 10.0 s: authenticity score 50");
    expect(screen.getByRole("status")).toHaveTextContent("only made for the most suspicious frames");
  });

  it("lists suspicious frames lowest score first and never includes unscored frames", () => {
    render(<VideoTimeline analysis={analysis(items)} selectedSequence={null} onSelect={() => {}} />);
    const rows = within(screen.getByText("Most suspicious frames").parentElement as HTMLElement).getAllByRole("button");
    expect(rows.map((r) => r.textContent)).toEqual([
      "2.5 sscore 10 · Manipulated-like", "10.0 sscore 50 · Inconclusive", "0.0 sscore 80 · No manipulation detected",
    ]);
  });

  it("falls back to the last timestamp when the duration is unknown, and renders nothing without timestamps", () => {
    render(<VideoTimeline analysis={analysis(items, { durationSeconds: null })} selectedSequence={null} onSelect={() => {}} />);
    expect(screen.getAllByText("10.0 s").length).toBeGreaterThan(0);
    const { container } = render(<VideoTimeline analysis={analysis([page(0, 1, 50)])} selectedSequence={null} onSelect={() => {}} />);
    expect(container.querySelector('section[aria-label="Video timeline"]')).toBeNull();
  });

  it("includes a legend that distinguishes unscored frames", () => {
    render(<VideoTimeline analysis={analysis(items)} selectedSequence={null} onSelect={() => {}} />);
    const legend = screen.getByRole("list", { name: "Timeline legend" });
    expect(legend).toHaveTextContent("No face / not scored");
    expect(legend).toHaveTextContent("Manipulated-like");
  });
});

describe("PageResults", () => {
  const pdf = (items: AnalysisItem[], total = 12) => analysis(items, { mediaType: "PDF", originalFilename: "d.pdf", itemsTotal: total, durationSeconds: null });

  it("computes which pages were not analysed", () => {
    expect(skippedPages([1, 2, 3, 4, 5, 7, 8, 9, 10, 12], 12)).toEqual([6, 11]);
    expect(skippedPages([1, 2], null)).toEqual([]);
    expect(skippedPages([1, 2, 3], 3)).toEqual([]);
  });

  it("states coverage, skipped pages and the face-only limitation", () => {
    const items = [page(0, 1, null), page(1, 2, 20, "MANIPULATED_LIKE", true), page(2, 4, null)];
    render(<PageResults analysis={pdf(items, 5)} selectedSequence={null} onSelect={() => {}} />);
    expect(screen.getByText(/3 of 5 pages analysed \(1 with a detectable face\)\. Not analysed: 3, 5\./)).toBeInTheDocument();
    expect(screen.getAllByText("No face detected, not scored")).toHaveLength(2);
    expect(screen.getByText("score 20 · Manipulated-like")).toBeInTheDocument();
    expect(screen.getByText(/signatures and document provenance are not verified/)).toBeInTheDocument();
  });

  it("offers heat maps only for pages that have them and reports the choice", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<PageResults analysis={pdf([page(0, 1, null), page(1, 2, 20, "MANIPULATED_LIKE", true)])} selectedSequence={1} onSelect={onSelect} />);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    const btn = screen.getByRole("button", { name: "View heat maps for page 2" });
    expect(btn).toHaveAttribute("aria-pressed", "true");
    await user.click(btn);
    expect(onSelect).toHaveBeenCalledWith(1);
  });
});
