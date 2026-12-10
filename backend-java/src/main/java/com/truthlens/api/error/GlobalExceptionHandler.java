package com.truthlens.api.error;

import jakarta.servlet.http.HttpServletRequest;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.HttpMediaTypeNotSupportedException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;

@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(ApiException.class)
    ResponseEntity<Map<String, Object>> handleApi(ApiException e, HttpServletRequest req) {
        return body(e.code(), e.getMessage(), req);
    }

    @ExceptionHandler(MaxUploadSizeExceededException.class)
    ResponseEntity<Map<String, Object>> handleTooLarge(HttpServletRequest req) {
        return body(ErrorCode.FILE_TOO_LARGE, "The file is larger than the maximum upload size.", req);
    }

    @ExceptionHandler({
        MissingServletRequestPartException.class,
        MethodArgumentTypeMismatchException.class,
        HttpMediaTypeNotSupportedException.class
    })
    ResponseEntity<Map<String, Object>> handleBadRequest(HttpServletRequest req) {
        return body(ErrorCode.INVALID_REQUEST, "The request is malformed or missing a required part.", req);
    }

    /** Unknown URLs are a client error, not a server failure. */
    @ExceptionHandler(NoResourceFoundException.class)
    ResponseEntity<Map<String, Object>> handleNoResource(HttpServletRequest req) {
        return body(ErrorCode.NOT_FOUND, "The requested resource does not exist.", req);
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    ResponseEntity<Map<String, Object>> handleMethod(HttpServletRequest req) {
        return body(ErrorCode.INVALID_REQUEST, "This method is not supported for this endpoint.", req);
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<Map<String, Object>> handleUnexpected(Exception e, HttpServletRequest req) {
        // Log type only; the message could contain file names or paths.
        log.error("Unexpected failure ({})", e.getClass().getName(), e);
        return body(ErrorCode.INTERNAL_ERROR, "Unexpected server error. Quote the request id when reporting it.", req);
    }

    private static ResponseEntity<Map<String, Object>> body(ErrorCode code, String message, HttpServletRequest req) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("requestId", RequestIdFilter.of(req));
        body.put("code", code.name());
        body.put("message", message);
        body.put("timestamp", Instant.now().toString());
        return ResponseEntity.status(code.status()).body(body);
    }
}
