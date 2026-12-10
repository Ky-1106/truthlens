import { afterEach, describe, expect, it, vi } from "vitest";
import { createAnalysis, deleteAnalysis } from "./analyses";
import { ApiError, ApiUnreachableError, describeError } from "./http";

afterEach(() => vi.unstubAllGlobals());

describe("analyses API client", () => {
  it("posts multipart form data with the file and consent", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ analysisId: "a1", status: "QUEUED" }) });
    vi.stubGlobal("fetch", fetchMock);

    const result = await createAnalysis(new File(["x"], "p.png"), true);

    expect(result.analysisId).toBe("a1");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/v1\/analyses$/);
    expect(init.method).toBe("POST");
    const form = init.body as FormData;
    expect(form.get("consent")).toBe("true");
    expect((form.get("file") as File).name).toBe("p.png");
  });

  it("maps a structured backend error to ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 415,
        json: async () => ({ code: "UNSUPPORTED_MEDIA_TYPE", message: "Unsupported file.", requestId: "r1" }),
      }),
    );
    await expect(createAnalysis(new File(["x"], "p.png"), true)).rejects.toMatchObject({
      code: "UNSUPPORTED_MEDIA_TYPE",
      status: 415,
      requestId: "r1",
    });
  });

  it("explains a plain-text 403 (backend CORS rejection) instead of a generic failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 403, json: async () => { throw new Error("not json"); } }),
    );
    await expect(createAnalysis(new File(["x"], "p.png"), true)).rejects.toMatchObject({
      status: 403,
      message: expect.stringContaining("CORS_ALLOWED_ORIGINS"),
    });
  });

  it("falls back to a generic error for non-JSON failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 502, json: async () => { throw new Error("html"); } }),
    );
    await expect(deleteAnalysis("x")).rejects.toBeInstanceOf(ApiError);
  });

  it("reports an unreachable backend", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(deleteAnalysis("x")).rejects.toBeInstanceOf(ApiUnreachableError);
  });

  it("never leaks unknown error details to the user", () => {
    expect(describeError(new Error("stack trace at C:\\secret"))).toBe("Something went wrong. Please try again.");
  });
});
