# Safety-Hub patch set — Envelope drift + Error status/codes

Two code changes for the `MYAIR-123570-Safety-Circle-APIs` service. Files here mirror the real package
path under `src/main/java/...`; copy each over its counterpart. Test adjustments are in
`TEST-UPDATES.md`.

**Design decision:** the code becomes the single source of truth, aligned to the **flat v1.2 envelope**
already published in this repo's `befe-layer1-swagger.json`. No `data` wrapper; one error shape; `SH-`
codes everywhere.

---

## Change 1 — Envelope drift → one canonical flat envelope

All three Layer-1 reads now carry the **same** success trio and share it with the error body.

| | Success | Error |
|---|---|---|
| **Before** | Home/Member: `{…, responseCode, responseMessage, traceId}`; History **also** had `transactionId`, and passed the **downstream** code through | `{ errors[], traceId }` only (no status/message/statusCode) |
| **After** | **All three**: `{…, responseCode:"0", responseMessage:"SUCCESS", traceId}` | `{ responseCode, responseMessage, statusCode, traceId, errors[] }` |

Files:
- `pojo/vos/history/HistoryResponse.java` — dropped `transactionId`.
- `service/impl/HistoryServiceImpl.java` — emit `"0"/"SUCCESS"` (stop leaking the downstream code/txn).
- `pojo/vos/ErrorResponse.java` — now `{responseCode, responseMessage, statusCode, traceId, errors}`.
- `pojo/vos/ErrorDetail.java` — `{code, message, field}` (was `{code, message, type}`; category moved to the enum, off the wire).

Home/Member success records already carried exactly `{…, responseCode, responseMessage, traceId}`, so they are unchanged — they are now consistent with History.

## Change 2 — Error status + codes (403/404/429/504 + `SH-` namespace reachable)

The `AppErrorCode` enum is now the single mapping of **business error → {`SH-xxxxx` code, HTTP status, category, message}**, and the handler derives the status from the error instead of hard-coding 400/502.

| Case | Before | After |
|---|---|---|
| Caller not in circle | 400 BUSINESS | **403** `SH-40301` |
| Family/member/profile not found | 400 | **404** `SH-40401` |
| Downstream **timeout** | 502 | **504** `SH-50401` (detected in the adapter) |
| Missing auth token | Spring default 401 (empty) | **401** `SH-40101` via `RestAuthenticationEntryPoint` |
| Missing required query param | Spring `ProblemDetail` | **400** `SH-40001` envelope |
| Rate limit | — | **429** `SH-42901` reachable when a limiter throws `RATE_LIMITED` (enforcing filter is a separate infra task — not included) |
| Downstream failed | 502 `NET-00x`/`UCM-001` | **502** `SH-50302` |
| Unexpected | 500 | **500** `SH-50000` |

Files:
- `exception/AppError.java` — interface extended with `getHttpStatus()`, `getType()`, `getMessage()`.
- `enums/errorcodes/AppErrorCode.java` — rewritten; `getErrorcode()` now returns the stable `SH-` code.
- `exception/handler/GlobalExceptionHandler.java` — status from `error.getHttpStatus()`; canonical body; new handlers for `MissingServletRequestParameterException` (400) — plus the existing header/validation/service/adapter/generic handlers.
- `adapter/impl/NetworkAdapterImpl.java` — timeout detection (transport `SocketTimeoutException`/`TimeoutException`/“timed out”, and a downstream HTTP 504/408) → `DOWNSTREAM_TIMEOUT` (504).
- `config/security/RestAuthenticationEntryPoint.java` (new) + `config/security/SpringSecurityConfig.java` — 401 now returns the `SH-40101` envelope.
- `util/ValidationUtil.java` — `requireNonBlankHeader` uses the human message so bodies read “Mandatory header is missing: X-Consumer-Name”.

### Notes / deliberately out of scope
- **429 enforcement** (the actual per-MSISDN limiter filter) is infra — only the error mapping is wired, so the shape is correct when a limiter is added.
- **Resilience4j wiring** (`@CircuitBreaker`/`@Retry`) and the `/history` **authorization gap** are separate findings (F1/F2 in the code analysis), not part of these two changes. `CIRCUIT_IN_OPEN_STATE` is mapped (→502) so it's ready when the breaker is annotated.
- `BCrypt(4)` / committed creds (F4) untouched here.

### Why `field` not `type` on `ApiError`
The published v1.2 swagger uses `{code, message, field}`. The useful BUSINESS/TECHNICAL (for audit) and VALIDATION/AUTH/… category (for routing) still exist — audit derives BUSINESS/TECHNICAL from the exception type as before, and the VALIDATION/AUTH/FORBIDDEN/… category lives on `AppErrorCode.getType()`. Keeping it off the wire avoids a fourth competing shape. If you'd rather expose the category, add `type` back to `ErrorDetail` and populate from `error.getType()` — one line.
