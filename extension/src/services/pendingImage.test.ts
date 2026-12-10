import { describe, expect, it } from "vitest";
import { MAX_AGE_MS, saveError, saveImage, takePending } from "./pendingImage";

describe("pending image hand-off", () => {
  it("returns a saved image once and then nothing (it is deleted when taken)", async () => {
    await saveImage({ name: "a.png", type: "image/png", blob: new Blob(["abc"]), sourceHost: "e.com" });
    const first = await takePending();
    expect(first).toMatchObject({ kind: "image", name: "a.png", type: "image/png", sourceHost: "e.com" });
    expect((first as { blob: Blob }).blob.size).toBe(3);
    expect(await takePending()).toBeNull();
  });

  it("carries an error message the same way", async () => {
    await saveError("The image could not be downloaded.");
    expect(await takePending()).toMatchObject({ kind: "error", message: "The image could not be downloaded." });
    expect(await takePending()).toBeNull();
  });

  it("ignores and removes entries older than ten minutes", async () => {
    const old = Date.now() - MAX_AGE_MS - 1000;
    await saveImage({ name: "a.png", type: "image/png", blob: new Blob(["x"]), sourceHost: "e.com" }, old);
    expect(await takePending()).toBeNull();
    expect(await takePending()).toBeNull();
  });

  it("keeps only the latest queued item", async () => {
    await saveImage({ name: "first.png", type: "image/png", blob: new Blob(["1"]), sourceHost: "a.com" });
    await saveImage({ name: "second.png", type: "image/png", blob: new Blob(["2"]), sourceHost: "b.com" });
    expect(await takePending()).toMatchObject({ name: "second.png" });
  });
});
