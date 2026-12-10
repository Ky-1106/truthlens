package com.truthlens.api.error;

/** A failure with a stable error code and a user-safe message (no paths, no stack traces). */
public class ApiException extends RuntimeException {

    private final ErrorCode code;

    public ApiException(ErrorCode code, String message) {
        super(message);
        this.code = code;
    }

    public ErrorCode code() {
        return code;
    }
}
