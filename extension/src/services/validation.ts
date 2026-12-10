// Basic client-side checks for fast feedback only. The backend re-validates the real file
// content and is the authority (PRD FR-04): never rely on these for security.
const MB = 1024 * 1024;

export const SUPPORTED_EXTENSIONS = ["jpg", "jpeg", "png", "webp", "mp4", "webm", "pdf"] as const;

export const SIZE_LIMITS_MB = { image: 20, video: 100, pdf: 50 } as const;

export const ACCEPT_ATTR = SUPPORTED_EXTENSIONS.map((e) => `.${e}`).join(",");

export type ValidationResult = { ok: true } | { ok: false; message: string };

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot < 0 ? "" : name.slice(dot + 1).toLowerCase();
}

export function validateFile(file: File): ValidationResult {
  if (file.size === 0) return { ok: false, message: "This file is empty." };

  const ext = extensionOf(file.name);
  if (!(SUPPORTED_EXTENSIONS as readonly string[]).includes(ext)) {
    return {
      ok: false,
      message: `Unsupported file type. Choose a JPEG, PNG or WEBP image, an MP4 or WEBM video, or a PDF.`,
    };
  }

  const limitMb = ["mp4", "webm"].includes(ext)
    ? SIZE_LIMITS_MB.video
    : ext === "pdf"
      ? SIZE_LIMITS_MB.pdf
      : SIZE_LIMITS_MB.image;
  if (file.size > limitMb * MB) {
    return { ok: false, message: `This file is too large. The limit for this type is ${limitMb} MB.` };
  }
  return { ok: true };
}
