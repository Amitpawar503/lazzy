# BEFE Layer-1 — Binding & Gap Analysis

**Date:** 29 Nov 2026
**Inputs:** `befe-layer1-swagger(4).html` (App→Channel-BE contract), `swagger-api-docs-FSC_v2.0.html` (downstream FSC), `befe-layer1-api-contract-confluence.pdf` (contract doc, page v1.1), and the `MYAIR-123570-Safety-Circle-APIs @ c129520` controller code.
**Question answered:** which Layer-1 flows are **bound** (wired controller → downstream) vs **missing**, and whether all use cases + error handling from `swagger(4)` are covered.

---

## 0. First, the envelope drift (read this before the tables)

The three contract artifacts and the code are on **three different envelopes**. This is the single biggest reconciliation item — the code does **not** implement `swagger(4)`'s envelope.

| Artifact | Success envelope | Error envelope | `ApiError` id field |
|---|---|---|---|
| **swagger(4)** (you call this the controller contract) | `{ data:{…}, traceId, status, message, errors, statusCode }` wrapper | `{ data:null, traceId, status, message, errors[], statusCode }` | `field` |
| **Confluence** (v1.1) | **flat** `…payload, responseCode, responseMessage, transactionId, traceId` | `{ status, message, httpStatusCode, traceId, errors[] }` | `type` |
| **Git code** (`c129520`) | **flat** `…payload, responseCode, responseMessage, traceId` (+`transactionId` on `/history` only) | `{ errors[], traceId }` only | `type` |

**Finding E0.** The git controller follows the **Confluence flat** success shape, not `swagger(4)`'s `{data,…,statusCode}` wrapper. So if `swagger(4)` is the authoritative controller contract, the code is non-conformant on the envelope for **every** endpoint. Its error body is also a reduced subset — it drops `status`, `message`, and `statusCode`/`httpStatusCode`. **Pick one envelope and align all three + the code.** (My recommendation: the flat `responseCode/responseMessage/traceId` the code already emits, then update `swagger(4)` to match — which is what the v1.2 swagger in this repo already did.)

---

## 1. Endpoint binding matrix

| Layer-1 endpoint (contract) | Git controller | Bound? | Notes |
|---|---|---|---|
| `GET /home?familyId&msisdn` | `FamilySafetyController.fetchHome` → `HomeService` | ✅ **Bound** | Identity + device status wired; **alerts/check-in not wired** (see §3) |
| `GET /members/{membershipId}?familyId` | `FamilySafetyController.fetchMember` → `MemberService` | ⚠️ **Bound, different URI** | Code exposes `GET /member?familyId&memberId` (query param, singular) — **not** the `/members/{membershipId}` path the contract + FSC-resolution note specify |
| `GET /history?familyId&…` | `FamilySafetyController.fetchHistory` → `HistoryService` | ✅ **Bound** | `history/fetch` wired; **role scoping + UCM titles not wired** (see §3) |
| — | `POST /family-safety/profile` (UCM passthrough) | ➕ **Extra** | Not part of the Layer-1 contract; legacy/debug profile read |

---

## 2. Downstream FSC v2.0 coverage

FSC v2.0 exposes 15 operations. The BEFE `NetworkConnector`/`UcmConnector` wire only four FSC reads + UCM:

| FSC v2.0 operation | Wired by BEFE? | Used for |
|---|---|---|
| `GET /api/v1/family/get` | ✅ | `/home` family identity |
| `GET /api/v1/member/get` | ✅ | `/member` identity |
| `GET /api/v1/device/status/fetch` | ✅ | `/home` + `/member` device status |
| `GET /api/v1/history/fetch` | ✅ | `/history` |
| `GET /api/v1/trigger/checkin/status/check` | ❌ **Not wired** | **Needed by `/member`** for `latestCheckIn`/`checkInHistory` — **this is the key missing read** |
| `POST /api/v1/trigger/checkin/` (create/response/dismiss/pause/resume) | ❌ | Check-in write flows (future BEFE endpoint, not Layer-1) |
| `POST /api/v1/trigger/sos/`, `/sos/cancel`, `/sos/status/check` | ❌ | SOS flows (stub `/protection`, `/safety-events`) |
| `POST /api/v1/alarm/incoming`, `/alarm/sos/kill` | ❌ | Alarm ingestion (not a Layer-1 read) |
| `POST /api/v1/family/save`, `/member/save`, `/member/delete`, `/member/role/update` | ❌ | Circle write flows (not Layer-1) |
| UCM `fetchSafetyCircleProfile` | ✅ | `/home` + `/member` membership/relationship/roles |

**Finding D1.** `trigger/checkin/status/check` **exists downstream** and the `/member` contract requires it, but BEFE does not call it → `latestCheckIn`/`checkInHistory` come back null. This is a *wire-up gap*, not a missing downstream.
**Finding D2.** UCM `displayName`/titles enrichment is **not** wired into `/home` or `/history` (the code's `HistoryItem` has no `displayName` field at all), though the contract shows it on every card and history row.
**Finding D3.** No **Whalebone** connector exists → `deviceSafety`/`parental` have no source (genuinely missing downstream, as the contract already marks "advanced feature").

---

## 3. Field-level source status (what actually populates)

Legend: ✅ bound · 🟡 null (placeholder, downstream exists but unwired) · ⛔ null (no downstream yet) · ✖ dropped/shape-changed vs contract

### `/home`
| Contract field | Status | Source / note |
|---|---|---|
| `familyId`, `familyName`, `circleStatus` | ✅ | FSC `family/get` + UCM |
| `me` → code `currentMember` | ✖ renamed | contract `me`; code `currentMember` |
| `members[]` (identity/role/status) | ✅ | UCM circleMembers + FSC family members |
| `signals` → code `deviceStatus` | ✖ shape | contract `signals` (battery/ringer/network/reachability/available); code `deviceStatus` (8-field) from `device/status/fetch`. **Field names differ** |
| `responders[]` | ✖ dropped | not in code response |
| `activeAlertsCount` | 🟡 null | `history/fetch` **not called** on `/home` |
| per-member `activeAlert` | 🟡 null | needs `history/fetch`; not wired |
| `latestCheckInSummary`, `featuresBrokenHint` | 🟡 null | not computed yet |

### `/members/{membershipId}`
| Contract field | Status | Source / note |
|---|---|---|
| `member` (`MemberInfo`, no signals) | ✖ shape | code returns `MemberDetails` **with `deviceStatus` nested inside** the member; contract keeps member identity-only with device state external |
| `deviceDetail` (20+ fields: phoneOff, reachable, lockState, simStatus, checkinWorking, sosWorking, location…) | ✖ **not produced** | code maps only the 8-field `deviceStatus`; the rich `DeviceDetail` block is absent |
| `services[]` | ⛔ null | no Network service-health source wired |
| `latestCheckIn`, `checkInHistory[]` | 🟡 null | **`trigger/checkin/status/check` exists but unwired** (D1) |
| `activeAlert` | 🟡 null | needs history; unwired |
| `safetyReportUrl` | ⛔ null | no Safety-Report source |
| `deviceSafety`, `parental` | ⛔ null | no Whalebone connector |

### `/history`
| Contract field | Status | Source / note |
|---|---|---|
| `historyInfos[]` (eventId, type, timestamp, memberMsisdn, status, message) | ✅ | FSC `history/fetch` |
| `displayName` per entry | ✖ absent | UCM titles **not wired**; code `HistoryItem` has no `displayName` field (D2) |
| role-scoped visibility (who-sees-what matrix) | ⛔ not implemented | code **rejects** any `role` param (`HISTORY_ROLE_UNSUPPORTED` → 400) and does not re-derive role from token |

---

## 4. Error-handling coverage vs `swagger(4)`

`swagger(4)` specifies these 8 cases **per endpoint**, with `SH-xxxxx` codes. Git `GlobalExceptionHandler` mapping:

| Contract (swagger4) | Expected | Git behaviour | Covered? |
|---|---|---|---|
| **400** `SH-40001` VALIDATION | validation / missing `familyId` | `MethodArgumentNotValid` + `MissingRequestHeader` → 400; but **missing `@RequestParam familyId` → Spring default `ProblemDetail`** (not the envelope) | ⚠️ partial |
| **401** `SH-40101` AUTH | missing/invalid token | Spring Security emits its own 401, **not** the error envelope; `SH-40101` never produced | ❌ |
| **403** `SH-40301` FORBIDDEN | caller not in circle / not allowed | `CALLER_NOT_IN_CIRCLE`, `REQUESTED_MEMBER_NOT_IN_CIRCLE` are `ServiceException` → **mapped to 400 BUSINESS**, not 403 | ❌ **wrong status** |
| **404** `SH-40401` NOT_FOUND | family/member not found | `PROFILE_NOT_FOUND`, `PARTY_GROUP_NOT_FOUND` → `ServiceException` → **400**, not 404 | ❌ **wrong status** |
| **429** `SH-42901` RATE_LIMIT | per-MSISDN rate limit | no rate limiting implemented | ❌ |
| **500** `SH-50000` UNKNOWN | unexpected | generic `Exception` → 500 | ✅ |
| **502** `SH-50302` DOWNSTREAM | downstream failed | `AdapterException` → 502 | ✅ status, ✖ **code** |
| **504** `SH-50401` DOWNSTREAM | downstream **timed out** | timeout folds into `AdapterException` → **502**, no distinct 504 | ❌ |

**Finding E1 (status mapping).** Authorization (**403**) and not-found (**404**) both collapse to **400**, and **timeout (504)** collapses to **502**. Only 400/500/502 are reachable today. A client coding against `swagger(4)`'s status/`SH-code` contract will mis-handle auth, not-found, rate-limit and timeout.
**Finding E2 (error codes).** The client-facing `code` values are `NET-001..004`, `UCM-001`, and human strings like `"familyId is mandatory"` / `"type is invalid"` — **not** the `SH-xxxxx` namespace the contract (and all three error tables) promise. Introduce an `AppErrorCode → SH-xxxxx + HTTP status` table.
**Finding E3 (error body).** Body is `{errors[{code,message,type}], traceId}` — missing `status`, `message`, and `statusCode`/`httpStatusCode`; and `ApiError` uses `type` where `swagger(4)` uses `field`. Doesn't match `swagger(4)` or the Confluence error envelope exactly.
**Finding E4 (missing-param).** A missing required query param bypasses the envelope entirely (Spring `ProblemDetail`). Add a `MissingServletRequestParameterException` handler emitting `SH-40001`.

---

## 5. Verdict — bound vs missing

**Bound and working end-to-end**
- `/home` → UCM profile + FSC `family/get` + FSC `device/status/fetch` (identity, roles, membership, device status).
- `/member` → UCM profile + FSC `member/get` + FSC `device/status/fetch` (identity + device status).
- `/history` → FSC `history/fetch` (raw entries).

**Missing / not wired (Layer-1 scope)**
1. **Alerts on `/home`** — `history/fetch` not called → `activeAlertsCount` + per-member `activeAlert` always null.
2. **Check-ins on `/member`** — FSC `trigger/checkin/status/check` exists but is **unwired** → `latestCheckIn`/`checkInHistory` null.
3. **`services[]` on `/member`** — no Network service-health source wired.
4. **`deviceDetail` richness** — code emits the 8-field `deviceStatus`, not the 20-field `DeviceDetail` (phoneOff, reachable, lockState, simStatus, checkinWorking, sosWorking, location…).
5. **UCM `displayName`** enrichment on `/home` + `/history`.
6. **`deviceSafety`/`parental`/`safetyReportUrl`** — no Whalebone / Safety-Report connectors (known advanced-feature gap).
7. **`/history` role scoping** — the who-sees-what visibility matrix isn't implemented; `role` is rejected rather than re-derived from the token.

**Contract conformance gaps (shape, not wiring)**
- Envelope: code is **flat Confluence-style**, not `swagger(4)`'s `{data,…,statusCode}` wrapper (E0).
- `/member` path is `/member?memberId=` (query) vs `/members/{membershipId}` (path).
- Field renames/shape: `me`→`currentMember`, `signals`→`deviceStatus`, `responders[]` dropped, `MemberInfo`+`deviceDetail` collapsed into one nested `member.deviceStatus`.
- Error status mapping (403/404/429/504) and `SH-` codes not honoured (E1–E4).

**Recommended order of work**
1. Decide the **one** envelope + error shape + `SH-` code table, then align `swagger(4)`, Confluence and the handler (fixes E0–E4 together).
2. Fix error **status mapping**: 403 for not-in-circle, 404 for not-found, 504 for timeout, add missing-param + 401 envelope.
3. Wire **`trigger/checkin/status/check`** (D1) and **`history/fetch` into `/home`** (alerts) — both are existing downstreams.
4. Wire **UCM titles** into `/home` + `/history` (D2).
5. Decide `/member` URI (`/members/{membershipId}` vs `/member`) and whether `deviceDetail` is in-scope now or pending.
6. Whalebone / Safety-Report remain genuinely pending downstreams.

---

*Cross-check of the BEFE Layer-1 contract (`swagger(4)` + Confluence) against the downstream FSC v2.0 contract and the `c129520` controller code. The three reads are bound for identity + device status; the main missing wiring is **alerts (history) on Home** and **check-in status on Member** (both downstreams already exist), and the main conformance risk is the **three-way envelope drift** plus **error status/codes (403/404/429/504 + `SH-` namespace)**.*
