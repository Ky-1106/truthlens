import { ApiUnreachableError, request } from "./http";

export { ApiUnreachableError };

export interface HealthResponse {
  requestId: string;
  status: "UP" | "DEGRADED" | "DOWN";
  service: string;
  version: string;
  aiService: { status: "UP" | "DOWN"; modelLoaded: boolean };
  timestamp: string;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  try {
    const response = await request("/api/v1/health", { signal });
    return (await response.json()) as HealthResponse;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiUnreachableError();
  }
}
