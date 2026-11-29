package com.airtel.online.safetyhub.pojo.vos;

/**
 * One structured error detail. {@code field} names the offending parameter (e.g. {@code familyId})
 * when known, matching the BEFE Layer-1 contract's {@code ApiError}. (Replaces the previous
 * {@code type} member; the error category now lives on {@code AppErrorCode.getType()} and is not
 * serialised, keeping the wire shape aligned with swagger v1.2.)
 */
public record ErrorDetail(
        String code,
        String message,
        String field
) {
}
