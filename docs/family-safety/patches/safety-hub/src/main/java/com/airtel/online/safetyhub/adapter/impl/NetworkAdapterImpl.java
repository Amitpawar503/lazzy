package com.airtel.online.safetyhub.adapter.impl;

import com.airtel.online.restconnect.dos.RestConnectResponse;
import com.airtel.online.restconnect.exception.RestConnException;
import com.airtel.online.safetyhub.adapter.NetworkAdapter;
import com.airtel.online.safetyhub.connector.network.NetworkConnector;
import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.util.ValidationUtil;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkDeviceStatusDataResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFamilyResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFetchDeviceStatusRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkGetFamilyRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkGetMemberRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkMembersResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.net.SocketTimeoutException;
import java.net.URISyntaxException;
import java.util.concurrent.TimeoutException;

@Slf4j
@Component
@RequiredArgsConstructor
public class NetworkAdapterImpl implements NetworkAdapter {

    private static final int HTTP_REQUEST_TIMEOUT = 408;
    private static final int HTTP_GATEWAY_TIMEOUT = 504;

    private final NetworkConnector networkConnector;

    @Override
    public NetworkDeviceStatusDataResponse fetchDeviceStatus(NetworkFetchDeviceStatusRequest request) {
        ValidationUtil.requireNonNull(request, AppErrorCode.NETWORK_INVALID_REQUEST);
        if (ValidationUtil.isBlank(request.familyId()) && ValidationUtil.isBlank(request.msisdn())) {
            ValidationUtil.requireNonBlank(request.familyId(), AppErrorCode.NETWORK_INVALID_REQUEST);
        }
        try {
            return requireResponse(networkConnector.fetchDeviceStatus(request),
                    AppErrorCode.NETWORK_FETCH_DEVICE_STATUS_DOWNSTREAM_EXCEPTION);
        } catch (RestConnException | URISyntaxException | IOException ex) {
            throw downstreamFailure(AppErrorCode.NETWORK_FETCH_DEVICE_STATUS_DOWNSTREAM_EXCEPTION, ex);
        }
    }

    @Override
    public NetworkFamilyResponse getFamily(NetworkGetFamilyRequest request) {
        ValidationUtil.requireNonNull(request, AppErrorCode.NETWORK_INVALID_REQUEST);
        ValidationUtil.requireNonBlank(request.familyId(), AppErrorCode.NETWORK_INVALID_REQUEST);
        try {
            return requireResponse(networkConnector.getFamily(request),
                    AppErrorCode.NETWORK_GET_FAMILY_DOWNSTREAM_EXCEPTION);
        } catch (RestConnException | URISyntaxException | IOException ex) {
            throw downstreamFailure(AppErrorCode.NETWORK_GET_FAMILY_DOWNSTREAM_EXCEPTION, ex);
        }
    }

    @Override
    public NetworkMembersResponse getMember(NetworkGetMemberRequest request) {
        ValidationUtil.requireNonNull(request, AppErrorCode.NETWORK_INVALID_REQUEST);
        ValidationUtil.requireNonBlank(request.familyId(), AppErrorCode.NETWORK_INVALID_REQUEST);
        try {
            return requireResponse(networkConnector.getMember(request),
                    AppErrorCode.NETWORK_GET_MEMBER_DOWNSTREAM_EXCEPTION);
        } catch (RestConnException | URISyntaxException | IOException ex) {
            throw downstreamFailure(AppErrorCode.NETWORK_GET_MEMBER_DOWNSTREAM_EXCEPTION, ex);
        }
    }

    @Override
    public NetworkHistoryResponse fetchHistory(NetworkHistoryRequest request) {
        ValidationUtil.requireNonNull(request, AppErrorCode.NETWORK_INVALID_REQUEST);
        ValidationUtil.requireNonBlank(request.familyId(), AppErrorCode.NETWORK_INVALID_REQUEST);
        try {
            return requireResponse(networkConnector.fetchHistory(request),
                    AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION);
        } catch (RestConnException | URISyntaxException | IOException ex) {
            throw downstreamFailure(AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION, ex);
        }
    }

    private <T> T requireResponse(RestConnectResponse<T> response, AppErrorCode error) {
        if (response != null && (response.getHttpStatus() == HTTP_GATEWAY_TIMEOUT
                || response.getHttpStatus() == HTTP_REQUEST_TIMEOUT)) {
            log.error("Network downstream timeout code={} httpStatus={}",
                    AppErrorCode.DOWNSTREAM_TIMEOUT.getErrorcode(), response.getHttpStatus());
            throw new AdapterException(AppErrorCode.DOWNSTREAM_TIMEOUT.getErrorcode(), AppErrorCode.DOWNSTREAM_TIMEOUT);
        }
        if (ValidationUtil.isUnsuccessful(response) || ValidationUtil.isNull(response.getResponse())) {
            log.error("Network downstream failure code={} httpStatus={}",
                    error.getErrorcode(), response != null ? response.getHttpStatus() : null);
            throw new AdapterException(error.getErrorcode(), error);
        }
        return response.getResponse();
    }

    /** Maps a transport exception to a distinct {@code 504 / SH-50401} when it is a timeout,
     *  else to the per-API downstream failure ({@code 502 / SH-50302}). */
    private AdapterException downstreamFailure(AppErrorCode error, Exception cause) {
        AppErrorCode mapped = isTimeout(cause) ? AppErrorCode.DOWNSTREAM_TIMEOUT : error;
        log.error("Network downstream failure code={}", mapped.getErrorcode(), cause);
        return new AdapterException(mapped.getErrorcode(), mapped, cause);
    }

    private static boolean isTimeout(Throwable ex) {
        for (Throwable t = ex; t != null; t = t.getCause()) {
            if (t instanceof SocketTimeoutException || t instanceof TimeoutException) {
                return true;
            }
            String message = t.getMessage();
            if (message != null && message.toLowerCase().contains("timed out")) {
                return true;
            }
            if (t.getCause() == t) {
                break;
            }
        }
        return false;
    }
}
