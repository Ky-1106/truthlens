import { API_BASE_URL } from "./config";

/** Turn a relative API path from the backend into an absolute URL for an <img>. */
export function explanationUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}
