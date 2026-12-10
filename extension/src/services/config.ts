// Build-time configuration. Only non-secret values belong here: the extension
// bundle is readable by anyone who installs it.
export const API_BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8080";
