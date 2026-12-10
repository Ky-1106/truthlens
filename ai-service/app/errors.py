"""Service errors with stable codes shared with the Java backend (shared/api-contracts/error-codes.json)."""

from __future__ import annotations


class ServiceError(Exception):
    """A failure with a stable code and a user-safe message (no paths, no stack traces)."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def unsupported_media(message: str) -> ServiceError:
    return ServiceError("UNSUPPORTED_MEDIA_TYPE", message, 415)


def file_too_large(message: str) -> ServiceError:
    return ServiceError("FILE_TOO_LARGE", message, 413)


def corrupted_media(message: str) -> ServiceError:
    return ServiceError("CORRUPTED_MEDIA", message, 422)


def limit_exceeded(message: str) -> ServiceError:
    return ServiceError("LIMIT_EXCEEDED", message, 422)


def model_not_available() -> ServiceError:
    return ServiceError(
        "MODEL_NOT_AVAILABLE",
        "No detection model is loaded, so no authenticity analysis can be produced.",
        503,
    )


def analysis_timeout() -> ServiceError:
    return ServiceError("ANALYSIS_TIMEOUT", "Processing took too long and was stopped.", 504)


def service_busy() -> ServiceError:
    return ServiceError("AI_SERVICE_UNAVAILABLE", "The AI service is busy. Try again shortly.", 503)


def invalid_request(message: str) -> ServiceError:
    return ServiceError("INVALID_REQUEST", message, 400)


def unauthorized() -> ServiceError:
    return ServiceError("UNAUTHORIZED", "Missing or invalid internal service token.", 401)
