package com.truthlens.ai;

/** A failed AI-service call, reduced to a stable error code and a user-safe message. */
public class AiServiceException extends RuntimeException {

    private final String code;

    public AiServiceException(String code, String message) {
        super(message);
        this.code = code;
    }

    public String code() {
        return code;
    }
}
