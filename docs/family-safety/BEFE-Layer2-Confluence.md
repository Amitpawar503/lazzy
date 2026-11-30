# Family Safety — BEFE Layer-2 API Contract (Check-in & SOS)

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (Check-in & SOS), v1.2 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Channel BE / Family Safety Orchestrator |
| **Page version** | 1.2 · **Date** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 trigger APIs; a few UI fields are GAP/ASSUMPTION (flagged). |
| **Sibling** | BEFE Layer-1 (`/home`, `/members/{id}`, `/history`) |

Sources: Figma *06 Check-ins* (`1105:270566`), *07 SOS* (`1105:279341`); *Safety Circle PRD* US 15–23; **FSC v2.0 Swagger** (`/fsc` — trigger/checkin, trigger/sos, alarm); *FSC↔BEFE API Requirements* B26–B38.

---

## 1. Overview

Layer-2 covers the two **action** journeys on top of the Layer-1 read screens. Like FSC, **BEFE exposes one unified POST per journey**, switched by an `action` enum. Channel BE maps the enum to the right FSC trigger call. GET reads stay separate.

| Endpoint | Method | `action` enum / purpose | Downstream (FSC v2.0) |
|---|---|---|---|
| `/checkins` | **POST** | `CREATE` \| `RESPONSE` \| `DISMISS` \| `PAUSE` \| `RESUME` | `POST /api/v1/trigger/checkin/` (`triggerCheckinAction`) |
| `/checkins` | GET | hub list (open + recent) | `GET /api/v1/trigger/checkin/status/check` |
| `/checkins/{checkinId}` | GET | detail / escalation | `GET …/trigger/checkin/status/check?triggerId` |
| `/sos` | **POST** | `CREATE` \| `ACKNOWLEDGE` \| `RESOLVE` \| `DISSOLVE` \| `LOCATION` | `POST /api/v1/trigger/sos/` (`triggerSosAction`) + cancel/kill |
| `/sos/active` | GET | active SOS (home takeover/widget) | `GET …/trigger/sos/status/check?familyId` |
| `/sos/{sosId}` | GET | live SOS state | `GET …/trigger/sos/status/check?triggerId` |

### Response envelope (v1.2) — same as BEFE Layer-1

**Every** response is wrapped in `{ data, traceId, status, message, errors, statusCode }`.

- **Success:** `data` = the payload, `status = "SUCCESS"`, `errors = null`, `statusCode = 200`.
- **Error:** `data = null`, `status = "FAILURE"`, `errors = [{ code, message, field }]`, `statusCode = 4xx/5xx`.

```json
{ "data": { "checkinId": "CK55", "action": "RESPONSE", "status": "Active" },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Check-in action completed successfully", "errors": null, "statusCode": 200 }
```
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "Query parameter 'action' is required",
  "errors": [ { "code": "SH-40001", "message": "Query parameter 'action' is required", "field": "action" } ],
  "statusCode": 400 }
```

**Identity:** `familyId = circleId`; `msisdn = deviceId`; caller MSISDN + role **derived from the token**. `X-Request-Id` → `traceId`.

---

## 2. Conventions

- **Headers:** `Authorization: Bearer <token>` (required), `Accept: application/json`, `X-Request-Id` (optional → `traceId`).
- **Unified action POST:** one body per journey with an `action` field; other fields are conditional and tagged `[ACTION]` in the schema:
  - **`CheckinActionRequest`** — `action` ∈ `CREATE | RESPONSE | DISMISS | PAUSE | RESUME`
  - **`SosActionRequest`** — `action` ∈ `CREATE | ACKNOWLEDGE | RESOLVE | DISSOLVE | LOCATION`
- **id semantics:** `checkinId` / `sosId` = FSC `triggerId`. Required for every action **except `CREATE`**.
- **Downstream envelope:** FSC replies `{responseCode, responseMessage, transactionId, …}`; BEFE does **not** leak these — it returns its own `{data, traceId, status, message, …}` wrapper.

### Field-naming conventions
Clean, consistent names across both journeys:
- names of people: `…DisplayName` (`targetDisplayName`, `initiatorDisplayName`, responder `displayName`)
- phone numbers: `…Msisdn` (`targetMsisdn`, `initiatorMsisdn`, `resolvedByMsisdn`)
- timestamps: `…At` (`requestedAt`, `respondedAt`, `expectedAt`, `startedAt`, `acknowledgedAt`, `resolvedAt`)
- member reply text: `responseText`; battery: `batteryPercent` (int).

---

## 3. Check-in

### 3.1 `POST /checkins` — unified action
**Query:** `familyId` (req). **Body — `CheckinActionRequest`:**

| Field | Type | Applies to | Notes |
|---|---|---|---|
| `action` | enum | **all** | CREATE / RESPONSE / DISMISS / PAUSE / RESUME |
| `checkinId` | string | RESPONSE, DISMISS, PAUSE, RESUME | CREATE: client id or omit |
| `targetMsisdns` | string[] | CREATE | 1+ targets (multi-target) |
| `message` | string | CREATE | shown to target |
| `scheduleType` | enum | CREATE | OneTime / Periodic |
| `scheduleTime` | string | CREATE | HH:mm local (one/day) |
| `scheduleDays` | enum[] | CREATE (Periodic) | EVERYDAY/WEEKDAYS/MON…SUN |
| `startDate`, `endDate` | date | CREATE | omit `endDate` = until paused/dismissed |
| `responseAction` | enum | RESPONSE | **OKAY / NEED_HELP** |
| `responseText` | string | RESPONSE | optional status text |
| `respondedAt` | date-time | RESPONSE | |

**`data` — `CheckinActionData`:** `{ checkinId, action, status }` (`action` echoes what ran).
> PRD limits: one open check-in per target; ≤ 3 received/day; unreachable-at-send → tell sender, defer IVR (15 min), expire 24 h.

### 3.2 `GET /checkins` — hub list
**Query:** `familyId` (req), `msisdn`, `scope` (`open|recent|all`), `role`.
**`data` — `CheckinListData`** → `checkins[]` of **CheckinEntry**:

| Field | Type | Notes |
|---|---|---|
| `checkinId` | string | = FSC `triggerId` |
| `targetMsisdn` | string | member MSISDN |
| `targetDisplayName` | string | relation/name via UCM |
| `status` | enum | Active / Dismissed / Paused |
| `scheduleType` | enum | OneTime / Periodic |
| `scheduleTime` | string | HH:mm local |
| `latestResponse` | obj | `{ responseText, responseStatus(Pending/Received/Expired/Dismissed), respondedAt }` |
| `requestedAt` | date-time | when the check-in was raised |
| `escalationStage` | enum | AWAITING / REMINDED / IVR / RESPONDED / NEED_HELP / EXPIRED |
| `needsHelp` | bool | member replied "I need help" |

### 3.3 `GET /checkins/{checkinId}` — detail
**`data` — `CheckinDetailData`:** identity + `message` + schedule (`scheduleType`, `scheduleTime`, `scheduleDays[]`, `startDate`, `endDate`) + `escalationStage` + `needsHelp` + `responses[]` of **CheckinResponseInfo** `{ responseText, responseStatus, expectedAt, respondedAt }`.

---

## 4. SOS

### 4.1 `POST /sos` — unified action
**Query:** `familyId` (req). **Body — `SosActionRequest`:**

| Field | Type | Applies to | Notes |
|---|---|---|---|
| `action` | enum | **all** | CREATE / ACKNOWLEDGE / RESOLVE / DISSOLVE / LOCATION |
| `sosId` | string | ACKNOWLEDGE, RESOLVE, DISSOLVE, LOCATION | CREATE: client id or omit |
| `location` | string | CREATE, LOCATION | `'lat,long'`; CREATE absent → Network LBS fallback |
| `capturedAt` | date-time | LOCATION | ping timestamp |
| `note` | string | CREATE, ACKNOWLEDGE, RESOLVE | optional note / ETA |

Actor MSISDN (initiator/responder/resolver) is **derived from the token**, not the body.
**`data` — `SosActionData`:** `{ sosId, action, alarmStatus }`.

**Action rules:**
- `CREATE` — after the client-side countdown (US 15); BEFE never runs the timer.
- `ACKNOWLEDGE` — responder "I'm responding" (US 16).
- `RESOLVE` — initiator or responder closes.
- `DISSOLVE` — **initiator only**, sent-by-mistake (US 17) → FSC `trigger/sos/cancel` + `alarm/sos/kill`.
- `LOCATION` — live ping while `alarmStatus=Active` *(GAP / ASSUMPTION — B38).*

### 4.2 `GET /sos/{sosId}` & `GET /sos/active` — live state (US 16)
**`data` — `SosDetailData`:**

| Field | Type | Notes |
|---|---|---|
| `sosId`, `familyId`, `initiatorMsisdn` | string | |
| `initiatorDisplayName` | string | name via UCM |
| `alarmStatus` | enum | Active / Inactive |
| `acknowledgementStatus` | enum | Acknowledged / UnAcknowledged |
| `resolutionStatus` | enum | Resolved / UnResolved |
| `location`, `locationSource` | string / enum | `'lat,long'`; GPS / LBS / NONE |
| `batteryPercent` | int | battery % (live view), null if unknown |
| `startedAt` | date-time | `sosAlarmTimestamp` |
| `escalatedToCircle` | bool | **true once the 2-min responder window lapses → whole circle alerted** |
| `responders[]` | SosResponder | `{ msisdn, displayName, status(Responding/Acknowledged), acknowledgedAt }` |
| `resolvedByMsisdn`, `resolvedAt` | string / date-time | |

> **Responder model (Figma 03):** responders get the SOS first; if none opens it within **2 min**, the whole circle is alerted (`escalatedToCircle=true`). `/sos/active` returns the same shape; `data = null` when none active.

---

## 5. Enumerations

| Enum | Values |
|---|---|
| `checkin.action` | CREATE, RESPONSE, DISMISS, PAUSE, RESUME |
| `checkin.responseAction` | OKAY, NEED_HELP |
| `checkin.status` | Active, Dismissed, Paused |
| `checkin.scheduleType` | OneTime, Periodic |
| `checkin.scheduleDays` | EVERYDAY, WEEKDAYS, MON…SUN |
| `checkin.responseStatus` | Pending, Received, Expired, Dismissed |
| `checkin.escalationStage` | AWAITING, REMINDED, IVR, RESPONDED, NEED_HELP, EXPIRED |
| `sos.action` | CREATE, ACKNOWLEDGE, RESOLVE, DISSOLVE, LOCATION |
| `sos.alarmStatus` | Active, Inactive |
| `sos.acknowledgementStatus` | Acknowledged, UnAcknowledged |
| `sos.resolutionStatus` | Resolved, UnResolved |
| `sos.locationSource` | GPS, LBS, NONE |
| `sos.responder.status` | Responding, Acknowledged |
| `status` (envelope) | SUCCESS, FAILURE |

---

## 6. Error envelope & codes

Same wrapper, `data = null`:
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "Caller is not allowed to perform this action in the circle",
  "errors": [ { "code": "SH-40301", "message": "…", "field": null } ],
  "statusCode": 403 }
```

| app `code` | `statusCode` | Meaning |
|---|---|---|
| `SH-40001` | 400 | Missing/invalid param or `action` field (bad enum, missing `checkinId`/`sosId` for a non-CREATE action, missing `location`) |
| `SH-40101` | 401 | Missing/invalid token |
| `SH-40301` | 403 | Not a member / not responder / not initiator (DISSOLVE) |
| `SH-40401` | 404 | Circle / member / check-in / SOS not found |
| `SH-40901` | 409 | State conflict — already responded, SOS already active, resolve-after-resolve |
| `SH-42901` | 429 | Per-MSISDN rate limit — retry after backoff |
| `SH-50000` | 500 | Unexpected orchestrator error |
| `SH-50302` | 502 | FSC / Network downstream failed |
| `SH-50401` | 504 | Downstream timed out |

**409** is the Layer-2 addition vs Layer-1 — the action POSTs are stateful, so an invalid transition is rejected distinctly. `errors[].code` (`SH-xxxxx`) is the stable app code; `statusCode` is the HTTP category; `field` names the offending param.

---

## 7. Downstream mapping (FSC v2.0)

Each BEFE `action` maps 1:1 to the FSC trigger action, **except** SOS `DISSOLVE`/`LOCATION`:

| BEFE `action` | FSC v2.0 request | Key fields |
|---|---|---|
| **Check-in** `CREATE` | `POST /trigger/checkin/` `CREATE` | `familyId`, `initiatorMsisdn`, `targetMsisdn` (per target), `message`, `scheduleType/Time/Days`, `startDate/endDate` |
| `RESPONSE` | `POST /trigger/checkin/` `RESPONSE` | `triggerId`, `checkinResponse`(`responseText`), `checkinTime`(`respondedAt`); `responseAction=NEED_HELP` flags escalation |
| `DISMISS`/`PAUSE`/`RESUME` | `POST /trigger/checkin/` same enum | `triggerId`, actor `initiatorMsisdn` (admin-validated by FSC) |
| list / detail | `GET /trigger/checkin/status/check` | `familyId`/`triggerId`, `targetMsisdn` → `ResponseCheckinStatusPojo.responseCheckinDatas[]` |
| **SOS** `CREATE` | `POST /trigger/sos/` `CREATE` | `familyId`, `initiatorMsisdn`, `location` |
| `ACKNOWLEDGE` | `POST /trigger/sos/` `ACKNOWLEDGE` | `triggerId`, `acknowledgedBy`, `acknowledgementTimestamp` |
| `RESOLVE` | `POST /trigger/sos/` `RESOLVE` | `triggerId`, `resolvedBy`, `resolvedTimestamp` |
| `DISSOLVE` | `DELETE /trigger/sos/cancel` + `POST /alarm/sos/kill` | `triggerId`, `initiatorMsisdn`; `sosAlarmId`, `sosAlarmAction=Kill` |
| `LOCATION` | *GAP — FSC `trigger/sos/` update (B38)* | `triggerId`, `location`, `capturedAt` |
| active / detail | `GET /trigger/sos/status/check` | `familyId`/`triggerId` → `ResponseSosStatusPojo.responseSosDatas[]` |

**BEFE composes (not 1:1 in FSC):** `targetDisplayName`/`initiatorDisplayName` (UCM titles), `escalationStage`/`needsHelp` (from responses + PRD IVR/expiry), `escalatedToCircle` (2-min window), `batteryPercent`/`locationSource` (device status + LBS fallback).

**GAPs (FSC must share/build):** check-in **list** aggregate, multi-target CREATE, need-help + connected-ack; SOS **live location** (B38), multi-responder state, dissolve-vs-mistake-vs-auto-24h; UCM titles batch; role-scoped visibility.

---

## 8. Non-functional

- **Countdown is client-side** — `POST /sos action=CREATE` only after the user fails to cancel; BEFE never runs the timer.
- **Degrade, don't fail:** on `/sos/{id}` live polling a down device-status source yields `batteryPercent=null` / `locationSource=NONE` rather than failing the screen.
- **Idempotency:** `RESPONSE`/`ACKNOWLEDGE`/`RESOLVE`/`DISSOLVE` idempotent for the same actor+state; a repeat returns `409 SH-40901` only on an invalid transition.
- **Role scoping:** `NEED_HELP` check-ins and SOS escalation respect the circle's responder/role matrix; caller role re-derived from token.
- **Tracing:** `X-Request-Id` propagated App → BEFE → Channel BE → FSC; returned as `traceId`.

---

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial Layer-2 spec with a route per verb |
| 30 Nov 2026 | 1.1 | Collapsed to one unified action POST per journey, switched by an `action` enum (mirrors FSC's unified trigger endpoints) |
| 30 Nov 2026 | 1.2 | **Envelope → `{ data, traceId, status, message, errors, statusCode }` wrapper** (matches Layer-1); field names tidied (`…DisplayName`/`…Msisdn`/`…At`, `responseText`, `batteryPercent`, `requestedAt`, `resolvedByMsisdn`) |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI, Try-it-out), `befe-layer2-swagger.json` (import to Postman). Source of truth for the App ↔ BEFE Check-in & SOS contract; pairs with BEFE Layer-1.*
