# Safety-Hub patch set v2 — Resilience4j + `{data,…}` envelope + Home fixes

Target: `MYAIR-123570-Safety-Circle-APIs-amit` (base `cf8a318`). Files below mirror the real package path.

**What this set does**
1. **Resilience4j applied** — `@CircuitBreaker` + `@Retry` on every downstream adapter call (using the instance names already in `bootstrap.yaml`), and a `CallNotPermittedException` handler → `CIRCUIT_IN_OPEN_STATE`.
2. **`{data,…}` envelope** — switch the channel response to swagger(4)'s wrapper `{ data, traceId, status, message, errors, statusCode }` for success **and** error (one generic `ApiResponse<T>`). Inner payloads (`HomeResponse`/`MemberResponse`/`HistoryResponse`) lose the flat `responseCode/responseMessage/traceId` fields and become pure `data`.
3. **Home fixes** — active-status filter lives **only** in the mapper (drop the service-side `IllegalStateException`); the Home history soft-fail now **emits a metric** (`safetyhub.home.history.degraded`) and also degrades on an **open circuit**.

> ⚠️ Envelope reversal: this undoes the earlier *flat* envelope. After applying, update `befe-layer1-api-contract-confluence` and the repo's flat `befe-layer1-swagger.json` back to the `{data,…}` wrapper (i.e. swagger(4) becomes the source of truth again). Controller/service test assertions flip from `$.familyId` to `$.data.familyId` + `$.status`/`$.statusCode` — see **Test notes**.

---

## A. Resilience4j

### `constants/CircuitBreakerConstants.java`
```java
package com.airtel.online.safetyhub.constants;

/** CircuitBreaker instance names — must match {@code resilience4j.circuitbreaker.instances} in yaml. */
public final class CircuitBreakerConstants {

    public static final String UCM_FETCH_SAFETY_CIRCLE_PROFILE_INSTANCE = "UCM_FETCH_SAFETY_CIRCLE_PROFILE_INSTANCE";
    public static final String NETWORK_FETCH_DEVICE_STATUS_INSTANCE = "NETWORK_FETCH_DEVICE_STATUS_INSTANCE";
    public static final String NETWORK_GET_FAMILY_INSTANCE = "NETWORK_GET_FAMILY_INSTANCE";
    public static final String NETWORK_GET_MEMBER_INSTANCE = "NETWORK_GET_MEMBER_INSTANCE";
    public static final String NETWORK_FETCH_HISTORY_INSTANCE = "NETWORK_FETCH_HISTORY_INSTANCE";

    private CircuitBreakerConstants() {
    }
}
```

### `constants/RetryConstant.java`
```java
package com.airtel.online.safetyhub.constants;

/** Retry instance names — must match {@code resilience4j.retry.instances} in yaml. */
public final class RetryConstant {

    public static final String NETWORK_FETCH_DEVICE_STATUS_RETRY = "NETWORK_FETCH_DEVICE_STATUS_RETRY";
    public static final String NETWORK_GET_FAMILY_RETRY = "NETWORK_GET_FAMILY_RETRY";
    public static final String NETWORK_GET_MEMBER_RETRY = "NETWORK_GET_MEMBER_RETRY";
    public static final String NETWORK_FETCH_HISTORY_RETRY = "NETWORK_FETCH_HISTORY_RETRY";
    public static final String UCM_FETCH_SAFETY_CIRCLE_PROFILE_RETRY = "UCM_FETCH_SAFETY_CIRCLE_PROFILE_RETRY";

    private RetryConstant() {
    }
}
```

### `adapter/impl/NetworkAdapterImpl.java`
Annotations added on each method; timeout mapping kept. Resilience sees the unchecked `AdapterException` (counted) while validation `ServiceException` stays in the yaml `ignoreExceptions`. When a breaker is open, `CallNotPermittedException` propagates to the handler.
```java
package com.airtel.online.safetyhub.adapter.impl;

import com.airtel.online.restconnect.dos.RestConnectResponse;
import com.airtel.online.restconnect.exception.RestConnException;
import com.airtel.online.safetyhub.adapter.NetworkAdapter;
import com.airtel.online.safetyhub.connector.network.NetworkConnector;
import com.airtel.online.safetyhub.constants.CircuitBreakerConstants;
import com.airtel.online.safetyhub.constants.RetryConstant;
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
import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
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
    @Retry(name = RetryConstant.NETWORK_FETCH_DEVICE_STATUS_RETRY)
    @CircuitBreaker(name = CircuitBreakerConstants.NETWORK_FETCH_DEVICE_STATUS_INSTANCE)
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
    @Retry(name = RetryConstant.NETWORK_GET_FAMILY_RETRY)
    @CircuitBreaker(name = CircuitBreakerConstants.NETWORK_GET_FAMILY_INSTANCE)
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
    @Retry(name = RetryConstant.NETWORK_GET_MEMBER_RETRY)
    @CircuitBreaker(name = CircuitBreakerConstants.NETWORK_GET_MEMBER_INSTANCE)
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
    @Retry(name = RetryConstant.NETWORK_FETCH_HISTORY_RETRY)
    @CircuitBreaker(name = CircuitBreakerConstants.NETWORK_FETCH_HISTORY_INSTANCE)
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
        if (ValidationUtil.isUnsuccessful(response) || ValidationUtil.isNull(response.getResponse())) {
            int httpStatus = response != null ? response.getHttpStatus() : -1;
            AppErrorCode mapped = (httpStatus == HTTP_GATEWAY_TIMEOUT || httpStatus == HTTP_REQUEST_TIMEOUT)
                    ? AppErrorCode.DOWNSTREAM_TIMEOUT
                    : error;
            log.error("Network downstream failure code={} httpStatus={}",
                    mapped.getErrorcode(), response != null ? response.getHttpStatus() : null);
            throw new AdapterException(mapped.getErrorcode(), mapped);
        }
        return response.getResponse();
    }

    private AdapterException downstreamFailure(AppErrorCode error, Exception cause) {
        AppErrorCode mapped = isTimeout(cause) ? AppErrorCode.DOWNSTREAM_TIMEOUT : error;
        log.error("Network downstream failure code={}", mapped.getErrorcode(), cause);
        return new AdapterException(mapped.getErrorcode(), mapped, cause);
    }

    private boolean isTimeout(Throwable throwable) {
        Throwable current = throwable;
        while (current != null) {
            if (current instanceof SocketTimeoutException || current instanceof TimeoutException) {
                return true;
            }
            String message = current.getMessage();
            if (message != null && message.toLowerCase().contains("timed out")) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }
}
```

### `adapter/impl/UcmAdapterImpl.java`
```java
package com.airtel.online.safetyhub.adapter.impl;

import com.airtel.online.restconnect.dos.RestConnectResponse;
import com.airtel.online.safetyhub.adapter.UcmAdapter;
import com.airtel.online.safetyhub.connector.ucm.UcmConnector;
import com.airtel.online.safetyhub.constants.CircuitBreakerConstants;
import com.airtel.online.safetyhub.constants.DownstreamConstants;
import com.airtel.online.safetyhub.constants.RetryConstant;
import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.pojo.vos.ucm.UcmFetchProfileRequest;
import com.airtel.online.safetyhub.pojo.vos.ucm.UcmSafetyCircleProfileResponse;
import com.airtel.online.safetyhub.util.ValidationUtil;
import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

@Slf4j
@Component
@RequiredArgsConstructor
public class UcmAdapterImpl implements UcmAdapter {

    private final UcmConnector ucmConnector;

    @Override
    @Retry(name = RetryConstant.UCM_FETCH_SAFETY_CIRCLE_PROFILE_RETRY)
    @CircuitBreaker(name = CircuitBreakerConstants.UCM_FETCH_SAFETY_CIRCLE_PROFILE_INSTANCE)
    public UcmSafetyCircleProfileResponse fetchSafetyCircleProfile(UcmFetchProfileRequest request) {
        try {
            RestConnectResponse<UcmSafetyCircleProfileResponse> response = ucmConnector.fetchSafetyCircleProfile(request);
            if (ValidationUtil.isUnsuccessful(response) || ValidationUtil.isNull(response.getResponse())) {
                log.error("Failed UCM safety circle profile fetch id={} type={}", request.id(), request.type());
                throw new AdapterException(
                        DownstreamConstants.UCM_FETCH_SAFETY_CIRCLE_PROFILE_EXCEPTION_MESSAGE + request.id(),
                        AppErrorCode.UCM_FETCH_SAFETY_CIRCLE_PROFILE_DOWNSTREAM_EXCEPTION);
            }
            return response.getResponse();
        } catch (AdapterException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new AdapterException(
                    DownstreamConstants.UCM_FETCH_SAFETY_CIRCLE_PROFILE_EXCEPTION_MESSAGE + request.id(),
                    AppErrorCode.UCM_FETCH_SAFETY_CIRCLE_PROFILE_DOWNSTREAM_EXCEPTION,
                    ex);
        }
    }
}
```

### `src/main/resources/bootstrap.yaml` — add the two missing instances
Only the `history` retry + circuit instances are new; the rest already exist.
```yaml
resilience4j:
  retry:
    instances:
      # ...existing...
      NETWORK_FETCH_HISTORY_RETRY:
        baseConfig: shared
  circuitbreaker:
    instances:
      # ...existing...
      NETWORK_FETCH_HISTORY_INSTANCE:
        baseConfig: shared
```

---

## B. `{data,…}` envelope

### `pojo/vos/ApiResponse.java` — NEW (the swagger(4) wrapper)
```java
package com.airtel.online.safetyhub.pojo.vos;

import java.util.List;

/**
 * Standard channel envelope (swagger v1.0 / befe-layer1-swagger):
 * {@code { data, traceId, status, message, errors, statusCode }}.
 * Shared by success (data set, status SUCCESS, errors null, statusCode 200)
 * and error (data null, status FAILURE, errors populated, statusCode 4xx/5xx).
 */
public record ApiResponse<T>(
        T data,
        String traceId,
        String status,
        String message,
        List<ErrorDetail> errors,
        Integer statusCode
) {
    public static final String STATUS_SUCCESS = "SUCCESS";
    public static final String STATUS_FAILURE = "FAILURE";
    private static final int HTTP_OK = 200;

    public static <T> ApiResponse<T> success(T data, String message, String traceId) {
        return new ApiResponse<>(data, traceId, STATUS_SUCCESS, message, null, HTTP_OK);
    }

    public static ApiResponse<Object> failure(String message, List<ErrorDetail> errors,
                                              int statusCode, String traceId) {
        return new ApiResponse<>(null, traceId, STATUS_FAILURE, message, errors, statusCode);
    }
}
```

### `pojo/vos/home/HomeResponse.java` — payload only
```java
package com.airtel.online.safetyhub.pojo.vos.home;

import com.airtel.online.safetyhub.pojo.vos.member.MemberDetails;
import java.util.List;

public record HomeResponse(
        String familyId,
        String familyName,
        String circleStatus,
        MemberDetails currentMember,
        List<MemberDetails> members,
        Integer activeAlertsCount
) {
}
```

### `pojo/vos/member/MemberResponse.java` — payload only
```java
package com.airtel.online.safetyhub.pojo.vos.member;

import java.util.List;

public record MemberResponse(
        MemberDetails member,
        List<ServiceAvailability> services,
        CheckInDetails latestCheckIn,
        List<CheckInDetails> checkInHistory,
        DeviceSafety deviceSafety,
        ParentalControl parentalControl
) {
}
```

### `pojo/vos/history/HistoryResponse.java` — payload only
```java
package com.airtel.online.safetyhub.pojo.vos.history;

import java.util.List;

public record HistoryResponse(List<HistoryItem> historyInfos) {
}
```

### `constants/CommonConstants.java` — add success messages
```java
    // ...existing fields...
    public static final String HOME_FETCH_SUCCESS_MESSAGE = "Family home fetched successfully";
    public static final String MEMBER_FETCH_SUCCESS_MESSAGE = "Member fetched successfully";
    public static final String HISTORY_FETCH_SUCCESS_MESSAGE = "History fetched successfully";
```

### Service interfaces
```java
// service/HomeService.java
public interface HomeService {
    com.airtel.online.safetyhub.pojo.vos.ApiResponse<com.airtel.online.safetyhub.pojo.vos.home.HomeResponse>
        fetchHome(String familyId, String callerMsisdn);
}
```
```java
// service/MemberService.java
public interface MemberService {
    com.airtel.online.safetyhub.pojo.vos.ApiResponse<com.airtel.online.safetyhub.pojo.vos.member.MemberResponse>
        fetchMember(String familyId, String memberId, String callerMsisdn);
}
```
```java
// service/HistoryService.java
public interface HistoryService {
    com.airtel.online.safetyhub.pojo.vos.ApiResponse<com.airtel.online.safetyhub.pojo.vos.history.HistoryResponse>
        fetchHistory(com.airtel.online.safetyhub.pojo.vos.history.HistoryRequest request);
}
```

### `mapper/HomeMapper.java` — returns payload, no traceId
```java
package com.airtel.online.safetyhub.mapper;

import com.airtel.online.safetyhub.pojo.vos.home.HomeResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkDeviceStatusDataResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFamilyResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryResponse;
import com.airtel.online.safetyhub.pojo.vos.profile.SafetyCircleProfileData;

public interface HomeMapper {

    HomeResponse convertToHomeResponse(SafetyCircleProfileData profile, NetworkFamilyResponse family,
                                       NetworkDeviceStatusDataResponse deviceStatus,
                                       NetworkHistoryResponse history, String callerMsisdn);
}
```

### `mapper/impl/HomeMapperImpl.java` — payload only + **sole owner of the active-status filter**
```java
package com.airtel.online.safetyhub.mapper.impl;

import com.airtel.online.safetyhub.config.properties.HistoryProperties;
import com.airtel.online.safetyhub.mapper.HomeMapper;
import com.airtel.online.safetyhub.mapper.MemberMapper;
import com.airtel.online.safetyhub.pojo.vos.home.HomeResponse;
import com.airtel.online.safetyhub.pojo.vos.member.MemberAlert;
import com.airtel.online.safetyhub.pojo.vos.member.MemberDetails;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkDeviceStatusDataResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkDeviceStatusInfo;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFamilyMember;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFamilyResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryInfo;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryResponse;
import com.airtel.online.safetyhub.pojo.vos.profile.CircleMember;
import com.airtel.online.safetyhub.pojo.vos.profile.SafetyCircleProfileData;
import com.airtel.online.safetyhub.util.ValidationUtil;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.Comparator;
import java.util.List;
import java.util.Objects;

@Component
@RequiredArgsConstructor
public class HomeMapperImpl implements HomeMapper {

    private final MemberMapper memberMapper;
    private final HistoryProperties historyProperties;

    @Override
    public HomeResponse convertToHomeResponse(SafetyCircleProfileData profile, NetworkFamilyResponse family,
                                              NetworkDeviceStatusDataResponse deviceStatus,
                                              NetworkHistoryResponse history, String callerMsisdn) {
        List<NetworkHistoryInfo> activeAlerts = activeAlerts(history);
        List<MemberDetails> memberDetails = profile.circleMembers()
                .stream()
                .map(circleMember -> convertToMember(circleMember, family, deviceStatus, activeAlerts))
                .toList();
        MemberDetails currentMember = memberDetails.stream()
                .filter(details -> callerMsisdn.equals(details.msisdn()))
                .findFirst()
                .orElseThrow();
        return new HomeResponse(
                String.valueOf(family.familyId()),
                profile.groupName(),
                family.familyStatus(),
                currentMember,
                memberDetails.stream()
                        .filter(details -> !callerMsisdn.equals(details.msisdn()))
                        .toList(),
                activeAlerts.size());
    }

    private MemberDetails convertToMember(CircleMember circleMember, NetworkFamilyResponse family,
                                          NetworkDeviceStatusDataResponse deviceStatus,
                                          List<NetworkHistoryInfo> activeAlerts) {
        NetworkFamilyMember networkMember = ValidationUtil.emptyIfNull(family.familyMemberPojos())
                .stream()
                .filter(Objects::nonNull)
                .filter(value -> !ValidationUtil.isBlank(circleMember.msisdn()) && circleMember.msisdn().equals(value.msisdn()))
                .findFirst()
                .orElse(null);
        NetworkDeviceStatusInfo status = ValidationUtil.emptyIfNull(deviceStatus.deviceStatusInfos())
                .stream()
                .filter(Objects::nonNull)
                .filter(value -> !ValidationUtil.isBlank(circleMember.msisdn()) && circleMember.msisdn().equals(value.msisdn()))
                .findFirst()
                .orElse(null);
        Integer airtelCustomer = networkMember != null ? networkMember.airtelCustomer() : null;
        String membershipStatus = networkMember != null ? networkMember.membershipStatus() : null;
        return memberMapper.convertToMember(circleMember, airtelCustomer, membershipStatus, status,
                activeAlertFor(circleMember.msisdn(), activeAlerts));
    }

    /** SOLE owner of the active-status filter. Empty/missing config simply yields zero alerts (no exception). */
    private List<NetworkHistoryInfo> activeAlerts(NetworkHistoryResponse history) {
        if (history == null || history.historyInfos() == null) {
            return List.of();
        }
        List<String> statuses = ValidationUtil.emptyIfNull(historyProperties.getActiveStatuses());
        if (statuses.isEmpty()) {
            return List.of();
        }
        return history.historyInfos().stream()
                .filter(Objects::nonNull)
                .filter(info -> statuses.stream()
                        .anyMatch(status -> status != null && status.equalsIgnoreCase(info.status())))
                .toList();
    }

    private MemberAlert activeAlertFor(String msisdn, List<NetworkHistoryInfo> activeAlerts) {
        if (ValidationUtil.isBlank(msisdn)) {
            return null;
        }
        return activeAlerts.stream()
                .filter(info -> msisdn.equals(info.targetMsisdn()))
                .max(Comparator.comparing(NetworkHistoryInfo::eventTimestamp,
                        Comparator.nullsFirst(String::compareTo)))
                .map(info -> new MemberAlert(info.eventId(), info.eventType(), info.status(),
                        info.eventTimestamp(), info.message()))
                .orElse(null);
    }
}
```

### `service/impl/HomeServiceImpl.java` — wrap in `ApiResponse`; drop the `IllegalStateException`; add the degrade metric; degrade on open circuit
```java
package com.airtel.online.safetyhub.service.impl;

import com.airtel.online.safetyhub.adapter.NetworkAdapter;
import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.exception.ServiceException;
import com.airtel.online.safetyhub.mapper.HomeMapper;
import com.airtel.online.safetyhub.pojo.vos.ApiResponse;
import com.airtel.online.safetyhub.pojo.vos.home.HomeResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkFetchDeviceStatusRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkGetFamilyRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryInfo;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryResponse;
import com.airtel.online.safetyhub.service.HomeService;
import com.airtel.online.safetyhub.service.SafetyCircleProfileService;
import com.airtel.online.safetyhub.util.TraceSupport;
import com.airtel.online.safetyhub.util.ValidationUtil;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.List;

import static com.airtel.online.safetyhub.constants.CommonConstants.HOME_FETCH_SUCCESS_MESSAGE;
import static com.airtel.online.safetyhub.constants.UcmConstants.GROUP_ID;

@Slf4j
@Service
@RequiredArgsConstructor
public class HomeServiceImpl implements HomeService {

    private static final String HISTORY_DEGRADED_METRIC = "safetyhub.home.history.degraded";

    private final SafetyCircleProfileService profileService;
    private final NetworkAdapter networkAdapter;
    private final HomeMapper homeMapper;
    private final TraceSupport traceSupport;
    private final MeterRegistry meterRegistry;

    @Override
    public ApiResponse<HomeResponse> fetchHome(String familyId, String callerMsisdn) {
        ValidationUtil.requireNonBlank(familyId, AppErrorCode.FAMILY_ID_MANDATORY);
        ValidationUtil.requireNonBlank(callerMsisdn, AppErrorCode.LOGIN_ID_MANDATORY);
        var profile = profileService.fetchProfile(familyId, GROUP_ID).data();
        boolean callerIsMember = profile.circleMembers()
                .stream()
                .anyMatch(member -> callerMsisdn.equals(member.msisdn()));
        if (!callerIsMember) {
            throw new ServiceException(AppErrorCode.CALLER_NOT_IN_CIRCLE.getMessage(), AppErrorCode.CALLER_NOT_IN_CIRCLE);
        }
        var family = networkAdapter.getFamily(new NetworkGetFamilyRequest(familyId));
        if (family.familyId() == null || !familyId.equals(String.valueOf(family.familyId()))) {
            throw new AdapterException(AppErrorCode.NETWORK_GET_FAMILY_DOWNSTREAM_EXCEPTION.getErrorcode(),
                    AppErrorCode.NETWORK_GET_FAMILY_DOWNSTREAM_EXCEPTION);
        }
        var deviceStatus = networkAdapter.fetchDeviceStatus(new NetworkFetchDeviceStatusRequest(familyId, null));
        if (!familyId.equals(deviceStatus.familyId())) {
            throw new AdapterException(AppErrorCode.NETWORK_FETCH_DEVICE_STATUS_DOWNSTREAM_EXCEPTION.getErrorcode(),
                    AppErrorCode.NETWORK_FETCH_DEVICE_STATUS_DOWNSTREAM_EXCEPTION);
        }
        HomeResponse payload = homeMapper.convertToHomeResponse(
                profile, family, deviceStatus, fetchHistoryOrEmpty(familyId), callerMsisdn);
        return ApiResponse.success(payload, HOME_FETCH_SUCCESS_MESSAGE, traceSupport.currentTraceId());
    }

    /**
     * History is a SOFT dependency for Home: on a downstream failure, family mismatch, or OPEN CIRCUIT,
     * Home still renders with zero alerts. Each degrade is counted ({@value #HISTORY_DEGRADED_METRIC})
     * with a {@code reason} tag so it is observable, not silent.
     */
    private NetworkHistoryResponse fetchHistoryOrEmpty(String familyId) {
        try {
            var response = networkAdapter.fetchHistory(new NetworkHistoryRequest(familyId, null, null, null, null));
            validateHistoryFamily(response, familyId);
            return response;
        } catch (AdapterException ex) {
            recordDegraded("downstream", familyId,
                    ex.getAppError() != null ? ex.getAppError().getErrorcode() : null, ex.getMessage());
            return emptyHistory();
        } catch (CallNotPermittedException ex) {
            recordDegraded("circuit_open", familyId, AppErrorCode.CIRCUIT_IN_OPEN_STATE.getErrorcode(), ex.getMessage());
            return emptyHistory();
        }
    }

    private void validateHistoryFamily(NetworkHistoryResponse response, String familyId) {
        if (response == null || response.historyInfos() == null) {
            return;
        }
        for (NetworkHistoryInfo info : response.historyInfos()) {
            if (info == null || !familyId.equals(info.familyId())) {
                throw new AdapterException(AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION.getErrorcode(),
                        AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION);
            }
        }
    }

    private void recordDegraded(String reason, String familyId, String code, String detail) {
        meterRegistry.counter(HISTORY_DEGRADED_METRIC, "reason", reason).increment();
        log.warn("home history degraded reason={} familyId={} code={}: {}", reason, familyId, code, detail);
    }

    private NetworkHistoryResponse emptyHistory() {
        return new NetworkHistoryResponse(List.of(), null, null, null);
    }
}
```

### `service/impl/MemberServiceImpl.java` — wrap in `ApiResponse` (only the return line + signature change)
Replace the signature and the final `return`; the body is unchanged from cf8a318.
```java
    @Override
    public ApiResponse<MemberResponse> fetchMember(String familyId, String memberId, String callerMsisdn) {
        // ...unchanged validation + aggregation from cf8a318...
        var memberInfo = memberMapper.convertToMember(
                member, networkMember.airtelCustomer(), networkMember.membershipStatus(), deviceStatus, null);

        MemberResponse payload = new MemberResponse(memberInfo, null, null, null, null, null);
        return ApiResponse.success(payload, MEMBER_FETCH_SUCCESS_MESSAGE, traceSupport.currentTraceId());
    }
```
Imports to add: `com.airtel.online.safetyhub.pojo.vos.ApiResponse`, `static ...CommonConstants.MEMBER_FETCH_SUCCESS_MESSAGE`. Remove the `SUCCESS_RESPONSE_CODE/SUCCESS_RESPONSE_MESSAGE` imports (now unused here).

### `service/impl/HistoryServiceImpl.java` — wrap in `ApiResponse` (signature + final return)
Keep all validation/scope logic; change only the return.
```java
    @Override
    public ApiResponse<HistoryResponse> fetchHistory(HistoryRequest request) {
        // ...unchanged validation + scope filtering from cf8a318...
        List<HistoryItem> items = mapHistoryItems(response.historyInfos(), request.familyId(), defaultScope, statuses);
        return ApiResponse.success(new HistoryResponse(items), HISTORY_FETCH_SUCCESS_MESSAGE,
                traceSupport.currentTraceId());
    }
```
Imports to add: `com.airtel.online.safetyhub.pojo.vos.ApiResponse`, `static ...CommonConstants.HISTORY_FETCH_SUCCESS_MESSAGE`. Remove the now-unused `SUCCESS_RESPONSE_*` imports.

### `controller/FamilySafetyController.java` — return `ResponseEntity<ApiResponse<…>>`
Only the three Layer-1 handler **return types** change (bodies unchanged). `/profile` is untouched (not part of the Layer-1 contract).
```java
    @GetMapping(value = HOME, produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<@NonNull ApiResponse<HomeResponse>> fetchHome(/* ...same params... */) {
        ValidationUtil.validateMandatoryHeaders(consumerName, consumerJourney, consumerRequestId, ivUser);
        log.info("{} consumerMilestone={} consumerRequestId={}", FETCH_SAFETY_CIRCLE_HOME, consumerMilestone, consumerRequestId);
        return ResponseEntity.ok(homeService.fetchHome(familyId, msisdn == null ? ivUser : msisdn));
    }

    @GetMapping(value = MEMBER, produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<@NonNull ApiResponse<MemberResponse>> fetchMember(/* ...same params... */) {
        ValidationUtil.validateMandatoryHeaders(consumerName, consumerJourney, consumerRequestId, ivUser);
        log.info("{} consumerMilestone={} consumerRequestId={}", FETCH_SAFETY_CIRCLE_MEMBER, consumerMilestone, consumerRequestId);
        return ResponseEntity.ok(memberService.fetchMember(familyId, memberId, msisdn == null ? ivUser : msisdn));
    }

    @GetMapping(value = HISTORY, produces = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<@NonNull ApiResponse<HistoryResponse>> fetchHistory(/* ...same params... */) {
        ValidationUtil.validateMandatoryHeaders(consumerName, consumerJourney, consumerRequestId, ivUser);
        log.info("{} consumerMilestone={} consumerRequestId={}", FETCH_SAFETY_CIRCLE_HISTORY, consumerMilestone, consumerRequestId);
        return ResponseEntity.ok(historyService.fetchHistory(
                new HistoryRequest(familyId, msisdn, eventType, fromDate, toDate, scope, role)));
    }
```
Add import `com.airtel.online.safetyhub.pojo.vos.ApiResponse`.

---

## C. Error handler → `{data:null,…}` + circuit-open

### `exception/handler/GlobalExceptionHandler.java`
```java
package com.airtel.online.safetyhub.exception.handler;

import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.exception.AppError;
import com.airtel.online.safetyhub.exception.ServiceException;
import com.airtel.online.safetyhub.pojo.vos.ApiResponse;
import com.airtel.online.safetyhub.pojo.vos.ErrorDetail;
import com.airtel.online.safetyhub.util.TraceSupport;
import com.airtel.online.safetyhub.util.ValidationUtil;
import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.support.DefaultMessageSourceResolvable;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

import java.util.List;

/**
 * Error envelope matches the success wrapper: {@code { data:null, traceId, status:"FAILURE", message, errors, statusCode }}.
 * HTTP status + SH code come from the {@link AppError}; an open circuit maps to {@code CIRCUIT_IN_OPEN_STATE}.
 */
@Slf4j
@ControllerAdvice(basePackages = "com.airtel.online.safetyhub.controller")
@RequiredArgsConstructor
public class GlobalExceptionHandler extends ResponseEntityExceptionHandler {

    private final TraceSupport traceSupport;

    @Override
    protected ResponseEntity<Object> handleMethodArgumentNotValid(MethodArgumentNotValidException ex,
                                                                  HttpHeaders headers,
                                                                  HttpStatusCode status,
                                                                  WebRequest request) {
        FieldError fieldError = ex.getBindingResult().getFieldErrors().stream().findFirst().orElse(null);
        String field = fieldError != null ? fieldError.getField() : null;
        String reason = ex.getBindingResult().getAllErrors().stream()
                .findFirst()
                .map(DefaultMessageSourceResolvable::getDefaultMessage)
                .orElse(AppErrorCode.VALIDATION_FAILED.getMessage());
        return ResponseEntity.status(AppErrorCode.VALIDATION_FAILED.getHttpStatus())
                .body(body(AppErrorCode.VALIDATION_FAILED, reason, field));
    }

    @Override
    protected ResponseEntity<Object> handleMissingServletRequestParameter(MissingServletRequestParameterException ex,
                                                                          HttpHeaders headers,
                                                                          HttpStatusCode status,
                                                                          WebRequest request) {
        AppErrorCode error = AppErrorCode.VALIDATION_FAILED;
        String message = error.getMessage() + ": " + ex.getParameterName();
        log.error("Missing request parameter name={}", ex.getParameterName(), ex);
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, message, ex.getParameterName()));
    }

    @ExceptionHandler(MissingRequestHeaderException.class)
    public ResponseEntity<ApiResponse<Object>> handleMissingRequestHeader(MissingRequestHeaderException ex) {
        AppErrorCode error = AppErrorCode.HEADER_MANDATORY;
        String message = error.getMessage() + ": " + ex.getHeaderName();
        log.error("Missing request header name={}", ex.getHeaderName(), ex);
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, message, ex.getHeaderName()));
    }

    @ExceptionHandler(ServiceException.class)
    public ResponseEntity<ApiResponse<Object>> handleServiceException(ServiceException ex) {
        AppError error = ex.getAppError() != null ? ex.getAppError() : AppErrorCode.UNKNOWN_ERROR;
        String message = resolveMessage(ex, error);
        log.error("Service failure code={} message={}", error.getErrorcode(), message, ex);
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, message, null));
    }

    @ExceptionHandler(AdapterException.class)
    public ResponseEntity<ApiResponse<Object>> handleAdapterException(AdapterException ex) {
        AppError error = ex.getAppError() != null ? ex.getAppError() : AppErrorCode.UNKNOWN_ERROR;
        String message = resolveMessage(ex, error);
        log.error("Downstream adapter failure code={} message={}", error.getErrorcode(), message, ex);
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, message, null));
    }

    @ExceptionHandler(CallNotPermittedException.class)
    public ResponseEntity<ApiResponse<Object>> handleCircuitOpen(CallNotPermittedException ex) {
        AppErrorCode error = AppErrorCode.CIRCUIT_IN_OPEN_STATE;
        log.error("Circuit open name={} message={}", ex.getCausingCircuitBreakerName(), ex.getMessage());
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, error.getMessage(), null));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Object>> handleGenericException(Exception ex) {
        log.error("Unhandled exception message={}", ex.getMessage(), ex);
        AppErrorCode error = AppErrorCode.UNKNOWN_ERROR;
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, error.getMessage(), null));
    }

    private ApiResponse<Object> body(AppError error, String message, String field) {
        return ApiResponse.failure(
                message,
                List.of(new ErrorDetail(error.getErrorcode(), message, field)),
                error.getHttpStatus().value(),
                traceSupport.currentTraceId());
    }

    private String resolveMessage(Throwable ex, AppError error) {
        String message = ex.getMessage();
        if (ValidationUtil.isBlank(message) || error.getErrorcode().equals(message)) {
            return error.getMessage();
        }
        return message;
    }
}
```
> `pojo/vos/ErrorResponse.java` is now unused — delete it (its fields are absorbed into `ApiResponse`).

---

## Sample bodies (after this set)

**200 `/home`**
```json
{ "data": { "familyId":"FAM1024","familyName":"...","circleStatus":"Active",
            "currentMember":{...},"members":[...],"activeAlertsCount":1 },
  "traceId":"b70f89b1","status":"SUCCESS","message":"Family home fetched successfully",
  "errors":null,"statusCode":200 }
```
**403**
```json
{ "data":null,"traceId":"b70f89b1","status":"FAILURE",
  "message":"caller is not a member of the requested circle",
  "errors":[{"code":"SH-40301","message":"caller is not a member of the requested circle","field":null}],
  "statusCode":403 }
```
**502 (circuit open)** → `code":"SH-50302"`, `statusCode":502`.

---

## Test notes (must update; mechanical)
- **FamilySafetyControllerTest** — the big flip: assert `$.data.familyId` (not `$.familyId`), add `$.status`=="SUCCESS"/"FAILURE", `$.statusCode`; the old `$.data` doesNotExist checks invert. Service stubs now return `ApiResponse.success(new HomeResponse(...), msg, trace)` and `ApiResponse.success(new MemberResponse(...6 args...), msg, trace)` / `new HistoryResponse(items)`.
- **HomeServiceImplTest** — construct `new HomeServiceImpl(profileService, networkAdapter, new HomeMapperImpl(new MemberMapperImpl(), historyProperties), traceSupport, new SimpleMeterRegistry())`; assert on `response.data().activeAlertsCount()` etc.; add a case: history `fetchHistory` throws `CallNotPermittedException` → `activeAlertsCount()==0` and the degrade counter incremented.
- **MemberServiceImplTest / HistoryServiceImplTest** — read payload via `response.data()`; `MemberResponse` now has 6 components.
- **GlobalExceptionHandlerTest** — body is `ApiResponse<Object>`: assert `status()`=="FAILURE", `data()`==null, `errors()`, `statusCode()`; add a `handleCircuitOpen` case.
- **NetworkAdapterTest** — unchanged (resilience AOP is not active in a plain unit test); optionally add a Spring slice test that opens a breaker and asserts `CallNotPermittedException`.
