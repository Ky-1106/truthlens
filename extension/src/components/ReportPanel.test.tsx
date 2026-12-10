import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Analysis } from "../services/analyses";
import * as reports from "../services/reports";
import { ReportPanel } from "./ReportPanel";

function analysis(over: Partial<Analysis> = {}): Analysis {
  return {
    requestId: "r", analysisId: "11111111-2222-3333-4444-555555555555", status: "COMPLETED", mediaType: "VIDEO",
    originalFilename: "clip.mp4", fileSize: 1, createdAt: "2026-11-16T10:00:00Z", expiresAt: "2026-11-17T10:00:00Z",
    inferenceMode: "MODEL", modelVersion: "m", preprocessingVersion: "p", truthScore: 20, confidence: 0.8,
    predictedClass: "MANIPULATED_LIKE", riskBand: "HIGH", itemsAnalysed: 16, itemsTotal: 300, itemsScored: 12,
    durationSeconds: 10, notice: null, explanationNotice: null, errorCode: null, failureMessage: null, items: [], reports: [],
    ...over,
  };
}

beforeEach(() => vi.restoreAllMocks());

describe("ReportPanel", () => {
  it("is hidden until the analysis has completed", () => {
    for (const status of ["QUEUED", "PROCESSING", "FAILED"] as const) {
      const { container, unmount } = render(<ReportPanel analysis={analysis({ status })} />);
      expect(container).toBeEmptyDOMElement();
      unmount();
    }
  });

  it("downloads a PDF, saves it with the server's file name and lists the stored report", async () => {
    const user = userEvent.setup();
    const blob = new Blob(["%PDF-1.7 test"]);
    const download = vi.spyOn(reports, "downloadReport").mockResolvedValue({ blob, filename: "truthlens-report-11111111.pdf", sha256: "a".repeat(64) });
    const save = vi.spyOn(reports, "saveBlob").mockImplementation(() => {});
    render(<ReportPanel analysis={analysis()} />);

    await user.click(screen.getByRole("button", { name: "Download PDF report" }));

    expect(download).toHaveBeenCalledWith("11111111-2222-3333-4444-555555555555", "pdf");
    expect(save).toHaveBeenCalledWith(blob, "truthlens-report-11111111.pdf");
    expect(await screen.findByText(/PDF report downloaded as truthlens-report-11111111.pdf/)).toBeInTheDocument();
    const stored = screen.getByRole("list", { name: "Stored reports" });
    expect(stored).toHaveTextContent("PDF");
    expect(stored).toHaveTextContent("SHA-256 aaaaaaaaaaaa…");
  });

  it("supports the JSON export too", async () => {
    const user = userEvent.setup();
    const download = vi.spyOn(reports, "downloadReport").mockResolvedValue({ blob: new Blob(["{}"]), filename: "r.json", sha256: null });
    vi.spyOn(reports, "saveBlob").mockImplementation(() => {});
    render(<ReportPanel analysis={analysis()} />);
    await user.click(screen.getByRole("button", { name: "Download JSON report" }));
    expect(download).toHaveBeenCalledWith(expect.any(String), "json");
  });

  it("shows the backend's reason when a report cannot be made, and stays usable", async () => {
    const user = userEvent.setup();
    const { ApiError } = await import("../services/http");
    vi.spyOn(reports, "downloadReport").mockRejectedValue(new ApiError("REPORT_NOT_AVAILABLE", "A report is only available once the analysis has completed successfully.", 409));
    const save = vi.spyOn(reports, "saveBlob");
    render(<ReportPanel analysis={analysis()} />);

    await user.click(screen.getByRole("button", { name: "Download PDF report" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("only available once the analysis has completed");
    expect(save).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Download PDF report" })).toBeEnabled();
  });

  it("disables the buttons while a report is being prepared", async () => {
    const user = userEvent.setup();
    let release!: (v: reports.DownloadedReport) => void;
    vi.spyOn(reports, "downloadReport").mockReturnValue(new Promise((res) => { release = res; }));
    vi.spyOn(reports, "saveBlob").mockImplementation(() => {});
    render(<ReportPanel analysis={analysis()} />);

    await user.click(screen.getByRole("button", { name: "Download PDF report" }));
    expect(screen.getByRole("button", { name: "Preparing PDF…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download JSON report" })).toBeDisabled();

    release({ blob: new Blob(["x"]), filename: "r.pdf", sha256: null });
    await waitFor(() => expect(screen.getByRole("button", { name: "Download PDF report" })).toBeEnabled());
  });

  it("lists reports that already exist and deletes them on request", async () => {
    const user = userEvent.setup();
    const del = vi.spyOn(reports, "deleteReport").mockResolvedValue();
    render(<ReportPanel analysis={analysis({ reports: [{ format: "pdf", generatedAt: "2026-11-16T10:05:00Z", sizeBytes: 120_000, sha256: "b".repeat(64) }] })} />);
    expect(screen.getByRole("list", { name: "Stored reports" })).toHaveTextContent("SHA-256 bbbbbbbbbbbb…");

    await user.click(screen.getByRole("button", { name: "Delete stored report" }));

    expect(del).toHaveBeenCalledWith("11111111-2222-3333-4444-555555555555");
    expect(await screen.findByText(/Stored report files were deleted/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Stored reports" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete stored report" })).not.toBeInTheDocument();
  });

  it("states that the report is not forensic or legal proof", () => {
    render(<ReportPanel analysis={analysis()} />);
    expect(screen.getByText(/not forensic or legal proof/)).toBeInTheDocument();
  });
});
