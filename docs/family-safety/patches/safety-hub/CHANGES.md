# Safety-Hub — Change List

All changes in this patch set, file by file. Two logical changes:
**(1) Envelope drift → one flat envelope** · **(2) Error status + codes (`SH-` namespace, 403/404/429/504)**.
Baseline: `MYAIR-123570-Safety-Circle-APIs @ c129520`. Target shape: flat v1.2 swagger.

---

## Summary

| # | File | Status | Change | For |
|---|---|---|---|---|
| 1 | `exception/AppError.java` | changed | Added `getHttpStatus()`, `getType()`, `getMessage()` to the interface | 2 |
| 2 | `enums/errorcodes/AppErrorCode.java` | rewritten | Each code now carries `{SH-code, HttpStatus, type, message}`; `getErrorcode()` returns `SH-xxxxx`; added `AUTH_TOKEN_INVALID`, `RATE_LIMITED`, `DOWNSTREAM_TIMEOUT` | 2 |
| 3 | `exception/handler/GlobalExceptionHandler.java` | rewritten | Status derived from `error.getHttpStatus()`; canonical error body; new `MissingServletRequestParameterException` handler | 1, 2 |
| 4 | `pojo/vos/ErrorResponse.java` | changed | `{responseCode, responseMessage, statusCode, traceId, errors[]}` (was `{errors[], traceId}`) | 1 |
| 5 | `pojo/vos/ErrorDetail.java` | changed | `{code, message, field}` (was `{code, message, type}`) | 1 |
| 6 | `adapter/impl/NetworkAdapterImpl.java` | changed | Timeout detection → `DOWNSTREAM_TIMEOUT` (504); downstream HTTP 504/408 → 504 | 2 |
| 7 | `config/security/RestAuthenticationEntryPoint.java` | **new** | 401 now returns the `SH-40101` envelope | 2 |
| 8 | `config/security/SpringSecurityConfig.java` | changed | Wires the entry point into `httpBasic` + `exceptionHandling` | 2 |
| 9 | `pojo/vos/history/HistoryResponse.java` | changed | Dropped `transactionId` | 1 |
| 10 | `service/impl/HistoryServiceImpl.java` | changed | Emit `"0"/"SUCCESS"`; stop leaking downstream code/txn | 1 |
| 11 | `util/ValidationUtil.java` | changed | `requireNonBlankHeader` uses the human message | 2 |

Tests to update (details in `TEST-UPDATES.md`): `GlobalExceptionHandlerTest`, `FamilySafetyControllerTest`, `HistoryServiceImplTest`, `SafetyHubAuditLoggingEventTest`. `NetworkAdapterTest` — no change.

---

## Detailed changes

### 1. `exception/AppError.java` — interface widened
```
+ HttpStatus getHttpStatus();   // HTTP status for this error
+ String     getType();         // VALIDATION/AUTH/FORBIDDEN/RESOURCE_NOT_FOUND/RATE_LIMIT/DOWNSTREAM/UNKNOWN
+ String     getMessage();      // human-readable default message
  String      getErrorcode();   // now a stable SH-xxxxx id
```

### 2. `enums/errorcodes/AppErrorCode.java` — rewritten mapping
- Constructor now `(String errorCode, HttpStatus httpStatus, String type, String message)`.
- `getErrorcode()` returns the **`SH-` code** (was `NET-001`/`UCM-001`/human strings).
- Code → status map:
  - `SH-40001` **400** VALIDATION — `VALIDATION_FAILED, FAMILY_ID_MANDATORY, MEMBER_ID_MANDATORY, LOGIN_ID_MANDATORY, HISTORY_EVENT_TYPE_INVALID, HISTORY_SCOPE_INVALID, HISTORY_DATE_INVALID, HISTORY_MSISDN_INVALID, ID_MANDATORY, TYPE_MANDATORY, TYPE_INVALID, HEADER_MANDATORY, NETWORK_INVALID_REQUEST`
  - `SH-40101` **401** AUTH — `AUTH_TOKEN_INVALID` *(new)*
  - `SH-40301` **403** FORBIDDEN — `CALLER_NOT_IN_CIRCLE, HISTORY_ROLE_UNSUPPORTED`
  - `SH-40401` **404** RESOURCE_NOT_FOUND — `REQUESTED_MEMBER_NOT_IN_CIRCLE` *(moved 403→404)*, `PROFILE_NOT_FOUND, PARTY_GROUP_NOT_FOUND`
  - `SH-42901` **429** RATE_LIMIT — `RATE_LIMITED` *(new)*
  - `SH-50302` **502** DOWNSTREAM — `NETWORK_FETCH_DEVICE_STATUS_*, NETWORK_GET_FAMILY_*, NETWORK_GET_MEMBER_*, NETWORK_FETCH_HISTORY_*, UCM_FETCH_SAFETY_CIRCLE_PROFILE_*, CIRCUIT_IN_OPEN_STATE`
  - `SH-50401` **504** DOWNSTREAM — `DOWNSTREAM_TIMEOUT` *(new)*
  - `SH-50000` **500** UNKNOWN — `UNKNOWN_ERROR`
- All existing enum names kept, so call sites compile unchanged.

### 3. `exception/handler/GlobalExceptionHandler.java` — rewritten
- `ServiceException` / `AdapterException` → `ResponseEntity.status(error.getHttpStatus())` (was hard-coded 400 / 502). This is what makes **403 / 404 / 429 / 504** reachable.
- Error body builder → `ErrorResponse{responseCode=SH-code, responseMessage, statusCode, traceId, errors:[{code,message,field}]}`.
- `resolveMessage()` prefers a caller-supplied human message, else `error.getMessage()` (so a body never shows the raw `SH-` code as its message).
- **New** `@Override handleMissingServletRequestParameter` → `SH-40001` 400 (was Spring `ProblemDetail`).
- `handleMethodArgumentNotValid` now fills `errors[].field` from the first field error.
- Kept: missing-header, service, adapter, generic handlers.

### 4. `pojo/vos/ErrorResponse.java`
```
- record ErrorResponse(List<ErrorDetail> errors, String traceId)
+ record ErrorResponse(String responseCode, String responseMessage, Integer statusCode, String traceId, List<ErrorDetail> errors)
```

### 5. `pojo/vos/ErrorDetail.java`
```
- record ErrorDetail(String code, String message, String type)
+ record ErrorDetail(String code, String message, String field)
```

### 6. `adapter/impl/NetworkAdapterImpl.java`
- `downstreamFailure(...)` now maps a **timeout** cause (`SocketTimeoutException` / `TimeoutException` / message contains “timed out”) to `DOWNSTREAM_TIMEOUT` (504); other transport failures stay per-API 502.
- `requireResponse(...)` maps a downstream **HTTP 504/408** to `DOWNSTREAM_TIMEOUT` (504) before the generic 502 path.
- Added `isTimeout(Throwable)` helper (cause-chain scan).

### 7. `config/security/RestAuthenticationEntryPoint.java` — new
- `implements AuthenticationEntryPoint`; writes `ErrorResponse{SH-40101, 401, traceId, errors[]}` as JSON.

### 8. `config/security/SpringSecurityConfig.java`
- Injects `RestAuthenticationEntryPoint`; wires it via `.httpBasic(h -> h.authenticationEntryPoint(entryPoint))` and `.exceptionHandling(e -> e.authenticationEntryPoint(entryPoint))`.
- No change to users/authorities/BCrypt (out of scope).

### 9. `pojo/vos/history/HistoryResponse.java`
```
- record HistoryResponse(List<HistoryItem> historyInfos, String responseCode, String responseMessage, String transactionId, String traceId)
+ record HistoryResponse(List<HistoryItem> historyInfos, String responseCode, String responseMessage, String traceId)
```

### 10. `service/impl/HistoryServiceImpl.java`
```
- return new HistoryResponse(items, response.responseCode(), response.responseMessage(), response.transactionId(), traceSupport.currentTraceId());
+ return new HistoryResponse(items, SUCCESS_RESPONSE_CODE, SUCCESS_RESPONSE_MESSAGE, traceSupport.currentTraceId());
```
- Added static imports for `SUCCESS_RESPONSE_CODE` / `SUCCESS_RESPONSE_MESSAGE`.

### 11. `util/ValidationUtil.java`
```
- throw new ServiceException(error.getErrorcode() + ": " + headerName, error);
+ throw new ServiceException(error.getMessage() + ": " + headerName, error);
```
so the body reads “Mandatory header is missing: X-Consumer-Name” instead of “SH-40001: …”.

---

## Behaviour before → after

| Scenario | Before | After |
|---|---|---|
| Caller not in circle | 400, `code:"caller is not a member…"` | **403**, `code:"SH-40301"` |
| Member/family/profile not found | 400 | **404**, `SH-40401` |
| Downstream timeout | 502, `NET-00x` | **504**, `SH-50401` |
| Missing auth token | 401, empty body | **401**, `SH-40101` envelope |
| Missing `familyId` query param | Spring `ProblemDetail` | **400**, `SH-40001` envelope |
| Downstream failed | 502, `NET-00x`/`UCM-001` | **502**, `SH-50302` |
| Rate limit (`RATE_LIMITED` thrown) | n/a | **429**, `SH-42901` |
| Success body (all 3 reads) | Home/Member 3 fields; History +`transactionId` + downstream code | all 3: `{…, responseCode:"0", responseMessage:"SUCCESS", traceId}` |
| Error body | `{errors[{code,message,type}], traceId}` | `{responseCode, responseMessage, statusCode, traceId, errors[{code,message,field}]}` |

## Out of scope (separate findings)
- 429 **enforcing** filter (only the mapping is wired).
- Resilience4j `@CircuitBreaker`/`@Retry` wiring (`CIRCUIT_IN_OPEN_STATE` mapping is ready).
- `/history` caller-authorization gap; BCrypt strength / committed creds.
