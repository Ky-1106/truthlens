import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEventModule from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { saveError, saveImage } from "../services/pendingImage";
import { App } from "./App";

const userEvent = userEventModule;

const HEALTH = {
  requestId: "r1",
  status: "UP",
  service: "truthlens-backend",
  version: "0.1.0",
  aiService: { status: "UP", modelLoaded: false },
  timestamp: "2026-11-14T00:00:00Z",
};

const JOB = {
  requestId: "r2",
  analysisId: "11111111-1111-1111-1111-111111111111",
  status: "QUEUED",
  mediaType: "IMAGE",
  originalFilename: "photo.png",
  fileSize: 2048,
  createdAt: "2026-11-14T10:00:00Z",
  expiresAt: "2026-11-15T10:00:00Z",
  inferenceMode: null,
  modelVersion: null,
  preprocessingVersion: null,
  truthScore: null,
  confidence: null,
  predictedClass: null,
  riskBand: null,
  itemsAnalysed: null,
  itemsTotal: null,
  itemsScored: null,
  durationSeconds: null,
  notice: null,
  explanationNotice: null,
  errorCode: null,
  failureMessage: null,
  items: null,
  reports: [],
};

const MOCK_DONE = {
  ...JOB,
  status: "COMPLETED",
  mediaType: "VIDEO",
  originalFilename: "clip.mp4",
  inferenceMode: "MOCK",
  truthScore: 41.4,
  itemsAnalysed: 2,
  itemsTotal: 30,
  notice: "MOCK RESULT: placeholder values produced to test service communication.",
  items: [
    { sequenceNumber: 0, timestampSeconds: 0, pageNumber: null, truthScore: 60, confidence: 0, predictedClass: "INCONCLUSIVE", note: null, explanation: null },
    { sequenceNumber: 1, timestampSeconds: 1.5, pageNumber: null, truthScore: 23, confidence: 0, predictedClass: "INCONCLUSIVE", note: null, explanation: null },
  ],
};

const MODEL_DONE = {
  ...JOB,
  status: "COMPLETED",
  mediaType: "VIDEO",
  originalFilename: "clip.mp4",
  inferenceMode: "MODEL",
  truthScore: 18.2,
  confidence: 0.82,
  predictedClass: "MANIPULATED_LIKE",
  riskBand: "HIGH",
  itemsAnalysed: 16,
  itemsTotal: 300,
  itemsScored: 12,
  notice: "Automated assessment of detected faces.",
  items: null,
};

const MODEL_REAL = {
  ...MODEL_DONE,
  originalFilename: "clip.mp4",
  truthScore: 86,
  confidence: 0.86,
  predictedClass: "REAL_LIKE",
  riskBand: "LOW",
  itemsAnalysed: 16,
  itemsTotal: 837,
  itemsScored: 15,
};

function ok(body: unknown) {
  return { ok: true, status: 200, json: async () => body };
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/api/v1/health")) return ok(HEALTH);
    if (url.endsWith("/api/v1/analyses") && init?.method === "POST") return ok(JOB);
    if (url.includes("/api/v1/analyses")) return ok([]);
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

function chooseFile(name: string, type = "image/png") {
  const input = screen.getByLabelText("Media file") as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["abc"], name, { type })] } });
}

describe("popup App", () => {
  it("shows service status when the backend responds", async () => {
    render(<App />);
    expect(await screen.findByText("Not available yet")).toBeInTheDocument();
    expect(screen.getAllByText("UP")).toHaveLength(2);
  });

  it("shows an actionable error when the backend is unreachable", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<App />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
  });

  it("keeps Analyse disabled until a valid file is chosen and consent is given", async () => {
    const user = userEvent.setup();
    render(<App />);
    const button = screen.getByRole("button", { name: "Analyse media" });
    expect(button).toBeDisabled();

    chooseFile("photo.png");
    expect(await screen.findByText("photo.png")).toBeInTheDocument();
    expect(button).toBeDisabled(); // still no consent

    await user.click(screen.getByRole("checkbox"));
    expect(button).toBeEnabled();
  });

  it("rejects an unsupported file locally with a clear message", async () => {
    render(<App />);
    chooseFile("animation.gif", "image/gif");
    expect(await screen.findByRole("alert")).toHaveTextContent(/Unsupported file type/);
    expect(screen.getByRole("button", { name: "Analyse media" })).toBeDisabled();
  });

  it("pre-selects an image sent from the right-click menu but never submits it by itself", async () => {
    await saveImage({ name: "face.png", type: "image/png", blob: new Blob(["abc"]), sourceHost: "news.example.com" });
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("face.png")).toBeInTheDocument();
    expect(await screen.findByText(/Image from news.example.com/)).toBeInTheDocument();
    const analyse = screen.getByRole("button", { name: "Analyse media" });
    expect(analyse).toBeDisabled(); // consent has not been given
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false); // nothing uploaded

    await user.click(screen.getByRole("checkbox"));
    expect(analyse).toBeEnabled();
  });

  it("shows why an image from the right-click menu could not be read", async () => {
    await saveError("TruthLens needs your permission to read the image from example.com.");
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("needs your permission to read the image from example.com");
    expect(screen.getByRole("button", { name: "Analyse media" })).toBeDisabled();
  });

  it("applies the normal file checks to an image from the menu", async () => {
    await saveImage({ name: "empty.png", type: "image/png", blob: new Blob([]), sourceHost: "e.com" });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/empty/i);
  });

  it("shows a mock result with an unmistakable MOCK warning and no real-score wording", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") return ok(MOCK_DONE);
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    expect(await screen.findByText("MOCK")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/MOCK RESULT/);
    expect(screen.getByRole("note").textContent?.match(/MOCK RESULT/g)).toHaveLength(1); // no duplicated prefix
    expect(screen.getByRole("note")).toHaveTextContent(/Do not use this value/);
    expect(screen.getByText(/Placeholder value \(not a real score\)/)).toBeInTheDocument();
    expect(screen.queryByText(/AI authenticity score/)).not.toBeInTheDocument();
    expect(screen.getByText("Coverage: 2 of 30 frames analysed")).toBeInTheDocument();
    expect(screen.getByText("Frame-level results")).toBeInTheDocument();
  });

  it("shows a real model result with assessment, risk, confidence and face coverage", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") return ok(MODEL_DONE);
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    expect(await screen.findByText(/AI authenticity score/)).toBeInTheDocument();
    expect(screen.getByText("Manipulated-like")).toBeInTheDocument();
    expect(screen.getByText(/Manipulation risk: high/)).toBeInTheDocument();
    expect(screen.getByText(/Model confidence: 82%/)).toBeInTheDocument();
    expect(screen.getByText("Coverage: 16 of 300 frames analysed, 12 with a usable face")).toBeInTheDocument();
    expect(screen.queryByText("MOCK")).not.toBeInTheDocument();
  });

  it("never presents a clean result as proof of authenticity", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") return ok(MODEL_REAL);
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    expect(await screen.findByText("No manipulation detected")).toBeInTheDocument();
    expect(screen.queryByText(/Real-like/)).not.toBeInTheDocument(); // the old wording must be gone everywhere
    const note = screen.getAllByRole("note").find((n) => /Read this result with care/.test(n.textContent ?? ""))!;
    expect(note).toHaveTextContent(/trained on Celeb-DF and RTFS-10K face swaps/);
    expect(note).toHaveTextContent(/can miss newer, higher-quality or differently made deepfakes/);
    expect(note).toHaveTextContent(/is not proof that the media is authentic/);
  });

  it("shows the training-data caveat on a manipulated verdict too, without the not-proof line", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") return ok(MODEL_DONE);
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    const note = (await screen.findAllByRole("note")).find((n) => /Read this result with care/.test(n.textContent ?? ""))!;
    expect(note).toHaveTextContent(/trained on Celeb-DF and RTFS-10K/);
    expect(note).not.toHaveTextContent(/not proof that the media is authentic/);
  });

  it("explains an unscorable file instead of forcing a verdict", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST")
        return ok({ ...MODEL_DONE, truthScore: null, confidence: 0, predictedClass: "INCONCLUSIVE", riskBand: null, itemsScored: 0 });
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    expect(await screen.findByText(/No face was detected/)).toBeInTheDocument();
    expect(screen.getByText(/not the same as authentic/)).toBeInTheDocument();
    expect(screen.queryByText(/AI authenticity score/)).not.toBeInTheDocument();
  });

  it("shows the failure reason when analysis fails", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST")
        return ok({ ...JOB, status: "FAILED", errorCode: "CORRUPTED_MEDIA", failureMessage: "The video could not be decoded." });
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("clip.mp4", "video/mp4");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));
    expect(await screen.findByText("The video could not be decoded.")).toBeInTheDocument();
    expect(screen.queryByText(/AI authenticity score:|not a real score/)).not.toBeInTheDocument(); // no score line for a failed job
  });

  it("uploads and shows an honest queued state with no score", async () => {
    const user = userEvent.setup();
    render(<App />);
    chooseFile("photo.png");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));

    expect(await screen.findByText("Queued")).toBeInTheDocument();
    expect(screen.getByText("Waiting in the queue…")).toBeInTheDocument();
    expect(screen.queryByText(/authenticity score/i)).not.toBeInTheDocument();

    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect((post![1].body as FormData).get("consent")).toBe("true");
  });

  it("shows the backend's error message when the upload is rejected", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        return { ok: false, status: 415, json: async () => ({ code: "UNSUPPORTED_MEDIA_TYPE", message: "The file extension does not match its content." }) };
      }
      return url.endsWith("/health") ? ok(HEALTH) : ok([]);
    });
    render(<App />);
    chooseFile("photo.png");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Analyse media" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("does not match its content");
  });

  it("lists history and deletes an analysis", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") return { ok: true, status: 204, json: async () => ({}) };
      if (url.includes("/api/v1/analyses")) return ok([JOB]);
      return ok(HEALTH);
    });
    render(<App />);
    await user.click(screen.getByRole("tab", { name: "History" }));
    expect(await screen.findByText("photo.png")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete photo.png" }));
    await waitFor(() => expect(screen.queryByText("photo.png")).not.toBeInTheDocument());
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true);
  });

  it("toggles the light theme", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Switch to light theme" }));
    expect(document.documentElement.classList.contains("light")).toBe(true);
  });

  describe("History preference", () => {
    const methods = () => fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${String(url).replace(/^https?:\/\/[^/]+/, "")}`);
    const submitPhoto = async (user: ReturnType<typeof userEvent.setup>) => {
      chooseFile("photo.png");
      await user.click(screen.getByRole("checkbox"));
      await user.click(screen.getByRole("button", { name: "Analyse media" }));
      await screen.findByText("Queued");
    };

    beforeEach(() => localStorage.clear());
    afterEach(() => localStorage.clear());

    it("is on by default and keeps the analysis when the result is left", async () => {
      const user = userEvent.setup();
      render(<App />);
      expect(screen.getByRole("switch", { name: "Keep analyses in History" })).toHaveAttribute("aria-checked", "true");
      await submitPhoto(user);
      await user.click(screen.getByRole("button", { name: "Analyse another file" }));
      expect(methods().some((m) => m.startsWith("DELETE"))).toBe(false);
    });

    it("when off, deletes the result from the service as soon as the user leaves it", async () => {
      const user = userEvent.setup();
      render(<App />);
      await user.click(screen.getByRole("switch", { name: "Keep analyses in History" }));
      expect(screen.getByRole("note")).toHaveTextContent("History is off");
      await submitPhoto(user);
      expect(JSON.parse(localStorage.getItem("truthlens.transientIds") ?? "[]")).toEqual([JOB.analysisId]);

      await user.click(screen.getByRole("button", { name: "Analyse another file" }));
      await waitFor(() => expect(methods()).toContain(`DELETE /api/v1/analyses/${JOB.analysisId}`));
      await waitFor(() => expect(localStorage.getItem("truthlens.transientIds")).toBe("[]"));
    });

    it("remembers the choice and never lists a result made while it was off, even if its deletion has not succeeded yet", async () => {
      const user = userEvent.setup();
      fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
        if (url.endsWith("/api/v1/analyses") && init?.method === "POST") return ok(JOB);
        if (init?.method === "DELETE") return { ok: false, status: 503, json: async () => ({ code: "UNAVAILABLE", message: "down" }) };
        if (url.includes("/api/v1/analyses")) return ok([JOB]); // the service still knows the analysis (its delete failed)
        return ok(HEALTH);
      });
      const first = render(<App />);
      await user.click(screen.getByRole("switch", { name: "Keep analyses in History" }));
      await submitPhoto(user);
      first.unmount();

      localStorage.setItem("truthlens.transientIds", JSON.stringify([JOB.analysisId])); // popup closed before leaving the result
      fetchMock.mockClear();
      render(<App />);
      expect(screen.getByRole("switch", { name: "Keep analyses in History" })).toHaveAttribute("aria-checked", "false");
      await user.click(screen.getByRole("tab", { name: "History" }));
      expect(await screen.findByText(/No analyses yet/)).toBeInTheDocument();
      expect(screen.queryByText("photo.png")).not.toBeInTheDocument();
    });

    it("deletes analyses left behind by a closed popup the next time it opens", async () => {
      localStorage.setItem("truthlens.keepHistory", "off");
      localStorage.setItem("truthlens.transientIds", JSON.stringify(["left-1", "left-2"]));
      render(<App />);
      await waitFor(() => {
        expect(methods()).toContain("DELETE /api/v1/analyses/left-1");
        expect(methods()).toContain("DELETE /api/v1/analyses/left-2");
      });
      await waitFor(() => expect(localStorage.getItem("truthlens.transientIds")).toBe("[]"));
    });

    it("keeps a result that is on screen when the user turns History back on", async () => {
      const user = userEvent.setup();
      render(<App />);
      await user.click(screen.getByRole("switch", { name: "Keep analyses in History" }));
      await submitPhoto(user);
      await user.click(screen.getByRole("switch", { name: "Keep analyses in History" }));
      expect(JSON.parse(localStorage.getItem("truthlens.transientIds") ?? "[]")).toEqual([]);
      await user.click(screen.getByRole("button", { name: "Analyse another file" }));
      expect(methods().some((m) => m.startsWith("DELETE"))).toBe(false);
    });
  });
});
