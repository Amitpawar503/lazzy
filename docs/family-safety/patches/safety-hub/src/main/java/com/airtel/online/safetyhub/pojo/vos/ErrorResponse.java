package com.airtel.online.safetyhub.pojo.vos;

import java.util.List;

/**
 * Canonical FLAT error envelope (BEFE Layer-1, swagger v1.2).
 *
 * <p>Shares its leading three fields with every success response
 * ({@code responseCode}, {@code responseMessage}, {@code traceId}) so success and error bodies have a
 * consistent top level. On error {@code responseCode} carries the primary {@code SH-xxxxx} code,
 * {@code statusCode} mirrors the HTTP status, and {@code errors[]} lists the details.</p>
 */
public record ErrorResponse(
        String responseCode,
        String responseMessage,
        Integer statusCode,
        String traceId,
        List<ErrorDetail> errors
) {
}
