import { SIZE_LIMITS_MB } from "../services/validation";

export const ALLOWED_IMAGE_TYPES: Record<string, string> = {
  "image/jpeg": "jpg",
  "image/png": "png",
  "image/webp": "webp",
};

export interface FetchDeps {
  fetchImpl: typeof fetch;
  /** Ask the user for access to one origin pattern such as "https://example.com/*". Resolves true if granted. */
  requestOrigin: (pattern: string) => Promise<boolean>;
  maxBytes?: number;
}

export type PreparedImage =
  | { ok: true; blob: Blob; name: string; type: string; sourceHost: string }
  | { ok: false; message: string };

/** Safe file name for a downloaded image: last path segment, safe characters only, extension matching the real type. */
export function fileNameFor(url: URL, type: string): string {
  const ext = ALLOWED_IMAGE_TYPES[type] ?? "img";
  const last = decodeURIComponent(url.pathname.split("/").filter(Boolean).pop() ?? "image");
  const base = last.replace(/\.[A-Za-z0-9]{1,5}$/, "").replace(/[^A-Za-z0-9._-]/g, "_").replace(/^\.+/, "").slice(0, 60);
  return `${base || "image"}.${ext}`;
}

/**
 * Read an image the user right-clicked, entirely in the browser. Only http(s) and data: addresses are accepted; the request
 * carries no cookies and no referrer; type and size are checked here for quick feedback (the backend re-validates the bytes).
 */
export async function prepareImage(srcUrl: string, deps: FetchDeps): Promise<PreparedImage> {
  const maxBytes = deps.maxBytes ?? SIZE_LIMITS_MB.image * 1024 * 1024;
  let url: URL;
  try {
    url = new URL(srcUrl);
  } catch {
    return { ok: false, message: "That image address could not be read." };
  }
  if (!["http:", "https:", "data:"].includes(url.protocol)) {
    return { ok: false, message: "TruthLens can only analyse images from web addresses (http or https) or embedded images." };
  }

  if (url.protocol !== "data:") {
    let granted = false;
    try {
      granted = await deps.requestOrigin(`${url.origin}/*`);
    } catch {
      granted = false;
    }
    if (!granted) {
      return {
        ok: false,
        message: `TruthLens needs your permission to read the image from ${url.hostname}. Right-click the image again and allow it, or save the image and upload it from the popup.`,
      };
    }
  }

  let response: Response;
  try {
    response = await deps.fetchImpl(srcUrl, { credentials: "omit", referrerPolicy: "no-referrer", redirect: "follow" });
  } catch {
    return { ok: false, message: "The image could not be downloaded (the site may block it). Save the image and upload it from the popup." };
  }
  if (!response.ok) {
    return { ok: false, message: `The site refused to serve the image (HTTP ${response.status}). Save it and upload it from the popup.` };
  }

  const type = (response.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (!(type in ALLOWED_IMAGE_TYPES)) {
    return { ok: false, message: "That image is not a supported type. TruthLens analyses JPEG, PNG and WEBP images." };
  }
  const declared = Number(response.headers.get("content-length") ?? 0);
  if (declared > maxBytes) {
    return { ok: false, message: `The image is too large. The limit is ${SIZE_LIMITS_MB.image} MB.` };
  }
  const blob = await response.blob();
  if (blob.size === 0) return { ok: false, message: "The image is empty." };
  if (blob.size > maxBytes) {
    return { ok: false, message: `The image is too large. The limit is ${SIZE_LIMITS_MB.image} MB.` };
  }
  return {
    ok: true,
    blob,
    type,
    name: fileNameFor(url, type),
    sourceHost: url.protocol === "data:" ? "embedded image" : url.hostname,
  };
}
