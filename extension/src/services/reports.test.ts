import { afterEach, describe, expect, it, vi } from "vitest";
import { deleteReport, downloadReport, saveBlob } from "./reports";

afterEach(() => vi.unstubAllGlobals());

function response(body: BlobPart, headers: Record<string, string>) {
  return { ok: true, status: 200, headers: new Headers(headers), blob: async () => new Blob([body]) };
}

describe("report service", () => {
  it("requests the chosen format and reads file name and hash from the headers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      response("%PDF-1.7", { "Content-Disposition": 'attachment; filename="truthlens-report-ab12cd34.pdf"', "X-Report-Sha256": "f".repeat(64) }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const file = await downloadReport("a/b", "pdf");

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/v1\/analyses\/a%2Fb\/report\?format=pdf$/); // id is encoded
    expect(file.filename).toBe("truthlens-report-ab12cd34.pdf");
    expect(file.sha256).toBe("f".repeat(64));
    expect(file.blob.size).toBe(8);
  });

  it("falls back to a sensible file name when the header is missing", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response("{}", {})));
    const file = await downloadReport("x", "json");
    expect(file.filename).toBe("truthlens-report.json");
    expect(file.sha256).toBeNull();
  });

  it("surfaces structured errors (409 before completion)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: false, status: 409, headers: new Headers(),
      json: async () => ({ code: "REPORT_NOT_AVAILABLE", message: "Not completed yet.", requestId: "r1" }),
    }));
    await expect(downloadReport("x", "pdf")).rejects.toMatchObject({ code: "REPORT_NOT_AVAILABLE", status: 409 });
  });

  it("deletes with the DELETE verb", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 204, headers: new Headers() });
    vi.stubGlobal("fetch", fetchMock);
    await deleteReport("abc");
    expect(fetchMock.mock.calls[0][1].method).toBe("DELETE");
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/analyses\/abc\/report$/);
  });

  it("saves a blob through a temporary download link and cleans it up", () => {
    const create = vi.fn().mockReturnValue("blob:fake");
    const revoke = vi.fn();
    vi.stubGlobal("URL", { createObjectURL: create, revokeObjectURL: revoke });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    vi.useFakeTimers();

    saveBlob(new Blob(["x"]), "report.pdf");

    expect(create).toHaveBeenCalled();
    expect(click).toHaveBeenCalledOnce();
    expect(document.querySelector("a[download]")).toBeNull(); // link removed right after the click
    vi.advanceTimersByTime(10_000);
    expect(revoke).toHaveBeenCalledWith("blob:fake");
    vi.useRealTimers();
    click.mockRestore();
  });
});
