# Family Safety — BEFE Layer-2 API Contract (Check-in & SOS)

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (Check-in & SOS), v1.0 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Date** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 trigger APIs; a few UI fields are GAP/ASSUMPTION (flagged). |
| **Sibling** | BEFE Layer-1 (`/home`, `/members/{id}`, `/history`) |

Sources: Figma *06 Check-ins* (`1105:270566`), *07 SOS* (`1105:279341`); *Safety Circle PRD* US 15–23; **FSC v2.0 Swagger** (`/fsc` — trigger/checkin, trigger/sos, alarm); *FSC↔BEFE API Requirements* B26–B38.

---

## 1. Overview

Layer-2 covers the two **action** journeys the app drives on top of the Layer-1 read screens. Each app CTA is one BEFE call; Channel BE translates it to the FSC **unified trigger** endpoints and composes the live state.

| Endpoint | Method | Screen / intent | Downstream (FSC v2.0) |
|---|---|---|---|
| `/checkins` | GET | Check-ins hub (open + recent) | `GET /api/v1/trigger/checkin/status/check` |
| `/checkins` | POST | Create ad-hoc check-in (1+ targets) | `POST /api/v1/trigger/checkin/` `CREATE` |
| `/checkins/{id}` | GET | Check-in detail / escalation | `GET …/trigger/checkin/status/check?triggerId` |
| `/checkins/{id}/respond` | POST | I'm okay / I need help | `POST …/trigger/checkin/` `RESPONSE` |
| `/checkins/{id}/dismiss` | POST | Sender dismisses | `POST …/trigger/checkin/` `DISMISS` |
| `/checkins/{id}/pause` · `/resume` | POST | Pause/resume schedule (travel) | `POST …/trigger/checkin/` `PAUSE` / `RESUME` |
| `/sos` | POST | Raise SOS (after countdown) | `POST /api/v1/trigger/sos/` `CREATE` |
| `/sos/active` | GET | Active SOS (home takeover/widget) | `GET …/trigger/sos/status/check?familyId` |
| `/sos/{id}` | GET | Live SOS state | `GET …/trigger/sos/status/check?triggerId` |
| `/sos/{id}/respond` | POST | Responder: I'm responding | `POST …/trigger/sos/` `ACKNOWLEDGE` |
| `/sos/{id}/resolve` | POST | Resolve | `POST …/trigger/sos/` `RESOLVE` |
| `/sos/{id}/dissolve` | POST | Sent-by-mistake (initiator only) | `DELETE …/trigger/sos/cancel` + `POST …/alarm/sos/kill` |
| `/sos/{id}/location` | POST | Live location ping | *GAP/ASSUMPTION — fold into `trigger/sos/` update (B38)* |

**Envelope (flat, same as Layer-1 v1.2):** business fields at top level next to `responseCode` (`"0"` = success), `responseMessage` (`"SUCCESS"`), `traceId`. Errors return `{ responseCode, responseMessage, traceId, statusCode, errors[{code,message,field}] }`.

**Identity:** `familyId = circleId`; `msisdn = deviceId`; caller MSISDN derived from the token (X-Request-ID → `traceId`). Role is **re-derived from the token**, never trusted from the client.

---

## 2. Conventions

- **Headers:** `Authorization: Bearer <token>` (required — caller MSISDN derived), `Accept: application/json`, `X-Request-Id` (optional, echoed as `traceId`).
- **FSC trigger model:** both check-in and SOS downstream are **one unified POST** each, switched by an action enum:
  - `trigger/checkin/` → `triggerCheckinAction` ∈ `CREATE | RESPONSE | DISMISS | PAUSE | RESUME`
  - `trigger/sos/` → `triggerSosAction` ∈ `CREATE | ACKNOWLEDGE | RESOLVE`
- **triggerId:** BEFE's `checkinId`/`sosId` map to FSC `triggerId`. On CREATE, BEFE passes a client id or lets FSC mint one and returns it.
- **Downstream envelope:** FSC replies `{responseCode, responseMessage, transactionId, …}`; BEFE does **not** leak `transactionId` — it emits its own `"0"/"SUCCESS"/traceId`.

---

## 3. Check-in APIs

### 3.1 `GET /checkins` — hub list
**Query:** `familyId` (req), `msisdn`, `scope` (`open|recent|all`), `role`.
**Response — `CheckinListResponse`** → `checkins[]` of **CheckinEntry**:

| Field | Type | Notes |
|---|---|---|
| `checkinId` | string | = FSC `triggerId` |
| `targetMsisdn`, `targetName` | string | member; name via UCM |
| `status` | enum | Active / Dismissed / Paused |
| `scheduleType` | enum | OneTime / Periodic |
| `scheduleTime` | string | HH:mm local |
| `latestResponse` | obj | `{response, responseStatus(Pending/Received/Expired/Dismissed), respondedAt}` |
| `requestTime` | date-time | |
| `escalationStage` | enum | AWAITING / REMINDED / IVR / RESPONDED / NEED_HELP / EXPIRED |
| `needsHelp` | bool | member replied "I need help" |

### 3.2 `POST /checkins` — create (US 20)
**Body — `CreateCheckinRequest`:** `targetMsisdns[]` (1+, multi-target), `message`, `scheduleType`, `scheduleTime`, `scheduleDays[]`, `startDate`, `endDate`.
**Downstream:** `trigger/checkin/` `CREATE` per target (`familyId`, `initiatorMsisdn`, `targetMsisdn`, schedule…). **Returns `CheckinActionResponse` `{checkinId, status}`.**
> PRD limits: one open check-in per target; ≤ 3 received/day; unreachable-at-send → tell sender (defer IVR).

### 3.3 `GET /checkins/{checkinId}` — detail
**Response — `CheckinDetailResponse`:** identity + `message` + schedule (`scheduleType`, `scheduleTime`, `scheduleDays[]`, `startDate`, `endDate`) + `escalationStage` + `needsHelp` + `responses[]` of **CheckinResponseInfo** `{response, responseStatus, expectedAt, respondedAt}`.

### 3.4 Actions
| Endpoint | Body | Downstream action |
|---|---|---|
| `POST /checkins/{id}/respond` | `RespondCheckinRequest {action: OKAY\|NEED_HELP, responseText?, respondedAt?}` | `RESPONSE` (`checkinResponse`, `checkinTime`) |
| `POST /checkins/{id}/dismiss` | — | `DISMISS` |
| `POST /checkins/{id}/pause` | — | `PAUSE` |
| `POST /checkins/{id}/resume` | — | `RESUME` |

All return `CheckinActionResponse {checkinId, status}`.

---

## 4. SOS APIs

### 4.1 `POST /sos` — raise (US 15)
**Body — `CreateSosRequest`:** `location` (`'lat,long'` snapshot; absent → Network LBS fallback), `note?`.
**Downstream:** `trigger/sos/` `CREATE` (`familyId`, `initiatorMsisdn`, `location`). **Returns `SosActionResponse {sosId, alarmStatus}`.**

### 4.2 `GET /sos/{sosId}` & `GET /sos/active` — live state (US 16)
**Response — `SosDetailResponse`:**

| Field | Type | Notes |
|---|---|---|
| `sosId`, `familyId`, `initiatorMsisdn`, `initiatorName` | string | |
| `alarmStatus` | enum | Active / Inactive |
| `acknowledgementStatus` | enum | Acknowledged / UnAcknowledged |
| `resolutionStatus` | enum | Resolved / UnResolved |
| `location`, `locationSource` | string / enum | `'lat,long'`; GPS / LBS / NONE |
| `batteryStatus` | string | battery % (live view) |
| `startedAt` | date-time | `sosAlarmTimestamp` |
| `escalatedToCircle` | bool | **true once the 2-min responder window lapses → whole circle alerted** |
| `responders[]` | SosResponder | `{msisdn, name, status(Responding/Acknowledged), acknowledgedAt}` |
| `resolvedBy`, `resolvedAt` | string / date-time | |

> `/sos/active` returns the same shape (or null) for the Home takeover / Live Activity. **Responder model (Figma 03):** responders get the SOS first; if none opens it within **2 min**, the whole circle is alerted (`escalatedToCircle=true`).

### 4.3 Actions
| Endpoint | Body | Downstream | Rule |
|---|---|---|---|
| `POST /sos/{id}/respond` | `RespondSosRequest {note?}` | `trigger/sos/` `ACKNOWLEDGE` | responder MSISDN from token |
| `POST /sos/{id}/resolve` | `ResolveSosRequest {note?}` | `trigger/sos/` `RESOLVE` | initiator or responder |
| `POST /sos/{id}/dissolve` | — | `trigger/sos/cancel` + `alarm/sos/kill` | **initiator only** (sent-by-mistake, US 17) |
| `POST /sos/{id}/location` | `SosLocationRequest {location, capturedAt?}` | *GAP — in `trigger/sos/` update (B38)* | while `alarmStatus=Active` |

All actions return `SosActionResponse {sosId, alarmStatus}`.

---

## 5. Enumerations

| Enum | Values |
|---|---|
| `checkin.status` | Active, Dismissed, Paused |
| `checkin.scheduleType` | OneTime, Periodic |
| `checkin.scheduleDays` | EVERYDAY, WEEKDAYS, MON…SUN |
| `checkin.responseStatus` | Pending, Received, Expired, Dismissed |
| `checkin.escalationStage` | AWAITING, REMINDED, IVR, RESPONDED, NEED_HELP, EXPIRED |
| `checkin.respond.action` | OKAY, NEED_HELP |
| `sos.alarmStatus` | Active, Inactive |
| `sos.acknowledgementStatus` | Acknowledged, UnAcknowledged |
| `sos.resolutionStatus` | Resolved, UnResolved |
| `sos.locationSource` | GPS, LBS, NONE |
| `sos.responder.status` | Responding, Acknowledged |

---

## 6. Error envelope & codes

Flat error shape:
```json
{ "responseCode": "SH-40301",
  "responseMessage": "Caller is not allowed to perform this action in the circle",
  "traceId": "b70f89b1", "statusCode": 403,
  "errors": [ { "code": "SH-40301", "message": "…", "field": null } ] }
```

| app `code` | `statusCode` | Meaning |
|---|---|---|
| `SH-40001` | 400 | Missing/invalid param (familyId, body, schedule, location) |
| `SH-40101` | 401 | Missing/invalid token |
| `SH-40301` | 403 | Not a member / not responder / not initiator (dissolve) |
| `SH-40401` | 404 | Circle / member / check-in / SOS not found |
| `SH-40901` | 409 | State conflict — already responded, SOS already active, check-in already closed |
| `SH-42901` | 429 | Per-MSISDN rate limit — retry after backoff |
| `SH-50000` | 500 | Unexpected orchestrator error |
| `SH-50302` | 502 | FSC / Network downstream failed |
| `SH-50401` | 504 | Downstream timed out |

**409** is the Layer-2 addition vs Layer-1 — the trigger actions are stateful (already-answered check-in, double SOS, resolve-after-resolve).

---

## 7. Downstream mapping (FSC v2.0)

| BEFE | FSC v2.0 request | Key fields sent |
|---|---|---|
| `POST /checkins` | `POST /trigger/checkin/` | `triggerCheckinAction=CREATE`, `familyId`, `initiatorMsisdn`, `targetMsisdn`, `message`, `scheduleType/Time/Days`, `startDate/endDate` |
| `POST /checkins/{id}/respond` | `POST /trigger/checkin/` | `RESPONSE`, `triggerId`, `checkinResponse`, `checkinTime` |
| `…/dismiss` `…/pause` `…/resume` | `POST /trigger/checkin/` | `DISMISS` / `PAUSE` / `RESUME`, `triggerId`, actor `initiatorMsisdn` |
| `GET /checkins` · `/checkins/{id}` | `GET /trigger/checkin/status/check` | `familyId` / `triggerId`, `targetMsisdn`, `fromDate/toDate` → `ResponseCheckinStatusPojo` (`responseCheckinDatas[]` → `CheckinEntry`/detail) |
| `POST /sos` | `POST /trigger/sos/` | `CREATE`, `familyId`, `initiatorMsisdn`, `location` |
| `…/respond` | `POST /trigger/sos/` | `ACKNOWLEDGE`, `triggerId`, `acknowledgedBy`, `acknowledgementTimestamp` |
| `…/resolve` | `POST /trigger/sos/` | `RESOLVE`, `triggerId`, `resolvedBy`, `resolvedTimestamp` |
| `…/dissolve` | `DELETE /trigger/sos/cancel` + `POST /alarm/sos/kill` | `triggerId`, `initiatorMsisdn`; `sosAlarmId`, `sosAlarmAction=Kill` |
| `GET /sos/{id}` · `/sos/active` | `GET /trigger/sos/status/check` | `triggerId` / `familyId` → `ResponseSosStatusPojo` (`responseSosDatas[]` → `SosDetailResponse`) |

**Fields BEFE adds / composes (not 1:1 in FSC):** `targetName`/`initiatorName` (UCM titles), `escalationStage`/`needsHelp` (derived from check-in responses + PRD IVR/expiry), `escalatedToCircle` (2-min responder window), `batteryStatus`/`locationSource` (device status + LBS fallback), `locationSource=LBS` when GPS absent.

**GAPs (FSC must share/build):** check-in **list** API (status/check returns per-trigger, BEFE aggregates), multi-target CREATE, need-help flow + connected-ack; SOS **live location pings** (B38), multi-responder state, dissolve-vs-mistake-vs-auto-24h semantics; UCM titles batch; role-scoped visibility.

---

## 8. Non-functional

- **Countdown is client-side** — `POST /sos` is called only after the user confirms/fails-to-cancel; BEFE never runs the timer.
- **Degrade, don't fail:** on `/sos/{id}` live polling, a down device-status source yields null `batteryStatus`/`locationSource=NONE` rather than failing the screen.
- **Idempotency:** `respond`/`acknowledge`/`resolve`/`dissolve` are idempotent on the same actor+state; a repeat returns `409 SH-40901` only when the state transition is invalid.
- **Role scoping:** `NEED_HELP` check-ins and SOS escalation visible per the circle's responder/role matrix; caller role re-derived from token.
- **Tracing:** `X-Request-Id` propagated App → BEFE → Channel BE → FSC; returned as `traceId`.

---

## 9. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial Layer-2 spec: Check-in (list/create/respond/dismiss/pause/resume) + SOS (raise/active/detail/respond/resolve/dissolve/location); FSC v2.0 trigger mapping; flat envelope; `409` added for stateful actions |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI, Try-it-out), `befe-layer2-swagger.json` (import to Postman). Source of truth for the App ↔ BEFE Check-in & SOS contract; pairs with BEFE Layer-1.*
