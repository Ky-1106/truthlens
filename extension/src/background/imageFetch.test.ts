import { describe, expect, it, vi } from "vitest";
import { fileNameFor, prepareImage, type FetchDeps } from "./imageFetch";

function imageResponse(body: BlobPart, type = "image/png", extra: Record<string, string> = {}, ok = true, status = 200) {
  return { ok, status, headers: new Headers({ "content-type": type, ...extra }), blob: async () => new Blob([body]) } as unknown as Response;
}

function deps(over: Partial<FetchDeps> & { response?: Response | Error } = {}) {
  const response = over.response ?? imageResponse("PNGDATA");
  const { response: _ignored, ...rest } = over;
  return {
    fetchImpl: vi.fn(async () => {
      if (response instanceof Error) throw response;
      return response;
    }),
    requestOrigin: vi.fn(async () => true),
    ...rest,
  } as unknown as FetchDeps & { fetchImpl: ReturnType<typeof vi.fn>; requestOrigin: ReturnType<typeof vi.fn> };
}

describe("prepareImage", () => {
  it("fetches an https image without cookies or referrer after asking for that site's permission", async () => {
    const d = deps();
    const r = await prepareImage("https://cdn.example.com/photos/face%20one.JPG?size=large", d);

    expect(d.requestOrigin).toHaveBeenCalledWith("https://cdn.example.com/*"); // per-site, never "all sites"
    expect(d.fetchImpl).toHaveBeenCalledWith(
      "https://cdn.example.com/photos/face%20one.JPG?size=large",
      expect.objectContaining({ credentials: "omit", referrerPolicy: "no-referrer" }),
    );
    expect(r).toMatchObject({ ok: true, type: "image/png", name: "face_one.png", sourceHost: "cdn.example.com" });
  });

  it("does not fetch anything when the user declines the permission", async () => {
    const d = deps({ requestOrigin: vi.fn(async () => false) });
    const r = await prepareImage("https://example.com/a.png", d);
    expect(r).toMatchObject({ ok: false, message: expect.stringContaining("needs your permission to read the image from example.com") });
    expect(d.fetchImpl).not.toHaveBeenCalled();
  });

  it("treats a failing permission request as a refusal", async () => {
    const d = deps({
      requestOrigin: vi.fn(async () => {
        throw new Error("no gesture");
      }),
    });
    expect((await prepareImage("https://example.com/a.png", d)).ok).toBe(false);
    expect(d.fetchImpl).not.toHaveBeenCalled();
  });

  it.each(["javascript:alert(1)", "file:///C:/secret.png", "ftp://example.com/a.png", "blob:https://example.com/123", "chrome://settings", "not a url"])(
    "rejects %s without any network or permission request",
    async (url) => {
      const d = deps();
      expect((await prepareImage(url, d)).ok).toBe(false);
      expect(d.fetchImpl).not.toHaveBeenCalled();
      expect(d.requestOrigin).not.toHaveBeenCalled();
    },
  );

  it("accepts an embedded data: image without needing any permission", async () => {
    const d = deps();
    const r = await prepareImage("data:image/png;base64,iVBORw0KGgo=", d);
    expect(d.requestOrigin).not.toHaveBeenCalled();
    expect(r).toMatchObject({ ok: true, sourceHost: "embedded image" });
  });

  it("rejects unsupported image types such as GIF and SVG", async () => {
    for (const type of ["image/gif", "image/svg+xml", "text/html"]) {
      const r = await prepareImage("https://example.com/x", deps({ response: imageResponse("x", type) }));
      expect(r).toMatchObject({ ok: false, message: expect.stringContaining("not a supported type") });
    }
  });

  it("accepts a content type with parameters", async () => {
    const r = await prepareImage("https://example.com/x", deps({ response: imageResponse("x", "image/webp; charset=binary") }));
    expect(r).toMatchObject({ ok: true, type: "image/webp", name: "x.webp" });
  });

  it("rejects oversized images from the header and from the real size", async () => {
    const byHeader = await prepareImage(
      "https://example.com/x.png",
      deps({ maxBytes: 10, response: imageResponse("x", "image/png", { "content-length": "9999" }) }),
    );
    expect(byHeader).toMatchObject({ ok: false, message: expect.stringContaining("too large") });
    const byBody = await prepareImage("https://example.com/x.png", deps({ maxBytes: 10, response: imageResponse("x".repeat(50)) }));
    expect(byBody).toMatchObject({ ok: false, message: expect.stringContaining("too large") });
  });

  it("rejects empty bodies, HTTP errors and network failures with helpful messages", async () => {
    expect(await prepareImage("https://example.com/x.png", deps({ response: imageResponse("") }))).toMatchObject({
      ok: false,
      message: "The image is empty.",
    });
    expect(await prepareImage("https://example.com/x.png", deps({ response: imageResponse("x", "image/png", {}, false, 403) }))).toMatchObject({
      ok: false,
      message: expect.stringContaining("HTTP 403"),
    });
    expect(await prepareImage("https://example.com/x.png", deps({ response: new TypeError("Failed to fetch") }))).toMatchObject({
      ok: false,
      message: expect.stringContaining("could not be downloaded"),
    });
  });
});

describe("fileNameFor", () => {
  it("never produces a path, hidden file or unsafe characters", () => {
    expect(fileNameFor(new URL("https://e.com/a/b/..%2F..%2F..%2Fetc%2Fpasswd"), "image/png")).not.toMatch(/[\\/]/);
    expect(fileNameFor(new URL("https://e.com/.htaccess"), "image/jpeg")).toBe("htaccess.jpg");
    expect(fileNameFor(new URL("https://e.com/we%20ird%3Cname.gif"), "image/png")).toBe("we_ird_name.png");
    expect(fileNameFor(new URL("https://e.com/"), "image/webp")).toBe("image.webp");
    expect(fileNameFor(new URL("https://e.com/" + "a".repeat(300) + ".png"), "image/png").length).toBeLessThanOrEqual(64);
  });
});
