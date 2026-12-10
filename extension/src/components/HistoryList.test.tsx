import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HistoryList } from "./HistoryList";

function job(id: string, name: string, mediaType: "IMAGE" | "VIDEO" | "PDF", over: Record<string, unknown> = {}) {
  return {
    requestId: "r", analysisId: id, status: "COMPLETED", mediaType, originalFilename: name, fileSize: 2048,
    createdAt: "2026-11-16T10:00:00Z", expiresAt: "2026-11-17T10:00:00Z", inferenceMode: "MODEL", modelVersion: "m",
    preprocessingVersion: "p", truthScore: 30, confidence: 0.8, predictedClass: "MANIPULATED_LIKE", riskBand: "HIGH",
    itemsAnalysed: 1, itemsTotal: 1, itemsScored: 1, durationSeconds: null, notice: null, explanationNotice: null,
    errorCode: null, failureMessage: null, items: null, reports: [], ...over,
  };
}

const LIST = [job("a1", "photo.png", "IMAGE"), job("v1", "clip.mp4", "VIDEO"), job("p1", "doc.pdf", "PDF")];
let fetchMock: ReturnType<typeof vi.fn>;

const ok = (body: unknown, status = 200) => ({ ok: true, status, json: async () => body, headers: new Headers() });

beforeEach(() => {
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "DELETE") return ok({}, 204);
    if (/\/analyses\/[a-z0-9]+$/.test(url)) {
      const id = url.split("/").pop()!;
      const found = LIST.find((j) => j.analysisId === id)!;
      return ok({ ...found, items: [], reports: id === "v1" ? [{ format: "pdf", generatedAt: "2026-11-16T10:30:00Z", sizeBytes: 90_000, sha256: "c".repeat(64) }] : [] });
    }
    return ok(LIST);
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("HistoryList", () => {
  it("lists analyses and filters them by media type", async () => {
    const user = userEvent.setup();
    render(<HistoryList />);
    expect(await screen.findByText("photo.png")).toBeInTheDocument();
    expect(screen.getByText("clip.mp4")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Videos" }));
    expect(screen.queryByText("photo.png")).not.toBeInTheDocument();
    expect(screen.getByText("clip.mp4")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "PDFs" }));
    expect(screen.getByText("doc.pdf")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "PDFs" })).toHaveAttribute("aria-pressed", "true");
  });

  it("says so when a filter has no matches", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async () => ok([job("a1", "photo.png", "IMAGE")]));
    render(<HistoryList />);
    await screen.findByText("photo.png");
    await user.click(screen.getByRole("button", { name: "Videos" }));
    expect(screen.getByText("No analyses of this type.")).toBeInTheDocument();
  });

  it("opens the full result of a past analysis, with its report panel, and goes back", async () => {
    const user = userEvent.setup();
    render(<HistoryList />);
    await screen.findByText("clip.mp4");

    await user.click(screen.getByRole("button", { name: "View details of clip.mp4" }));

    const detail = await screen.findByRole("region", { name: "Analysis detail" });
    expect(within(detail).getByText("clip.mp4")).toBeInTheDocument();
    expect(within(detail).getByRole("button", { name: "Download PDF report" })).toBeInTheDocument();
    expect(within(detail).getByRole("list", { name: "Stored reports" })).toHaveTextContent("SHA-256 cccccccccccc…"); // report already generated
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/v1/analyses/v1"))).toBe(true);

    await user.click(screen.getByRole("button", { name: /Back to history/ }));
    expect(await screen.findByText("photo.png")).toBeInTheDocument();
  });

  it("deleting from the detail view returns to a history without that analysis", async () => {
    const user = userEvent.setup();
    render(<HistoryList />);
    await screen.findByText("photo.png");
    await user.click(screen.getByRole("button", { name: "View details of photo.png" }));
    const detail = await screen.findByRole("region", { name: "Analysis detail" });

    await user.click(within(detail).getByRole("button", { name: "Delete photo.png" }));

    expect(await screen.findByText("clip.mp4")).toBeInTheDocument();
    expect(screen.queryByText("photo.png")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true);
  });

  it("shows an actionable message when the detail cannot be loaded", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string) =>
      /\/analyses\/a1$/.test(url)
        ? { ok: false, status: 404, json: async () => ({ code: "ANALYSIS_NOT_FOUND", message: "No analysis was found with that id." }), headers: new Headers() }
        : ok(LIST));
    render(<HistoryList />);
    await screen.findByText("photo.png");
    await user.click(screen.getByRole("button", { name: "View details of photo.png" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No analysis was found");
    expect(screen.getByText("photo.png")).toBeInTheDocument(); // stays on the list
  });
});
