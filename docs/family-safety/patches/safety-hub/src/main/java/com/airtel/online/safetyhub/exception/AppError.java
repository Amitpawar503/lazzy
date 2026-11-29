package com.airtel.online.safetyhub.exception;

import org.springframework.http.HttpStatus;

/**
 * Contract for an application error. A single enum ({@link com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode})
 * now owns the full mapping: the stable client code, the HTTP status, the error category and a human message.
 * This lets the {@code GlobalExceptionHandler} derive the correct HTTP status + SH-code from the error alone,
 * instead of hard-coding 400/502 per exception type.
 */
public interface AppError {

    /** Stable, client-facing application code in the {@code SH-xxxxx} namespace (e.g. {@code SH-40301}). */
    String getErrorcode();

    /** HTTP status to return for this error (e.g. 403 for FORBIDDEN, 504 for a downstream timeout). */
    HttpStatus getHttpStatus();

    /** Category: VALIDATION, AUTH, FORBIDDEN, RESOURCE_NOT_FOUND, RATE_LIMIT, DOWNSTREAM or UNKNOWN. */
    String getType();

    /** Human-readable default message for the error envelope. */
    String getMessage();
}
