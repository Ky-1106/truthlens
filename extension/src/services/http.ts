import { API_BASE_URL } from "./config";

/** A structured error from the backend (mirrors shared/api-contracts/error-codes.json). */
export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
    public readonly requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export class ApiUnreachableError extends Error {
  constructor() {
    super("Cannot reach the TruthLens backend. Check that the service is running.");
    this.name = "ApiUnreachableError";
  }
}

export async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, init);
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiUnreachableError();
  }
  if (response.ok) return response;

  let code = "INTERNAL_ERROR";
  let message = "The request failed. Please try again.";
  let requestId: string | undefined;
  try {
    const body = (await response.json()) as { code?: string; message?: string; requestId?: string };
    code = body.code ?? code;
    message = body.message ?? message;
    requestId = body.requestId;
  } catch {
    // Not a TruthLens error body (e.g. a proxy page or a CORS rejection). Say what we can from the status.
    if (response.status === 403) {
      message =
        "The backend refused this request (HTTP 403). If you set CORS_ALLOWED_ORIGINS on the backend, it must include this extension's origin.";
    } else if (response.status >= 500) {
      message = "The backend had a problem handling the request. Please try again.";
    }
  }
  throw new ApiError(code, message, response.status, requestId);
}

/** Message safe to show the user for any thrown value. */
export function describeError(err: unknown): string {
  if (err instanceof ApiError || err instanceof ApiUnreachableError) return err.message;
  return "Something went wrong. Please try again.";
}
