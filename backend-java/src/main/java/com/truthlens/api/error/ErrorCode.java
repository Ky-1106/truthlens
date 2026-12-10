package com.truthlens.api.error;

import org.springframework.http.HttpStatus;

/** Structured error codes; mirrors shared/api-contracts/error-codes.json. */
public enum ErrorCode {
    INVALID_REQUEST(HttpStatus.BAD_REQUEST),
    CONSENT_REQUIRED(HttpStatus.BAD_REQUEST),
    EMPTY_FILE(HttpStatus.BAD_REQUEST),
    UNSUPPORTED_MEDIA_TYPE(HttpStatus.UNSUPPORTED_MEDIA_TYPE),
    FILE_TOO_LARGE(HttpStatus.PAYLOAD_TOO_LARGE),
    CORRUPTED_MEDIA(HttpStatus.UNPROCESSABLE_ENTITY),
    LIMIT_EXCEEDED(HttpStatus.UNPROCESSABLE_ENTITY),
    NOT_FOUND(HttpStatus.NOT_FOUND),
    ANALYSIS_NOT_FOUND(HttpStatus.NOT_FOUND),
    ANALYSIS_TIMEOUT(HttpStatus.GATEWAY_TIMEOUT),
    AI_SERVICE_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE),
    MODEL_NOT_AVAILABLE(HttpStatus.SERVICE_UNAVAILABLE),
    RATE_LIMITED(HttpStatus.TOO_MANY_REQUESTS),
    REPORT_NOT_AVAILABLE(HttpStatus.CONFLICT),
    REPORT_NOT_FOUND(HttpStatus.NOT_FOUND),
    INTERNAL_ERROR(HttpStatus.INTERNAL_SERVER_ERROR);

    private final HttpStatus status;

    ErrorCode(HttpStatus status) {
        this.status = status;
    }

    public HttpStatus status() {
        return status;
    }
}
