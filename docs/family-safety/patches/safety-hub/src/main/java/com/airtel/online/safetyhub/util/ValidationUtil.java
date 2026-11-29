package com.airtel.online.safetyhub.util;

import com.airtel.online.restconnect.dos.RestConnectResponse;
import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AppError;
import com.airtel.online.safetyhub.exception.ServiceException;

import java.util.Collection;
import java.util.List;
import java.util.Map;

import static com.airtel.online.safetyhub.constants.HeaderConstants.IV_USER;
import static com.airtel.online.safetyhub.constants.HeaderConstants.X_CONSUMER_JOURNEY;
import static com.airtel.online.safetyhub.constants.HeaderConstants.X_CONSUMER_NAME;
import static com.airtel.online.safetyhub.constants.HeaderConstants.X_CONSUMER_REQUEST_ID;

public final class ValidationUtil {

    private ValidationUtil() {
    }

    public static boolean isNull(Object value) {
        return value == null;
    }

    public static boolean nonNull(Object value) {
        return value != null;
    }

    public static boolean isBlank(String value) {
        return value == null || value.isBlank();
    }

    public static boolean isNullOrEmpty(Collection<?> values) {
        return values == null || values.isEmpty();
    }

    public static <T> List<T> emptyIfNull(List<T> values) {
        return values == null ? List.of() : values;
    }

    /** True when response is missing or HTTP status is not 2xx. */
    public static boolean isUnsuccessful(RestConnectResponse<?> response) {
        return isNull(response) || response.getHttpStatus() < 200 || response.getHttpStatus() >= 300;
    }

    public static void putIfPresent(Map<String, String> params, String key, String value) {
        if (!isBlank(value)) {
            params.put(key, value);
        }
    }

    public static <T> T requireNonNull(T value, AppError error) {
        if (isNull(value)) {
            throw new ServiceException(error.getErrorcode(), error);
        }
        return value;
    }

    public static void requireNonBlank(String value, AppError error) {
        if (isBlank(value)) {
            throw new ServiceException(error.getErrorcode(), error);
        }
    }

    public static void requireNonBlankHeader(String value, String headerName, AppError error) {
        if (isBlank(value)) {
            // Use the human message (not the SH code) so the error body reads e.g.
            // "Mandatory header is missing: X-Consumer-Name".
            throw new ServiceException(error.getMessage() + ": " + headerName, error);
        }
    }

    public static void validateMandatoryHeaders(String consumerName,
                                                String consumerJourney,
                                                String consumerRequestId,
                                                String ivUser) {
        requireNonBlankHeader(consumerName, X_CONSUMER_NAME, AppErrorCode.HEADER_MANDATORY);
        requireNonBlankHeader(consumerJourney, X_CONSUMER_JOURNEY, AppErrorCode.HEADER_MANDATORY);
        requireNonBlankHeader(consumerRequestId, X_CONSUMER_REQUEST_ID, AppErrorCode.HEADER_MANDATORY);
        requireNonBlankHeader(ivUser, IV_USER, AppErrorCode.HEADER_MANDATORY);
    }
}
