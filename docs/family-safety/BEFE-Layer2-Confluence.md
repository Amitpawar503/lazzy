# Family Safety — BEFE Layer-2 API Contract (Check-in & SOS)

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (Check-in & SOS), v1.4 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Channel BE / Family Safety Orchestrator |
| **Page version** | 1.4 · **Date** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 trigger APIs; a few UI fields are GAP/ASSUMPTION (flagged). |
| **Sibling** | BEFE Layer-1 (`/home`, `/members/{id}`, `/history`) |

Sources: Figma *06 Check-ins* (`1105:270566`), *07 SOS* (`1105:279341`); *Safety Circle PRD* US 15–23; **FSC v2.0 Swagger** (`/fsc` — trigger/checkin, trigger/sos, alarm); *FSC↔BEFE API Requirements* B26–B38.

---

## 1. Overview

**Two resources, each GET + POST** — the list and detail reads are merged into one GET per resource (pass the id as a query param to get a single item).

| Endpoint | Method | Purpose | Downstream (FSC v2.0) |
|---|---|---|---|
| `/checkins` | **GET** | hub list; **`?checkinId=<id>`** → that one check-in's full detail | `GET /api/v1/trigger/checkin/status/check` |
| `/checkins` | **POST** | unified action `CREATE` \| `RESPONSE` \| `DISMISS` \| `PAUSE` \| `RESUME` | `POST /api/v1/trigger/checkin/` (`triggerCheckinAction`) |
| `/sos` | **GET** | active SOS for the circle; **`?sosId=<id>`** → that one SOS's live detail | `GET /api/v1/trigger/sos/status/check` |
| `/sos` | **POST** | unified action `CREATE` \| `ACKNOWLEDGE` \| `RESOLVE` \| `DISSOLVE` \| `LOCATION` | `POST /api/v1/trigger/sos/` + cancel/kill |

**Merged reads:** one model per resource serves both views. `GET /checkins` returns `data.checkins[]`; with `checkinId` the array holds exactly that one item (full detail, incl. `responses[]`). `GET /sos` returns `data.sosEvents[]` = the active SOS (0 or 1); with `sosId` it holds that one item. No separate `/checkins/{id}` or `/sos/{id}` route.

### Response envelope — same as BEFE Layer-1

Every response: `{ data, traceId, status, message, errors, statusCode }`.
- **Success:** `data` = payload, `status = "SUCCESS"`, `errors = null`, `statusCode = 200`.
- **Error:** `data = null`, `status = "FAILURE"`, `errors = [{ code, message, field }]`, `statusCode = 4xx/5xx`.

```json
{ "data": { "checkins": [ { "checkinId": "CK55", "...": "..." } ] },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Check-ins fetched successfully", "errors": null, "statusCode": 200 }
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
- **Merged GET:** the optional id query param (`checkinId` / `sosId`) switches list → single detail. Same response schema either way (an array).
- **Unified action POST:** one body per resource with an `action` field; other fields conditional, tagged `[ACTION]`:
  - **`CheckinActionRequest`** — `action` ∈ `CREATE | RESPONSE | DISMISS | PAUSE | RESUME`
  - **`SosActionRequest`** — `action` ∈ `CREATE | ACKNOWLEDGE | RESOLVE | DISSOLVE | LOCATION`
- **id semantics:** `checkinId` / `sosId` = FSC `triggerId`. Required for every POST action **except `CREATE`**.
- **Field naming:** people → `…DisplayName`; numbers → `…Msisdn`; timestamps → `…At`; member reply → `responseText`; battery → `batteryPercent`.

---

## 3. Check-in

### 3.1 `GET /checkins` — hub list **or** single detail
**Query:** `familyId` (req), `checkinId` (opt → single detail), `msisdn` (opt), `scope` (`open|recent|all`, list only), `role` (opt).
**`data` — `CheckinListData`** → `checkins[]` of **CheckinInfo**:

| Field | Type | Notes |
|---|---|---|
| `checkinId` | string | = FSC `triggerId` |
| `familyId`, `initiatorMsisdn` | string | |
| `targetMsisdn` | string | member MSISDN |
| `targetDisplayName` | string | relation/name via UCM |
| `status` | enum | Active / Dismissed / Paused |
| `message` | string | shown to target |
| `scheduleType` | enum | OneTime / Periodic |
| `scheduleTime` | string | HH:mm local |
| `scheduleDays` | enum[] | EVERYDAY/WEEKDAYS/MON…SUN |
| `startDate`, `endDate` | date | |
| `latestResponse` | obj | `{ responseText, responseStatus(Pending/Received/Expired/Dismissed), respondedAt }` |
| `requestedAt` | date-time | when raised |
| `escalationStage` | enum | AWAITING / REMINDED / IVR / RESPONDED / NEED_HELP / EXPIRED |
| `needsHelp` | bool | member replied "I need help" |
| `responses[]` | CheckinResponseInfo | **full history** — populated on the single-item (`?checkinId`) view |

> `latestResponse` + the summary fields drive the hub list; `responses[]` fills in when you query one check-in. PRD limits: one open check-in per target; ≤ 3 received/day; IVR 15 min; expire 24 h.

### 3.2 `POST /checkins` — unified action
**Query:** `familyId` (req). **Body — `CheckinActionRequest`:**

| Field | Type | Applies to | Notes |
|---|---|---|---|
| `action` | enum | **all** | CREATE / RESPONSE / DISMISS / PAUSE / RESUME |
| `checkinId` | string | all but CREATE | |
| `targetMsisdns` | string[] | CREATE | 1+ targets |
| `message` | string | CREATE | |
| `scheduleType`, `scheduleTime`, `scheduleDays`, `startDate`, `endDate` | — | CREATE | schedule |
| `responseAction` | enum | RESPONSE | **OKAY / NEED_HELP** |
| `responseText`, `respondedAt` | — | RESPONSE | |

**`data` — `CheckinActionData`:** `{ checkinId, action, status, deliveryHint }` (`deliveryHint` = DELIVERED/TARGET_UNREACHABLE/NA from `device/status/fetch`).

---

## 4. SOS

### 4.1 `GET /sos` — active SOS **or** single detail
**Query:** `familyId` (req), `sosId` (opt → single detail).
**`data` — `SosListData`** → `sosEvents[]` of **SosInfo** (active SOS = 0 or 1; the `sosId` view = exactly 1):

| Field | Type | Notes |
|---|---|---|
| `sosId`, `familyId`, `initiatorMsisdn` | string | |
| `initiatorDisplayName` | string | name via UCM |
| `alarmStatus` | enum | Active / Inactive |
| `acknowledgementStatus` | enum | Acknowledged / UnAcknowledged |
| `resolutionStatus` | enum | Resolved / UnResolved |
| `location`, `locationSource` | string / enum | `'lat,long'`; GPS / LBS / NONE |
| `batteryPercent` | int | battery % (null if unknown) — from `device/status/fetch` |
| `networkStrength` | enum | STRONG/MODERATE/WEAK/NONE — from `device/status/fetch` |
| `ringerMode` | enum | NORMAL/VIBRATE/SILENT — from `device/status/fetch` |
| `startedAt` | date-time | `sosAlarmTimestamp` |
| `escalatedToCircle` | bool | **true once the 2-min responder window lapses → whole circle alerted** |
| `responders[]` | SosResponder | `{ msisdn, displayName, status(Alerted/Responding/Acknowledged), acknowledgedAt }` |
| `resolvedByMsisdn`, `resolvedAt` | string / date-time | |

> **Responder model (Figma 03):** responders get the SOS first; if none opens it within **2 min**, the whole circle is alerted. Active view: `sosEvents` is empty when nothing is active.

### 4.2 `POST /sos` — unified action
**Query:** `familyId` (req). **Body — `SosActionRequest`:** `action` (req), `sosId` (all but CREATE), `location` (CREATE/LOCATION), `capturedAt` (LOCATION), `note` (CREATE/ACKNOWLEDGE/RESOLVE). Actor MSISDN from token.
**`data` — `SosActionData`:** `{ sosId, action, alarmStatus }`.

**Action rules:** `CREATE` after client countdown (US 15); `ACKNOWLEDGE` = responder "I'm responding" (US 16); `RESOLVE` = close; `DISSOLVE` = **initiator only**, sent-by-mistake (US 17) → FSC `trigger/sos/cancel` + `alarm/sos/kill`; `LOCATION` = live ping while active *(GAP — B38).*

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
| `sos.responder.status` | Alerted, Responding, Acknowledged |
| `sos.networkStrength` | STRONG, MODERATE, WEAK, NONE |
| `sos.ringerMode` | NORMAL, VIBRATE, SILENT |
| `checkin.deliveryHint` | DELIVERED, TARGET_UNREACHABLE, NA |
| `status` (envelope) | SUCCESS, FAILURE |

---

## 6. Error envelope & codes

```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "Caller is not allowed to perform this action in the circle",
  "errors": [ { "code": "SH-40301", "message": "…", "field": null } ],
  "statusCode": 403 }
```

| app `code` | `statusCode` | Meaning |
|---|---|---|
| `SH-40001` | 400 | Missing/invalid param or `action` (bad enum, missing `checkinId`/`sosId` for a non-CREATE action, missing `location`) |
| `SH-40101` | 401 | Missing/invalid token |
| `SH-40301` | 403 | Not a member / not responder / not initiator (DISSOLVE) |
| `SH-40401` | 404 | Circle / member / check-in / SOS not found |
| `SH-40901` | 409 | State conflict — already responded, SOS already active, resolve-after-resolve |
| `SH-42901` | 429 | Per-MSISDN rate limit — retry after backoff |
| `SH-50000` | 500 | Unexpected orchestrator error |
| `SH-50302` | 502 | FSC / Network downstream failed |
| `SH-50401` | 504 | Downstream timed out |

**409** is the Layer-2 addition — the action POSTs are stateful. `errors[].code` (`SH-xxxxx`) is the stable app code; `statusCode` the HTTP category; `field` the offending param.

---

## 7. Downstream mapping (FSC v2.0)

| BEFE | FSC v2.0 request | Key fields |
|---|---|---|
| `GET /checkins` (list / `?checkinId`) | `GET /trigger/checkin/status/check` | `familyId` / `triggerId`, `targetMsisdn` → `ResponseCheckinStatusPojo.responseCheckinDatas[]` → `CheckinInfo[]` |
| `POST /checkins` `CREATE` | `POST /trigger/checkin/` `CREATE` | `familyId`, `initiatorMsisdn`, `targetMsisdn` (per target), `message`, schedule |
| `POST /checkins` `RESPONSE` | `POST /trigger/checkin/` `RESPONSE` | `triggerId`, `checkinResponse`(`responseText`), `checkinTime`; `responseAction=NEED_HELP` flags escalation |
| `POST /checkins` `DISMISS`/`PAUSE`/`RESUME` | `POST /trigger/checkin/` same enum | `triggerId`, actor `initiatorMsisdn` |
| `GET /sos` (active / `?sosId`) | `GET /trigger/sos/status/check` | `familyId` / `triggerId` → `ResponseSosStatusPojo.responseSosDatas[]` → `SosInfo[]` |
| `POST /sos` `CREATE` | `POST /trigger/sos/` `CREATE` | `familyId`, `initiatorMsisdn`, `location` |
| `POST /sos` `ACKNOWLEDGE` | `POST /trigger/sos/` `ACKNOWLEDGE` | `triggerId`, `acknowledgedBy`, `acknowledgementTimestamp` |
| `POST /sos` `RESOLVE` | `POST /trigger/sos/` `RESOLVE` | `triggerId`, `resolvedBy`, `resolvedTimestamp` |
| `POST /sos` `DISSOLVE` | `DELETE /trigger/sos/cancel` + `POST /alarm/sos/kill` | `triggerId`, `initiatorMsisdn`; `sosAlarmId`, `sosAlarmAction=Kill` |
| `POST /sos` `LOCATION` | *GAP — FSC `trigger/sos/` update (B38)* | `triggerId`, `location`, `capturedAt` |

**BEFE composes (not 1:1 in FSC):** `targetDisplayName`/`initiatorDisplayName` (UCM titles), `escalationStage`/`needsHelp` (responses + PRD IVR/expiry), `escalatedToCircle` (2-min window), `batteryPercent`/`locationSource` (device status + LBS fallback).
**GAPs:** check-in **list** aggregate, multi-target CREATE, need-help + connected-ack; SOS **live location** (B38), multi-responder state, dissolve-vs-mistake-vs-auto-24h; UCM titles batch; role-scoped visibility.

---

## 8. Non-functional

- **Countdown is client-side** — `POST /sos action=CREATE` only after the user fails to cancel.
- **Degrade, don't fail:** `GET /sos?sosId=` with a down device-status source → `batteryPercent=null` / `locationSource=NONE`, not a failed screen.
- **Idempotency:** `RESPONSE`/`ACKNOWLEDGE`/`RESOLVE`/`DISSOLVE` idempotent for same actor+state; a repeat returns `409 SH-40901` only on an invalid transition.
- **Role scoping:** `NEED_HELP` check-ins and SOS escalation respect the responder/role matrix; role re-derived from token.
- **Tracing:** `X-Request-Id` propagated App → BEFE → Channel BE → FSC; returned as `traceId`.

---

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial Layer-2 spec (route per verb) |
| 30 Nov 2026 | 1.1 | One unified action POST per journey (`action` enum) |
| 30 Nov 2026 | 1.2 | `{ data, … }` response envelope + tidied field names |
| 30 Nov 2026 | 1.4 | Device-status enrichment on SOS live (`networkStrength`, `ringerMode`, responder `Alerted`) + check-in `deliveryHint`; see HLD/LLD doc |
| 30 Nov 2026 | 1.3 | **Merged the GET reads** — one `GET /checkins` (list, or `?checkinId` detail) and one `GET /sos` (active, or `?sosId` detail); unified `CheckinInfo` / `SosInfo` models; removed `/checkins/{id}`, `/sos/{id}`, `/sos/active`. Now 2 paths total |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI, Try-it-out), `befe-layer2-swagger.json` (import to Postman). Source of truth for the App ↔ BEFE Check-in & SOS contract; pairs with BEFE Layer-1.*
