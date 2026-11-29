# Family Safety — BEFE Layer-1 API Specification

> **Space:** Family Safety · **Status:** Draft for review · **Owner:** Channel / BEFE · **Last updated:** 26 Nov 2026
> **Related:** FSC v2.0 swagger (`/fsc`) · Whalebone API-flow HLD · End-to-End API-flow HLD · Device-Info Requirements

## 1. Overview

The **BEFE (Guardian) Layer-1** is the app-facing contract. The app makes **one aggregate call per screen**; BEFE lands the call on **Channel BE**, which fans out to the downstream reads (**FSC `family/get`, `member/get`, `device/status/fetch`, `history/fetch`** + UCM titles + Network active-services) and returns one merged response.

**Three reads cover the Safety Circle:**

| API | Screen | Returns |
|---|---|---|
| `GET /home` | Home (04), Settings (11) | Family + members (relation, role, responder) + **signals** + **active services** + subscription + recent history |
| `GET /members/{membershipId}` | Member page (05), Phone/network (13) | Member services + full **device status** + check-ins + safety report |
| `GET /history` | Alerts & history (12) | Role-scoped alert/activity history |

- **Base path:** `/befe/fsc/v1`
- **Identity:** `familyId = circleId`, `msisdn = deviceId = subscriptionId`.
- **Envelope (all responses):** `{ data, traceId, status, message, errors, statusCode }`.
  - Success: `data` = payload, `status="SUCCESS"`, `errors=null`, `statusCode=200`.
  - Error: `data=null`, `status="FAILURE"`, `errors=[{code,message,field}]`, `statusCode=4xx/5xx`.
  - `errors[].code` (e.g. `SH-40001`) = application error code (namespace `SH` = Safety-Hub): a **stable id independent of HTTP status/wording**, for programmatic client handling, log/support correlation. `statusCode` = HTTP transport category; the app `code` = the precise business error; `field` = offending param.

## 2. Architecture

```
App ──(Layer-1)──▶ BEFE / Guardian ──▶ Channel BE (orchestrator) ──▶ FSC (family/get, member/get, device/status/fetch, history/fetch)
                                                                   ├─▶ UCM (relationship titles)
                                                                   └─▶ Network (active-services, reachability)
```

Channel BE is **stateless, consume-only** (no DP persist); it holds the membership↔subscriptionId linkage and the service→feature map.

---

## 3. API 1 — `GET /home`

**Purpose:** the Home/Family screen in one call.
**Query params:** `familyId` (required), `msisdn` (caller, for role scoping).

**Fans out to:** `family/get` + `member/get`(all) + `device/status/fetch`(familyId) + `history/fetch`(count/recent) + UCM titles + Network active-services.

**Response — top level**

| Field | Type | Notes |
|---|---|---|
| `familyId`, `familyName` | string | circle identity |
| `circleStatus` | enum | Active / Expiring / Paused / Closing |
| `currentMember` | Member | the caller's own card |
| `members[]` | Member | other members |
| `activeAlertsCount` | int | badge on Alerts & history |

**Member** (shared by `/home` and `/members/{id}`)

| Field | Type | Source |
|---|---|---|
| `memberId`, `msisdn` | string | FSC member |
| `relationship` | string | **UCM** (Mom/Dad/SELF) |
| `airtelCustomer` | int | 0 Airtel else 1 |
| `role` | enum | ADMIN / CO_ADMIN / SUB_ADMIN / SPONSER / MEMBER |
| `isResponder` | bool | — |
| `membershipStatus` | enum | Active / InvitePending / Paused / Inactive |
| `deviceStatus` | DeviceStatus | device + network status (below) |
| `latestCheckInSummary` | string | check-in summary |
| `activeAlert` | AlertSummary | highest-priority alert (or null) |
| `featuresBrokenHint` | string | e.g. "Location is unavailable" |

**DeviceStatus**

| Field | Type | Notes |
|---|---|---|
| `batteryStatus` | string | battery % as string e.g. "82" |
| `ringerStatus` | enum | NORMAL / VIBRATE / SILENT |
| `networkStrength` | enum | STRONG / MODERATE / WEAK / NONE |
| `lastSeenOnNetworkTime` | date-time | last on network |
| `unreachability` | enum | SWITCHED_OFF / NO_COVERAGE / SWITCHED_OFF_OR_FLIGHT / BATTERY_DEAD / INACTIVE_NUMBER — **null = reachable** |
| `permissions` | enum | ENABLED / DISABLED / PARTIAL |
| `location` | string | device GPS availability (SOS): "Available" / null |
| `networkLastLocation` | string | network LBS last-known: "Available" / null |

**Example** — see swagger "Example Value" or §6.1 below.

---

## 4. API 2 — `GET /members/{membershipId}`

**Purpose:** member detail page in one call.
**Path:** `membershipId`. **Query:** `familyId` (required).

**Fans out to:** `member/get`(one) + `device/status/fetch`(msisdn) + `trigger/checkin/status/check` (+ Whalebone status if advanced).

**Response**

| Field | Type | Notes |
|---|---|---|
| `member` | Member | the same shared `Member` object as on `/home` (identity + `deviceStatus` inside) |
| `services[]` | ServiceStatus | per-service availability/health — **source pending** |
| `latestCheckIn` | CheckInEntry | FSC check-in — **source pending** |
| `deviceSafety` | object | `{ status, protections[] }` (if advanced; Whalebone) — **source pending** |
| `parentalControl` | object | `{ activated, screenTimeDailyMinutes }` (if advanced) — **source pending** |

> **Removed from this response:** `checkInHistory`, `deviceDetail`/`MemberInfo` split, `safetyReportUrl`, `activeAlert` at top level (alert now rides inside `Member.activeAlert`). `deviceStatus` is **inside** `member`, not a separate object.
>
> **Source note:** `services`, `latestCheckIn`, `deviceSafety`, `parentalControl` have **no confirmed downstream reference yet** — kept in the contract as placeholders pending FSC / Whalebone mapping.

---

## 5. API 3 — `GET /history`

**Purpose:** alerts & activity history.
**Query:** `familyId` (required), `msisdn`, `eventType` (CHECK_IN/SOS/FRAUD/ALARM/DEVICE_STATUS), `scope` (active/history/all), `role`, `fromDate`, `toDate`.

**Fans out to:** `history/fetch` (+ UCM titles). **Role-scoped:** fraud & low-battery visible to responders only.

**Response:** `historyInfos[]` of `HistoryItem { eventId, eventType, eventTimestamp, memberMsisdn, displayName, status, message, additionalData }`.

---

## 6. Example responses

### 6.1 `GET /home`
```json
{ "data": {
    "familyId":"FAM1024","familyName":"Sharma Family","circleStatus":"Active",
    "currentMember":{
      "memberId":"M001","msisdn":"919812300001","relationship":"SELF","airtelCustomer":0,
      "role":"ADMIN","isResponder":true,"membershipStatus":"Active",
      "deviceStatus":{"batteryStatus":"82","ringerStatus":"SILENT","networkStrength":"STRONG",
        "lastSeenOnNetworkTime":"2026-11-26T09:02:00Z","unreachability":null,
        "permissions":"ENABLED","location":"Available","networkLastLocation":"Available"},
      "latestCheckInSummary":"Checked in at 9:00 am","activeAlert":null,"featuresBrokenHint":null },
    "members":[
      {"memberId":"M003","msisdn":"919812300003","relationship":"Father","airtelCustomer":0,
       "role":"MEMBER","isResponder":false,"membershipStatus":"Active",
       "deviceStatus":{"batteryStatus":"6","ringerStatus":"NORMAL","networkStrength":"NONE",
         "lastSeenOnNetworkTime":"2026-11-25T18:40:00Z","unreachability":"SWITCHED_OFF",
         "permissions":"ENABLED","location":null,"networkLastLocation":"Available"},
       "latestCheckInSummary":null,
       "activeAlert":{"alertType":"LOW_BATTERY","message":"Dad's phone is switched off","raisedAt":"2026-11-25T18:41:00Z"},
       "featuresBrokenHint":"Location is unavailable"},
      {"memberId":"M004","msisdn":"919812300004","relationship":"Daughter","airtelCustomer":1,
       "role":"MEMBER","isResponder":false,"membershipStatus":"Active",
       "deviceStatus":{"batteryStatus":"58","ringerStatus":"VIBRATE","networkStrength":"MODERATE",
         "lastSeenOnNetworkTime":"2026-11-26T08:55:00Z","unreachability":null,
         "permissions":"PARTIAL","location":"Available","networkLastLocation":"Available"},
       "latestCheckInSummary":null,"activeAlert":null,"featuresBrokenHint":null}],
    "activeAlertsCount":1 },
  "traceId":"dajkkl_12373","status":"SUCCESS","message":"Family home fetched successfully","errors":null,"statusCode":200 }
```

### 6.2 `GET /members/M003` (Dad offline)
```json
{ "data": {
    "member":{
      "memberId":"M003","msisdn":"919812300003","relationship":"Father","airtelCustomer":0,
      "role":"MEMBER","isResponder":false,"membershipStatus":"Active",
      "deviceStatus":{"batteryStatus":"6","ringerStatus":"NORMAL","networkStrength":"NONE",
        "lastSeenOnNetworkTime":"2026-11-25T18:40:00Z","unreachability":"SWITCHED_OFF",
        "permissions":"ENABLED","location":null,"networkLastLocation":"Available"},
      "latestCheckInSummary":null,
      "activeAlert":{"alertType":"LOW_BATTERY","message":"Dad's phone is switched off","raisedAt":"2026-11-25T18:41:00Z"},
      "featuresBrokenHint":"Location is unavailable"},
    "services":[{"service":"SOS","working":false,"status":"NOT_WORKING","missingPermission":"LOCATION"}],
    "latestCheckIn":null,
    "deviceSafety":{"status":"ON","protections":["Dangerous websites","Scam links","Ads"]},
    "parentalControl":{"activated":false,"screenTimeDailyMinutes":null} },
  "traceId":"dajkkl_12374","status":"SUCCESS","message":"Member fetched successfully","errors":null,"statusCode":200 }
```
> `services`, `latestCheckIn`, `deviceSafety`, `parentalControl` shown for shape only — downstream source **pending**.

### 6.3 `GET /history`
```json
{ "data": {
    "historyInfos":[
      {"eventId":"H101","eventType":"CHECK_IN","memberMsisdn":"919812300002","displayName":"Mom","status":"Received","message":"Mom replied 'I'm fine' to the 9:00 am check-in","eventTimestamp":"2026-11-26T09:04:00Z"},
      {"eventId":"H099","eventType":"FRAUD","displayName":"Mom","status":"Warned","message":"Mom got a spam call — you sent her a warning","eventTimestamp":"2026-11-25T13:42:00Z"}] },
  "traceId":"dajkkl_12375","status":"SUCCESS","message":"History fetched successfully","errors":null,"statusCode":200 }
```

---

## 7. Enumerations

| Enum | Values |
|---|---|
| `circleStatus` | Active, Expiring, Paused, Closing |
| `role` | ADMIN, CO_ADMIN, SUB_ADMIN, SPONSER, MEMBER |
| `membershipStatus` | Active, InvitePending, Paused, Inactive |
| `service` | CHECKIN, SOS, FRAUD_SPAM, REACHABILITY, SAFE_TRIP, DEVICE_SAFETY, PARENTAL_CONTROLS |
| `ServiceStatus.status` | WORKING, NOT_WORKING, MISSING_PERMISSION, NOT_SUBSCRIBED, NOT_AVAILABLE |
| `deviceStatus.ringerStatus` | NORMAL, VIBRATE, SILENT |
| `deviceStatus.networkStrength` | STRONG, MODERATE, WEAK, NONE |
| `deviceStatus.unreachability` | SWITCHED_OFF, NO_COVERAGE, SWITCHED_OFF_OR_FLIGHT, BATTERY_DEAD, INACTIVE_NUMBER (`null` = reachable) |
| `deviceStatus.permissions` | ENABLED, DISABLED, PARTIAL |
| `alertType` | SOS, CHECKIN, CHECKIN_NEED_HELP, FRAUD_SPAM, LOW_BATTERY, BACK_ONLINE, GEOFENCE, DEVICE_SAFETY, CIRCLE_EVENT, PARENTAL_REQUEST |
| `eventType` (history) | CHECK_IN, SOS, FRAUD, ALARM, DEVICE_STATUS |

## 8. Error envelope & codes

Error response shape:
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "Query parameter 'familyId' is required",
  "errors": [ { "code": "SH-40001", "message": "Query parameter 'familyId' is required", "field": "familyId" } ],
  "statusCode": 400 }
```

| app `code` | `statusCode` | type | Meaning |
|---|---|---|---|
| `SH-40001` | 400 | VALIDATION | Missing/invalid `familyId` / param |
| `SH-40101` | 401 | AUTH | Missing/invalid token |
| `SH-40301` | 403 | FORBIDDEN | Caller not a member of the circle (BOLA) |
| `SH-40401` | 404 | RESOURCE_NOT_FOUND | Family / member not found |
| `SH-42901` | 429 | RATE_LIMIT | Per-MSISDN rate limit — retry after backoff |
| `SH-50000` | 500 | UNKNOWN | Unexpected orchestrator error |
| `SH-50302` | 502 | DOWNSTREAM | FSC / UCM / Network / Whalebone failed |
| `SH-50401` | 504 | DOWNSTREAM | Downstream timed out |

**Why an app `code` in addition to `statusCode`?** `statusCode` is the HTTP transport category (many errors share 400/502); the app `code` (`SH-xxxxx`) is a **stable, precise business-error id** that doesn't change with HTTP status or message wording — used by the client to branch logic, and by support/ops to correlate logs via `traceId`. `field` names the offending parameter.

## 9. Non-functional

- **Caching:** `/home` is a heavy fan-out — cache per family ~1–2 min; signals are hourly-cadence, SOS/live read fresh.
- **Role scoping:** pass caller `msisdn`/`role`; fraud & low-battery are responder-only in `/history`.
- **Non-Airtel members:** network signals absent → `deviceStatus` network fields (`networkStrength`, `networkLastLocation`, `lastSeenOnNetworkTime`) come back null/NONE; app shows the fixed "unavailable features" message.
- **Tracing:** `X-Request-ID` propagated App → BEFE → Channel BE → downstream; returned as `traceId`.

## 10. Downstream mapping (quick reference)

| BEFE API | FSC | UCM | Network/Whalebone |
|---|---|---|---|
| `/home` | family/get, member/get, device/status/fetch, history/fetch | titles | active-services; Whalebone DS status |
| `/members/{id}` | member/get, device/status/fetch, trigger/checkin/status/check | title | Whalebone DS/parental (if advanced) |
| `/history` | history/fetch | titles | — |

## 11. Change log

| Date | Version | Change |
|---|---|---|
| 26 Nov 2026 | 1.0 | Initial Layer-1 spec: `/home`, `/members/{id}`, `/history` with aggregate DTOs + examples |
| 29 Nov 2026 | 1.1 | Naming sync with swagger: `me`→`currentMember`; shared `Member` with `deviceStatus` **inside** (unified `DeviceStatus`: `batteryStatus`, `ringerStatus`, `networkStrength`, `lastSeenOnNetworkTime`, `unreachability`, `permissions`, `location`, `networkLastLocation`); removed `responders[]`, `Signals`/`DeviceDetail`/`MemberInfo` split, `checkInHistory`, `safetyReportUrl`; `/members` → `member` + `services` + `latestCheckIn` + `deviceSafety` + `parentalControl` (last four marked **source-pending**) |

---

*Attachments: `befe-layer1-swagger.html` (Swagger UI, Try-it-out), `befe-layer1-swagger.json` (import to Postman). This page is the source of truth for the App ↔ BEFE contract.*
