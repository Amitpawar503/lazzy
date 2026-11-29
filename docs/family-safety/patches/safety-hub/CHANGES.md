# Safety-Hub patch set — manifest of 13 created files

Two code changes: **(1) Envelope drift → one flat envelope** and **(2) Error status + codes**.
All paths are relative to this folder (`docs/family-safety/patches/safety-hub/`). Source files mirror the
real package path — copy each over its counterpart in the `MYAIR-123570-Safety-Circle-APIs` service.

| # | File | New / Modified | Change | For |
|---|---|---|---|---|
| 1 | `src/main/java/com/airtel/online/safetyhub/exception/AppError.java` | Modified | Interface extended with `getHttpStatus()`, `getType()`, `getMessage()` | C2 |
| 2 | `src/main/java/com/airtel/online/safetyhub/enums/errorcodes/AppErrorCode.java` | Modified | Rewritten: each code carries `SH-xxxxx` + HTTP status + category + message; `getErrorcode()` now returns the `SH-` code; adds `AUTH_TOKEN_INVALID`, `RATE_LIMITED`, `DOWNSTREAM_TIMEOUT`; `REQUESTED_MEMBER_NOT_IN_CIRCLE` → 404 | C2 |
| 3 | `src/main/java/com/airtel/online/safetyhub/pojo/vos/ErrorDetail.java` | Modified | `{code, message, field}` (was `{code, message, type}`) | C1 |
| 4 | `src/main/java/com/airtel/online/safetyhub/pojo/vos/ErrorResponse.java` | Modified | Canonical flat error envelope `{responseCode, responseMessage, statusCode, traceId, errors[]}` | C1 |
| 5 | `src/main/java/com/airtel/online/safetyhub/exception/handler/GlobalExceptionHandler.java` | Modified | Derives HTTP status from `error.getHttpStatus()`; canonical body; new `MissingServletRequestParameterException` handler (400); 403/404/429/504 now reachable | C1 + C2 |
| 6 | `src/main/java/com/airtel/online/safetyhub/adapter/impl/NetworkAdapterImpl.java` | Modified | Timeout detection (`SocketTimeoutException`/`TimeoutException`/"timed out", downstream HTTP 504/408) → `DOWNSTREAM_TIMEOUT` (504) | C2 |
| 7 | `src/main/java/com/airtel/online/safetyhub/config/security/RestAuthenticationEntryPoint.java` | **New** | Returns the `SH-40101` error envelope on a 401 instead of Spring's empty 401 | C2 |
| 8 | `src/main/java/com/airtel/online/safetyhub/config/security/SpringSecurityConfig.java` | Modified | Wires `RestAuthenticationEntryPoint` into `httpBasic` + `exceptionHandling` | C2 |
| 9 | `src/main/java/com/airtel/online/safetyhub/pojo/vos/history/HistoryResponse.java` | Modified | Dropped `transactionId`; now `{historyInfos, responseCode, responseMessage, traceId}` | C1 |
| 10 | `src/main/java/com/airtel/online/safetyhub/service/impl/HistoryServiceImpl.java` | Modified | Emits `"0"/"SUCCESS"`; stops leaking downstream code/txn | C1 |
| 11 | `src/main/java/com/airtel/online/safetyhub/util/ValidationUtil.java` | Modified | `requireNonBlankHeader` uses the human message (not the `SH-` code) | C2 |
| 12 | `README.md` | **New (doc)** | Rationale + before/after tables + out-of-scope notes | — |
| 13 | `TEST-UPDATES.md` | **New (doc)** | Exact edits for the 4 affected test files (`NetworkAdapterTest` needs none) | — |

**Legend:** C1 = Change 1 (envelope), C2 = Change 2 (error status/codes). "Modified" = full replacement file
provided for an existing class; "New" = a class/doc that didn't exist before.

**Counts:** 13 files total — 11 Java (2 brand-new classes: #7, and the rest full-replacement) + 2 docs.
Separately, 4 **test** files need the mechanical edits in `TEST-UPDATES.md` (not counted among these 13).
