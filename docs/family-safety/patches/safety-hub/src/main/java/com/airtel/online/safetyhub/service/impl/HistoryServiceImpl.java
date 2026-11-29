package com.airtel.online.safetyhub.service.impl;

import com.airtel.online.safetyhub.adapter.NetworkAdapter;
import com.airtel.online.safetyhub.config.properties.HistoryProperties;
import com.airtel.online.safetyhub.enums.HistoryEventType;
import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.exception.ServiceException;
import com.airtel.online.safetyhub.pojo.vos.history.HistoryItem;
import com.airtel.online.safetyhub.pojo.vos.history.HistoryRequest;
import com.airtel.online.safetyhub.pojo.vos.history.HistoryResponse;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryRequest;
import com.airtel.online.safetyhub.pojo.vos.network.NetworkHistoryInfo;
import com.airtel.online.safetyhub.service.HistoryService;
import com.airtel.online.safetyhub.util.TraceSupport;
import com.airtel.online.safetyhub.util.ValidationUtil;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.List;
import java.util.Set;
import java.util.ArrayList;

import static com.airtel.online.safetyhub.constants.CommonConstants.SUCCESS_RESPONSE_CODE;
import static com.airtel.online.safetyhub.constants.CommonConstants.SUCCESS_RESPONSE_MESSAGE;

@Service
@RequiredArgsConstructor
public class HistoryServiceImpl implements HistoryService {

    private static final String SCOPE_ALL = "all";
    private static final String SCOPE_ACTIVE = "active";
    private static final String SCOPE_HISTORY = "history";

    private final NetworkAdapter networkAdapter;
    private final HistoryProperties historyProperties;
    private final TraceSupport traceSupport;

    @Override
    public HistoryResponse fetchHistory(HistoryRequest request) {
        ValidationUtil.requireNonNull(request, AppErrorCode.NETWORK_INVALID_REQUEST);
        ValidationUtil.requireNonBlank(request.familyId(), AppErrorCode.FAMILY_ID_MANDATORY);
        if (request.msisdn() != null && request.msisdn().isBlank()) {
            throw failure(AppErrorCode.HISTORY_MSISDN_INVALID);
        }
        if (request.eventType() != null) {
            HistoryEventType.fromValue(request.eventType());
        }
        String defaultScope = request.scope() == null ? SCOPE_ALL : request.scope();
        if (!Set.of(SCOPE_ALL, SCOPE_ACTIVE, SCOPE_HISTORY).contains(defaultScope)) {
            throw failure(AppErrorCode.HISTORY_SCOPE_INVALID);
        }
        // Caller identity and UCM role authorization remain an open integration point;
        // circle membership is not verified until that integration is implemented.
        // Never trust a client-supplied role until it can be verified against UCM.
        if (request.role() != null) {
            throw failure(AppErrorCode.HISTORY_ROLE_UNSUPPORTED);
        }
        LocalDate from = parseDate(request.fromDate());
        LocalDate to = parseDate(request.toDate());
        if (from != null && to != null && from.isAfter(to)) {
            throw failure(AppErrorCode.HISTORY_DATE_INVALID);
        }
        List<String> statuses = switch (defaultScope) {
            case SCOPE_ACTIVE -> historyProperties.getActiveStatuses();
            case SCOPE_HISTORY -> historyProperties.getHistoryStatuses();
            default -> List.of();
        };
        if (!SCOPE_ALL.equals(defaultScope) && (statuses == null || statuses.isEmpty())) {
            throw new IllegalStateException("History scope statuses are not configured: " + defaultScope);
        }
        var networkRequest = new NetworkHistoryRequest(request.familyId(), request.msisdn(),
                request.eventType(), request.fromDate(), request.toDate());
        var response = networkAdapter.fetchHistory(networkRequest);
        List<HistoryItem> items = mapHistoryItems(response.historyInfos(), request.familyId(), defaultScope, statuses);
        // BEFE success envelope is "0"/"SUCCESS"; the downstream code/transactionId are not surfaced.
        return new HistoryResponse(items, SUCCESS_RESPONSE_CODE, SUCCESS_RESPONSE_MESSAGE, traceSupport.currentTraceId());
    }

    private List<HistoryItem> mapHistoryItems(List<NetworkHistoryInfo> historyInfos, String familyId,
                                              String scope, List<String> statuses) {
        if (historyInfos == null) {
            return null;
        }

        List<HistoryItem> items = new ArrayList<>();
        for (NetworkHistoryInfo info : historyInfos) {
            if (info == null || !familyId.equals(info.familyId())) {
                throw new AdapterException(AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION.getErrorcode(),
                        AppErrorCode.NETWORK_FETCH_HISTORY_DOWNSTREAM_EXCEPTION);
            }
            boolean matchesScope = SCOPE_ALL.equals(scope) || statuses.stream()
                    .anyMatch(status -> status != null && status.equalsIgnoreCase(info.status()));
            if (matchesScope) {
                items.add(new HistoryItem(info.eventId(), info.eventType(), info.eventTimestamp(),
                        info.targetMsisdn(), info.status(), info.message(), info.additionalData()));
            }
        }
        return List.copyOf(items);
    }

    private LocalDate parseDate(String value) {
        if (value == null) {
            return null;
        }
        try {
            return LocalDate.parse(value);
        } catch (DateTimeParseException ex) {
            throw failure(AppErrorCode.HISTORY_DATE_INVALID);
        }
    }

    private ServiceException failure(AppErrorCode error) {
        return new ServiceException(error.getErrorcode(), error);
    }
}
