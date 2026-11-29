# Safety-Hub patch set — per-file change list

Branch target: `MYAIR-123570-Safety-Circle-APIs` (base `c129520`).
Two changes: **(1) one canonical flat envelope**, **(2) error status + `SH-` code mapping**.
Legend: 🟦 = new file · ✏️ = modified file.

---

## 1. `exception/AppError.java` ✏️  (Change 2)
Interface extended from one method to four, so the handler can derive everything from the error:
- **Added** `HttpStatus getHttpStatus()` — HTTP status to return.
- **Added** `String getType()` — category (VALIDATION / AUTH / FORBIDDEN / RESOURCE_NOT_FOUND / RATE_LIMIT / DOWNSTREAM / UNKNOWN).
- **Added** `String getMessage()` — human default message.
- `String getErrorcode()` **kept**, but its meaning is now a stable `SH-xxxxx` client code.
- **Added** import `org.springframework.http.HttpStatus`.

## 2. `enums/errorcodes/AppErrorCode.java` ✏️  (Change 2)
Rewritten from a single-string enum to a 4-attribute mapping `(SH code, HttpStatus, type, message)`.
- Constructor changed `AppErrorCode(String)` → `AppErrorCode(String errorCode, HttpStatus httpStatus, String type, String message)`.
- **Added** fields `httpStatus`, `type`, `message` + getters `getHttpStatus()`, `getType()`, `getMessage()`.
- `getErrorcode()` now returns a **`SH-xxxxx`** value (was `NET-001`, `UCM-001`, or human strings like `"familyId is mandatory"`).
- **Added** import `org.springframework.http.HttpStatus`.
- **New constants:** `AUTH_TOKEN_INVALID` (401/SH-40101), `RATE_LIMITED` (429/SH-42901), `DOWNSTREAM_TIMEOUT` (504/SH-50401).
- **Re-mapped statuses** (previously implicit via the handler):
  - `CALLER_NOT_IN_CIRCLE`, `HISTORY_ROLE_UNSUPPORTED` → **403** SH-40301.
  - `REQUESTED_MEMBER_NOT_IN_CIRCLE` → **404** SH-40401 (was effectively 400; treated as not-found).
  - `PROFILE_NOT_FOUND`, `PARTY_GROUP_NOT_FOUND` → **404** SH-40401.
  - all `NETWORK_*_DOWNSTREAM_EXCEPTION`, `UCM_*_DOWNSTREAM_EXCEPTION`, `CIRCUIT_IN_OPEN_STATE` → **502** SH-50302.
  - all validation constants (`FAMILY_ID_MANDATORY`, `TYPE_INVALID`, `HEADER_MANDATORY`, `HISTORY_*`, `NETWORK_INVALID_REQUEST`, …) → **400** SH-40001.
  - `UNKNOWN_ERROR` → **500** SH-50000.
- All original enum **names preserved** (no call-site breakage).

## 3. `pojo/vos/ErrorDetail.java` ✏️  (Change 1)
- Field **`type` → `field`**: record is now `{ code, message, field }` (was `{ code, message, type }`), matching swagger v1.2 `ApiError`. Category is no longer serialised here.

## 4. `pojo/vos/ErrorResponse.java` ✏️  (Change 1)
- Shape changed from `{ errors[], traceId }` to the canonical **`{ responseCode, responseMessage, statusCode, traceId, errors[] }`**, so error and success share the leading `responseCode/responseMessage/traceId`.

## 5. `exception/handler/GlobalExceptionHandler.java` ✏️  (Change 2)
- Error **status now derived** from `error.getHttpStatus()` — removed the hard-coded `ServiceException → 400` and `AdapterException → 502`.
- Error **body** rebuilt via `body(error, message, field)` → `new ErrorResponse(code, message, statusCode, traceId, [ErrorDetail(code,message,field)])`.
- **Added** `@Override handleMissingServletRequestParameter(...)` → 400 `SH-40001` envelope (was Spring's default `ProblemDetail`).
- `handleMethodArgumentNotValid` now also extracts the offending **field** name.
- **Added** `resolveMessage(ex, error)` helper — prefers a caller-supplied human message, falls back to `error.getMessage()` when the exception message is blank or is just the `SH` code.
- `handleServiceException` / `handleAdapterException` / `handleGenericException` / `handleMissingRequestHeader` **kept**, re-pointed at the new body + status.
- Imports **added**: `DefaultMessageSourceResolvable`, `FieldError`, `MissingServletRequestParameterException`, `AppError`, `ValidationUtil`; **removed**: `CommonConstants`, `HttpStatus` (no longer hard-coded).

## 6. `adapter/impl/NetworkAdapterImpl.java` ✏️  (Change 2)
- **Added timeout detection** so a downstream timeout maps to **504 SH-50401** instead of 502:
  - `downstreamFailure(...)` now routes a transport timeout to `DOWNSTREAM_TIMEOUT` (checks the cause chain for `SocketTimeoutException` / `TimeoutException` / a “timed out” message via new `isTimeout(Throwable)`).
  - `requireResponse(...)` now maps a downstream **HTTP 504/408** to `DOWNSTREAM_TIMEOUT` before the generic 502 path.
- **Added** constants `HTTP_REQUEST_TIMEOUT=408`, `HTTP_GATEWAY_TIMEOUT=504`; imports `SocketTimeoutException`, `TimeoutException`.
- All four public methods, validation, and the per-API error codes **unchanged**.

## 7. `config/security/RestAuthenticationEntryPoint.java` 🟦  (Change 2)
- **New** `AuthenticationEntryPoint` that writes the canonical **401 `SH-40101`** `ErrorResponse` JSON (was Spring Security's default empty 401). Uses `TraceSupport` + `ObjectMapper`.

## 8. `config/security/SpringSecurityConfig.java` ✏️  (Change 2)
- **Injected** `RestAuthenticationEntryPoint`.
- Wired it on both `httpBasic(...)` and `exceptionHandling(...)` so unauthenticated calls return the `SH-40101` envelope.
- In-memory user, `authorizeHttpRequests` allow-list, CSRF disable, `BCrypt(4)` **unchanged** (BCrypt strength / creds are out of scope — finding F4).

## 9. `pojo/vos/history/HistoryResponse.java` ✏️  (Change 1)
- **Removed `transactionId`** → `{ historyInfos, responseCode, responseMessage, traceId }`, so all three Layer-1 reads share the same envelope trio.

## 10. `service/impl/HistoryServiceImpl.java` ✏️  (Change 1)
- Success now returns **`"0" / "SUCCESS"`** (`SUCCESS_RESPONSE_CODE` / `SUCCESS_RESPONSE_MESSAGE`) + `traceId`, instead of passing the **downstream** `responseCode`/`responseMessage`/`transactionId` through.
- Construction updated to the 4-arg `HistoryResponse` (dropped the `transactionId` argument).
- **Added** static imports for the two `CommonConstants` success constants. Validation + scope-filter logic **unchanged**.

## 11. `util/ValidationUtil.java` ✏️  (Change 2, supporting)
- `requireNonBlankHeader(...)` now builds the message from **`error.getMessage()`** (human) instead of `error.getErrorcode()`, so a missing header reads `"Mandatory header is missing: X-Consumer-Name"` now that `getErrorcode()` returns an `SH` code. All other helpers **unchanged**.

---

## Supporting docs (not code)
- **`README.md`** 🟦 — overview of both changes, before/after tables, scope notes, file map.
- **`TEST-UPDATES.md`** 🟦 — exact edits for the 4 affected tests (`GlobalExceptionHandlerTest`, `FamilySafetyControllerTest`, `HistoryServiceImplTest`, `SafetyHubAuditLoggingEventTest`); `NetworkAdapterTest` needs none.

## Files **not** changed (success envelopes already conformant)
- `pojo/vos/home/HomeResponse.java` and `pojo/vos/member/MemberResponse.java` already end with `{ …, responseCode, responseMessage, traceId }`; they are now consistent with `HistoryResponse` without edits.

## Net effect
- **Envelope:** success = `{…payload, responseCode:"0", responseMessage:"SUCCESS", traceId}` on all three reads; error = `{responseCode, responseMessage, statusCode, traceId, errors[{code,message,field}]}`.
- **Errors:** 400 / 401 / 403 / 404 / 429 / 500 / 502 / 504 all reachable with `SH-xxxxx` codes.
