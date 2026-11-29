package com.airtel.online.safetyhub.enums.errorcodes;

import com.airtel.online.safetyhub.exception.AppError;
import org.springframework.http.HttpStatus;

/**
 * Single source of truth: business error -> {SH client code, HTTP status, category, default message}.
 *
 * <p>The client-facing {@link #getErrorcode()} is a stable {@code SH-xxxxx} id that matches the BEFE
 * Layer-1 contract (swagger v1.2). The enum name stays developer-facing. Several enum constants can
 * share the same {@code SH} code (e.g. all validation failures are {@code SH-40001}); they differ in
 * the human message and the exact call site.</p>
 */
public enum AppErrorCode implements AppError {

    // --- Validation (400 / SH-40001) ---
    VALIDATION_FAILED("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "Validation failed"),
    FAMILY_ID_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "familyId is mandatory"),
    MEMBER_ID_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "memberId is mandatory"),
    LOGIN_ID_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "loginId is mandatory"),
    HISTORY_EVENT_TYPE_INVALID("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "history eventType is invalid"),
    HISTORY_SCOPE_INVALID("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "history scope is invalid"),
    HISTORY_DATE_INVALID("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "history date range is invalid"),
    HISTORY_MSISDN_INVALID("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "history msisdn is invalid"),
    ID_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "id is mandatory"),
    TYPE_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "type is mandatory"),
    TYPE_INVALID("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "type is invalid"),
    HEADER_MANDATORY("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "Mandatory header is missing"),
    NETWORK_INVALID_REQUEST("SH-40001", HttpStatus.BAD_REQUEST, "VALIDATION", "Invalid downstream request"),

    // --- Auth (401 / SH-40101) ---
    AUTH_TOKEN_INVALID("SH-40101", HttpStatus.UNAUTHORIZED, "AUTH", "Missing or invalid authentication token"),

    // --- Forbidden (403 / SH-40301) ---
    CALLER_NOT_IN_CIRCLE("SH-40301", HttpStatus.FORBIDDEN, "FORBIDDEN", "Caller is not a member of the requested circle"),
    HISTORY_ROLE_UNSUPPORTED("SH-40301", HttpStatus.FORBIDDEN, "FORBIDDEN", "Caller is not permitted for this history scope"),

    // --- Not found (404 / SH-40401) ---
    REQUESTED_MEMBER_NOT_IN_CIRCLE("SH-40401", HttpStatus.NOT_FOUND, "RESOURCE_NOT_FOUND", "Member not found in the circle"),
    PROFILE_NOT_FOUND("SH-40401", HttpStatus.NOT_FOUND, "RESOURCE_NOT_FOUND", "Profile not found"),
    PARTY_GROUP_NOT_FOUND("SH-40401", HttpStatus.NOT_FOUND, "RESOURCE_NOT_FOUND", "Family not found"),

    // --- Rate limit (429 / SH-42901) ---
    RATE_LIMITED("SH-42901", HttpStatus.TOO_MANY_REQUESTS, "RATE_LIMIT", "Too many requests, retry after backoff"),

    // --- Downstream failed (502 / SH-50302) ---
    NETWORK_FETCH_DEVICE_STATUS_DOWNSTREAM_EXCEPTION("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "Device status service failed"),
    NETWORK_GET_FAMILY_DOWNSTREAM_EXCEPTION("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "Family service failed"),
    NETWORK_GET_MEMBER_DOWNSTREAM_EXCEPTION("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "Member service failed"),
    NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "History service failed"),
    UCM_FETCH_SAFETY_CIRCLE_PROFILE_DOWNSTREAM_EXCEPTION("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "UCM profile service failed"),

    // --- Downstream timeout (504 / SH-50401) ---
    DOWNSTREAM_TIMEOUT("SH-50401", HttpStatus.GATEWAY_TIMEOUT, "DOWNSTREAM", "Downstream service timed out"),

    // --- Resilience: circuit open -> treat as downstream unavailable (502) ---
    CIRCUIT_IN_OPEN_STATE("SH-50302", HttpStatus.BAD_GATEWAY, "DOWNSTREAM", "Downstream temporarily unavailable"),

    // --- Unknown catch-all (500 / SH-50000) ---
    UNKNOWN_ERROR("SH-50000", HttpStatus.INTERNAL_SERVER_ERROR, "UNKNOWN", "Unexpected error occurred");

    private final String errorCode;
    private final HttpStatus httpStatus;
    private final String type;
    private final String message;

    AppErrorCode(String errorCode, HttpStatus httpStatus, String type, String message) {
        this.errorCode = errorCode;
        this.httpStatus = httpStatus;
        this.type = type;
        this.message = message;
    }

    @Override
    public String getErrorcode() {
        return errorCode;
    }

    @Override
    public HttpStatus getHttpStatus() {
        return httpStatus;
    }

    @Override
    public String getType() {
        return type;
    }

    @Override
    public String getMessage() {
        return message;
    }
}
