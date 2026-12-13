import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Analysis, AnalysisItem } from "../services/analyses";
import { ExplanationViewer } from "./ExplanationViewer";

function item(seq: number, score: number | null, withImages: boolean, extra: Partial<AnalysisItem> = {}): AnalysisItem {
  const base = `/api/v1/analyses/a1/items/${seq}/explanations/`;
  return {
    sequenceNumber: seq,
    timestampSeconds: seq * 1.5,
    pageNumber: null,
    truthScore: score,
    confidence: 0.8,
    predictedClass: "MANIPULATED_LIKE",
    note: null,
    explanation: withImages ? { face: base + "face", gradcam: base + "gradcam", attention: base + "attention" } : null,
    ...extra,
  };
}

function analysis(items: AnalysisItem[], mediaType: Analysis["mediaType"] = "VIDEO"): Analysis {
  return {
    requestId: "r", analysisId: "a1", status: "COMPLETED", mediaType, originalFilename: "clip.mp4", fileSize: 1,
    createdAt: "2026-11-16T10:00:00Z", expiresAt: "2026-11-17T10:00:00Z", inferenceMode: "MODEL", modelVersion: "m",
    preprocessingVersion: "p", truthScore: 20, confidence: 0.8, predictedClass: "MANIPULATED_LIKE", riskBand: "HIGH",
    itemsAnalysed: 16, itemsTotal: 300, itemsScored: 12, durationSeconds: null, notice: "n",
    explanationNotice: "Heat maps are model explanations, not proof of manipulation.",
    errorCode: null, failureMessage: null, items, reports: [],
  };
}

const PASTE = { status: "FLAGGED" as const, score: 0.93, assessedItems: 1, flaggedItems: 1, raisedVerdict: true, message: "Face and neck do not match" };
const seamOnly = (seq: number): AnalysisItem =>
  item(seq, 80, true, {
    explanation: { face: `/api/v1/analyses/a1/items/${seq}/explanations/face`, gradcam: null, attention: null,
      seam: `/api/v1/analyses/a1/items/${seq}/explanations/seam` },
  });

describe("ExplanationViewer, pasted-face check", () => {
  it("opens on the neck/jaw map when a paste was flagged, and labels it as a measurement", () => {
    render(<ExplanationViewer analysis={{ ...analysis([item(0, 30, true, { explanation: { face: "/f", gradcam: "/g", attention: "/a", seam: "/s" } })]), paste: PASTE }} />);
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/s"));
    expect(screen.getByText(/Face\/neck mismatch map/)).toBeInTheDocument();
    expect(screen.getByText(/not a model explanation/)).toBeInTheDocument();
  });

  it("offers only the views that exist for an item that has just the mismatch map", () => {
    render(<ExplanationViewer analysis={{ ...analysis([seamOnly(0)], "IMAGE"), paste: PASTE }} />);
    const views = within(screen.getByRole("group", { name: "Choose a view" })).getAllByRole("button");
    expect(views.map((b) => b.textContent)).toEqual(["Original", "Neck/jaw"]);
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/explanations/seam"));
  });

  it("still opens on Grad-CAM when nothing was flagged", () => {
    render(<ExplanationViewer analysis={analysis([item(0, 30, true, { explanation: { face: "/f", gradcam: "/g", attention: "/a", seam: "/s" } })])} />);
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/g"));
  });
});

describe("ExplanationViewer", () => {
  it("renders nothing when no item has explanation images", () => {
    const { container } = render(<ExplanationViewer analysis={analysis([item(0, 40, false)])} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows Grad-CAM first and labels each method accurately", () => {
    render(<ExplanationViewer analysis={analysis([item(0, 30, true)])} />);
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/items/0/explanations/gradcam"));
    expect(screen.getByText(/Grad-CAM · EfficientNet-B0 \(local features\)/)).toBeInTheDocument();
    expect(screen.getByText(/raised the manipulated-like score/)).toBeInTheDocument();
    expect(screen.getByText(/not proof of manipulation/)).toBeInTheDocument();
  });

  it("switches between original, Grad-CAM and attention, and never calls attention Grad-CAM", async () => {
    const user = userEvent.setup();
    render(<ExplanationViewer analysis={analysis([item(0, 30, true)])} />);

    await user.click(screen.getByRole("button", { name: "Attention" }));
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/explanations/attention"));
    expect(screen.getByText(/Attention rollout · ViT-B\/16 \(global features\)/)).toBeInTheDocument();
    expect(screen.getByText(/This is not Grad-CAM/)).toBeInTheDocument();
    expect(screen.getByText(/does not necessarily mean influence/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Original" }));
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/explanations/face"));
    expect(screen.getByText("Original face")).toBeInTheDocument();
  });

  it("lists explained video frames most suspicious first and switches between them", async () => {
    const user = userEvent.setup();
    render(<ExplanationViewer analysis={analysis([item(2, 55, true), item(5, 12, true), item(7, 40, false)])} />);
    const buttons = within(screen.getByRole("group", { name: "Choose an analysed item" })).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["7.5 s · 12", "3.0 s · 55"]); // lowest score first; unexplained frame omitted
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/items/5/"));

    await user.click(buttons[1]);
    expect(screen.getByRole("img")).toHaveAttribute("src", expect.stringContaining("/items/2/"));
  });

  it("labels PDF pages and the single image case", () => {
    const pdf = analysis([item(0, 20, true, { pageNumber: 4, timestampSeconds: null }), item(1, 30, true, { pageNumber: 9, timestampSeconds: null })], "PDF");
    render(<ExplanationViewer analysis={pdf} />);
    expect(screen.getByText("Page 4 · 20")).toBeInTheDocument();
  });

  it("explains a missing image instead of showing a broken one", () => {
    render(<ExplanationViewer analysis={analysis([item(0, 30, true)])} />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByRole("alert")).toHaveTextContent(/no longer available/);
  });

  it("gives the images meaningful alt text", () => {
    render(<ExplanationViewer analysis={analysis([item(0, 30, true)], "IMAGE")} />);
    expect(screen.getByRole("img")).toHaveAccessibleName(/Grad-CAM · EfficientNet-B0 \(local features\) for Image/);
  });

  it("shows a colour legend only for heat-map views", async () => {
    const user = userEvent.setup();
    render(<ExplanationViewer analysis={analysis([item(0, 30, true)])} />);
    expect(screen.getByText("high")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Original" }));
    expect(screen.queryByText("high")).not.toBeInTheDocument();
  });
});
