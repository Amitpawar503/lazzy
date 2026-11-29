# Test updates required to compile + pass

These follow mechanically from the two changes (new error body, `SH-` codes, `HistoryResponse` lost `transactionId`). Line references are to the `c129520` extract.

## 1. `GlobalExceptionHandlerTest`
The error body is now `{responseCode, responseMessage, statusCode, traceId, errors[{code,message,field}]}`.
- `adapterErrorUsesTechnicalShapeAndHttp502`: keep `HttpStatus.BAD_GATEWAY`; change expected code `"NET-002"` → `"SH-50302"`; message is now `"Family service failed"`; top-level JSON has 5 fields (`responseCode/responseMessage/statusCode/traceId/errors`), and `errors[0]` has `code/message/field` (no `type`). Update the `json.size()`/`errors[0].size()` assertions accordingly and assert `json.path("statusCode").asInt()==502`.
- `invalidRequestUsesBusinessShapeAndHttp400`: expected `errors[0].code` → `"SH-40001"`; drop the `type()`=="BUSINESS" assertion (or assert the top-level `responseCode`=="SH-40001"). Status stays 400.
- `unknownErrorUsesShortCode…`: code → `"SH-50000"`, message → `"Unexpected error occurred"`; status 500.

## 2. `FamilySafetyControllerTest`
- Every `new HistoryResponse(List.of(item), "0", "SUCCESS", "txn", "trace")` → drop the txn arg: `new HistoryResponse(List.of(item), "0", "SUCCESS", "trace")`.
- `historyForwardsFiltersAndRendersResponse`: remove `.andExpect(jsonPath("$.transactionId").value("txn"))` (history no longer returns `transactionId`).
- Error-path assertions that read `$.errors[0].type` → replace with `$.errors[0].code` (an `SH-` value) and/or `$.responseCode` + `$.statusCode`. E.g.:
  - `homeRejectsBlankHeaders` / `memberRejectsBlankAndMissingMandatoryHeaders`: `$.errors[0].type == "BUSINESS"` → `$.errors[0].code == "SH-40001"`, add `$.statusCode == 400`.
  - `validationErrorReturnsBadRequest`: `$.errors[0].code == "type is invalid"` → `"SH-40001"`; `$.errors[0].message == "type is invalid"` stays; drop `type`.
  - `missingMandatoryHeaderReturnsBadRequest`: `$.errors[0].code == "mandatory header is missing"` → `"SH-40001"`; drop `type`.
  - `memberReturnsBusinessErrorForBlankExplicitCaller`: `$.errors[0].code == "loginId is mandatory"` → `"SH-40001"`.
- New coverage worth adding: caller-not-in-circle now returns **403** (`homeService.fetchHome` throwing `CALLER_NOT_IN_CIRCLE` → `status().isForbidden()`, `$.responseCode=="SH-40301"`); member-not-found → **404**.

## 3. `HistoryServiceImplTest`
- `mapsNetworkHistoryAndReturnsAllStatusesByDefault`: remove `assertEquals("network-txn", response.transactionId())` (method gone). `response.responseCode()`/`responseMessage()` are now `"0"`/`"SUCCESS"`.
- `preservesDownstreamFailureMetadataAndMissingHistory`: the service no longer surfaces the downstream `"42"/"FAILED"` on the success path — assert `response.responseCode()=="0"` and `response.responseMessage()=="SUCCESS"`; keep `assertNull(response.historyInfos())`. (If you want to *fail* on a downstream non-zero code, that's finding F3 — a separate change.)

## 4. `SafetyHubAuditLoggingEventTest`
`resolveErrorCode` now returns the `SH-` code:
- `adapterFailuresUseTechnicalPerApiCode`: `verify(builder).setErrorCode("NET-001")` → `"SH-50302"`. (`setErrorType("TECHNICAL")` and `setStatusCode("502")` unchanged.)
- `invalidRequestsUseBusinessCode`: `verify(builder).setErrorCode("NETWORK_INVALID_REQUEST")` → `"SH-40001"`. (`setErrorType("BUSINESS")`, `setStatusCode("400")` unchanged — the audit layer still derives BUSINESS/TECHNICAL and 400/502 from the exception type, independent of this change.)

## 5. `NetworkAdapterTest` — no change needed
`getAppError()` still returns the per-API enum, and `getErrorcode()` for all four downstream enums is `"SH-50302"`, so `assertEquals(api.error.getErrorcode(), exception.getMessage())` still holds. The transport exceptions used (`IOException("io")`, `URISyntaxException`, `RestConnException("transport")`) are not timeouts, so they still map to the per-API 502. (Optionally add a case: a `SocketTimeoutException` cause → `getAppError() == DOWNSTREAM_TIMEOUT`.)
