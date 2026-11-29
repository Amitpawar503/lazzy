package com.airtel.online.safetyhub.pojo.vos.history;

import java.util.List;

/**
 * FLAT success envelope, consistent with {@code HomeResponse} and {@code MemberResponse}.
 * {@code transactionId} was removed so all three Layer-1 responses carry exactly the same
 * envelope trio ({@code responseCode}, {@code responseMessage}, {@code traceId}); the downstream
 * transaction id is no longer leaked to the app.
 */
public record HistoryResponse(
        List<HistoryItem> historyInfos,
        String responseCode,
        String responseMessage,
        String traceId
) {
}
