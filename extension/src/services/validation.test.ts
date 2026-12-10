import { describe, expect, it } from "vitest";
import { validateFile } from "./validation";

const file = (name: string, size = 100) => new File([new Uint8Array(size)], name);

describe("validateFile", () => {
  it.each(["a.jpg", "a.JPEG", "a.png", "a.webp", "a.mp4", "a.webm", "a.pdf"])("accepts %s", (name) => {
    expect(validateFile(file(name)).ok).toBe(true);
  });

  it("rejects GIF (out of scope for V1) and executables", () => {
    expect(validateFile(file("a.gif")).ok).toBe(false);
    expect(validateFile(file("a.exe")).ok).toBe(false);
    expect(validateFile(file("noextension")).ok).toBe(false);
  });

  it("rejects empty files", () => {
    const r = validateFile(file("a.png", 0));
    expect(r.ok).toBe(false);
  });

  it("applies per-type size limits", () => {
    const big = (name: string, mb: number) => {
      const f = file(name, 1);
      Object.defineProperty(f, "size", { value: mb * 1024 * 1024 });
      return f;
    };
    expect(validateFile(big("a.png", 21)).ok).toBe(false);
    expect(validateFile(big("a.png", 20)).ok).toBe(true);
    expect(validateFile(big("a.mp4", 100)).ok).toBe(true);
    expect(validateFile(big("a.pdf", 51)).ok).toBe(false);
  });
});
