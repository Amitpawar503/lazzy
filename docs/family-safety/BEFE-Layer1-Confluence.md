# Family Safety — BEFE Layer-1 API Specification

> **Space:** Family Safety · **Status:** Draft for review · **Owner:** Channel / BEFE · **Last updated:** 4 Dec 2026 · **Swagger:** BEFE Layer-1 v1.3
> **Related:** FSC v2.0 swagger (`/fsc`) · BEFE Check-in / SOS contracts (Layer-2) · **BEFE Device Safety & Parental Control contract (Layer-3)** · Whalebone API-flow HLD · End-to-End API-flow HLD · Device-Info Requirements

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
- **Envelope (all responses, v1.2):** FLAT — business fields sit at the top level alongside `responseCode`, `responseMessage`, `traceId`. **No `data` wrapper.**
  - Success: payload fields at top level, `responseCode="0"`, `responseMessage="SUCCESS"`.
  - Error: `responseCode` = primary app code (e.g. `SH-40001`), `responseMessage` = text, `statusCode=4xx/5xx`, `errors=[{code,message,field}]`.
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
| `member` | Member | the same shared `Member` object as on `/home` (identity + `deviceStatus` inside + `protectionSummary`) |
| `services[]` | ServiceStatus | per-service availability/health — **source pending** |
| `latestCheckIn` | CheckInEntry | FSC check-in — **source pending** |
| `protection` | MemberProtection | **v1.3** — full Whalebone protection detail: `statusSource`, `statusAsOf`, `deviceProvisioned`, `billable`, `services[]` → `features[]` |

**`MemberProtection.services[]`** (`ProtectionService`): `service` (`DEVICE_SAFETY` \| `PARENTAL_CONTROL` \| `AD_BLOCKING`), `status` (`ENABLED` \| `DISABLED`, from the device's Whalebone tags), `features[]`.
**`features[]`** (`ProtectionFeature`): `feature` (`DANGEROUS_DOMAINS` \| `SCAM_LINKS` \| `CONTENT_FILTER` \| `APPLICATION_BLOCKING` \| `AD_BLOCKING`), `status` (`ACTIVE` \| `BLOCKED` \| `NOT_CONFIGURED` \| `DISABLED` \| `UNKNOWN`), `inactivityReason`.

> **Removed from this response:** `checkInHistory`, `deviceDetail`/`MemberInfo` split, `safetyReportUrl`, `activeAlert` at top level (alert now rides inside `Member.activeAlert`). `deviceStatus` is **inside** `member`, not a separate object. **v1.3 also removes** the placeholder `deviceSafety {status, protections[]}` and `parentalControl {activated, screenTimeDailyMinutes}` — both are superseded by `protection`.
>
> **Source note:** `services` and `latestCheckIn` remain **source-pending**. `protection` is now **bound** — source is the Whalebone Summary API `GET /management/subscriptions/{familyId}/devices/protection-status`. While that API is in development, Channel BE derives on/off from device tags and returns `statusSource: DERIVED_FROM_TAGS` with every feature `status: UNKNOWN`.
>
> ⚠️ **The app must render `UNKNOWN` as "status unavailable", never as "off"** — showing it as off would tell a parent their child is unprotected when they may well be protected.
>
> **Layer-1 stays read-only.** Every protection *write* (service toggles, content filter, app blocking, schedule, allow/deny list) lives in **BEFE Layer-3** `/protection/*`. See the *Device Safety & Parental Control API Contract* page.

---

## 5. API 3 — `GET /history`

**Purpose:** alerts & activity history.
**Query:** `familyId` (required), `msisdn`, `eventType` (CHECK_IN/SOS/FRAUD/ALARM/DEVICE_STATUS), `scope` (active/history/all), `role`, `fromDate`, `toDate`.

**Fans out to:** `history/fetch` (+ UCM titles). **Role-scoped:** fraud & low-battery visible to responders only.

**Response:** `historyInfos[]` of `HistoryItem { eventId, eventType, eventTimestamp, memberMsisdn, displayName, status, message, additionalData }`.

---

## 6. Example responses

> **Envelope (v1.2):** FLAT — business fields sit at the top level next to `responseCode` (`"0"` = success), `responseMessage` (`"SUCCESS"`) and `traceId`. No `data` wrapper.

### 6.1 `GET /home`
```json
{
  "familyId":"123","familyName":"Safety Circle","circleStatus":"Active",
  "currentMember":{
    "memberId":"M001","msisdn":"9810000001","relationship":"SELF","airtelCustomer":0,
    "role":"ADMIN","isResponder":true,"membershipStatus":"Active",
    "deviceStatus":{"batteryStatus":"82","ringerStatus":"SILENT","networkStrength":"STRONG",
      "lastSeenOnNetworkTime":"2026-11-26T09:41:00Z","unreachability":null,
      "permissions":"ENABLED","location":"Available","networkLastLocation":"Available"},
    "latestCheckInSummary":"Replied 'I'm fine' at 9:04 am","activeAlert":null,"featuresBrokenHint":null,
    "protectionSummary":{"deviceSafety":"ENABLED","parentalControl":"DISABLED","adBlocking":"ENABLED",
      "attentionNeeded":false,"statusSource":"SUMMARY_API"} },
  "members":[
    {"memberId":"M003","msisdn":"9810000003","relationship":"Father","airtelCustomer":0,
     "role":"MEMBER","isResponder":false,"membershipStatus":"Active",
     "deviceStatus":{"batteryStatus":"6","ringerStatus":"NORMAL","networkStrength":"NONE",
       "lastSeenOnNetworkTime":"2026-11-25T18:40:00Z","unreachability":"SWITCHED_OFF",
       "permissions":"ENABLED","location":null,"networkLastLocation":"Available"},
     "latestCheckInSummary":"Paused until phone is back on",
     "activeAlert":{"alertId":"AL77","alertType":"BACK_ONLINE","status":"OPEN",
       "createdOn":"2026-11-25T18:40:00Z","summary":"Notify when phone is back online"},
     "featuresBrokenHint":"Location is unavailable",
     "protectionSummary":{"deviceSafety":"ENABLED","parentalControl":"ENABLED","adBlocking":"DISABLED",
       "attentionNeeded":true,"statusSource":"SUMMARY_API"}}],
  "activeAlertsCount":1,
  "responseCode":"0","responseMessage":"SUCCESS","traceId":"b70f89b1" }
```

### 6.2 `GET /members/M003` (Dad offline)
```json
{
  "member":{
    "memberId":"M003","msisdn":"9810000003","relationship":"Father","airtelCustomer":0,
    "role":"MEMBER","isResponder":false,"membershipStatus":"Active",
    "deviceStatus":{"batteryStatus":"6","ringerStatus":"NORMAL","networkStrength":"NONE",
      "lastSeenOnNetworkTime":"2026-11-25T18:40:00Z","unreachability":"SWITCHED_OFF",
      "permissions":"ENABLED","location":null,"networkLastLocation":"Available"},
    "latestCheckInSummary":"Paused until phone is back on",
    "activeAlert":{"alertId":"AL77","alertType":"BACK_ONLINE","status":"OPEN",
      "createdOn":"2026-11-25T18:40:00Z","summary":"Notify when phone is back online"},
    "featuresBrokenHint":"Location is unavailable"},
  "services":[
    {"service":"CHECKIN","available":true,"working":true,"status":"WORKING","missingPermission":null},
    {"service":"SOS","available":true,"working":false,"status":"NOT_WORKING","missingPermission":"LOCATION"}],
  "latestCheckIn":{"id":"CK55","status":"Responded","response":"I'm fine","scheduleType":"Periodic","lastUpdatedOn":"2026-11-25T09:04:00Z"},
  "protection":{
    "statusSource":"SUMMARY_API","statusAsOf":"2026-12-04T09:12:00Z",
    "deviceProvisioned":true,"billable":true,
    "services":[
      {"service":"DEVICE_SAFETY","status":"ENABLED","features":[
        {"feature":"DANGEROUS_DOMAINS","status":"ACTIVE","inactivityReason":null},
        {"feature":"SCAM_LINKS","status":"BLOCKED","inactivityReason":"INSUFFICIENT_PERMISSIONS"}]},
      {"service":"PARENTAL_CONTROL","status":"ENABLED","features":[
        {"feature":"CONTENT_FILTER","status":"NOT_CONFIGURED","inactivityReason":"CONTENT_FILTER_NOT_CONFIGURED"},
        {"feature":"APPLICATION_BLOCKING","status":"NOT_CONFIGURED","inactivityReason":"APP_FILTER_NOT_CONFIGURED"}]},
      {"service":"AD_BLOCKING","status":"DISABLED","features":[
        {"feature":"AD_BLOCKING","status":"DISABLED","inactivityReason":"SERVICE_DISABLED"}]}]},
  "responseCode":"0","responseMessage":"SUCCESS","traceId":"b70f89b1" }
```
> `services` and `latestCheckIn` shown for shape only — downstream source **pending**. `checkInHistory` was **removed** in v1.2.
> `protection` is **bound** (Whalebone Summary API) as of v1.3 and replaces the old `deviceSafety` / `parentalControl` placeholders. Writes are in BEFE Layer-3 `/protection/*`.

### 6.3 `GET /history`
```json
{
  "historyInfos":[
    {"eventId":"H101","eventType":"CHECK_IN","memberMsisdn":"919812300002","displayName":"Mom","status":"Received","message":"Mom replied 'I'm fine' to the 9:00 am check-in","eventTimestamp":"2026-11-26T09:04:00Z"},
    {"eventId":"H099","eventType":"FRAUD","memberMsisdn":"919812300002","displayName":"Mom","status":"Warned","message":"Mom got a spam call — you sent her a warning","eventTimestamp":"2026-11-25T13:42:00Z"}],
  "responseCode":"0","responseMessage":"SUCCESS","traceId":"b70f89b1" }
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

Error response shape (FLAT — v1.2):
```json
{ "responseCode": "SH-40001",
  "responseMessage": "Query parameter 'familyId' is required",
  "traceId": "b70f89b1",
  "statusCode": 400,
  "errors": [ { "code": "SH-40001", "message": "Query parameter 'familyId' is required", "field": "familyId" } ] }
```
> On success `responseCode` = `"0"` and `responseMessage` = `"SUCCESS"`; on error `responseCode` carries the primary app code (also repeated, with `field`, inside `errors[]`).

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

| BEFE API | FSC | UCM | Whalebone |
|---|---|---|---|
| `/home` | family/get, member/get, device/status/fetch, history/fetch | titles | `subscriptions/{familyId}/devices/protection-status` → `Member.protectionSummary` (fallback: `…/devices` tags) |
| `/members/{id}` | member/get, device/status/fetch, trigger/checkin/status/check | title | `subscriptions/{familyId}/devices/protection-status` → `protection` (fallback: tags + `/filter`, `/applications`, `/scheduled-filter`) |
| `/history` | history/fetch | titles | — |

> Layer-1 reads protection status only. All protection **writes** are BEFE **Layer-3** `/protection/*` → Whalebone Device Management. Blocked-activity history (threats, scam links, content, ads) is Layer-3 `GET /protection/activity` → Whalebone Events / URL events / Content APIs — it is **not** part of `/history`, which stays FSC-sourced.

## 11. Change log

| Date | Version | Change |
|---|---|---|
| 26 Nov 2026 | 1.0 | Initial Layer-1 spec: `/home`, `/members/{id}`, `/history` with aggregate DTOs + examples |
| 29 Nov 2026 | 1.1 | Naming sync with swagger: `me`→`currentMember`; shared `Member` with `deviceStatus` **inside** (unified `DeviceStatus`: `batteryStatus`, `ringerStatus`, `networkStrength`, `lastSeenOnNetworkTime`, `unreachability`, `permissions`, `location`, `networkLastLocation`); removed `responders[]`, `Signals`/`DeviceDetail`/`MemberInfo` split, `checkInHistory`, `safetyReportUrl`; `/members` → `member` + `services` + `latestCheckIn` + `deviceSafety` + `parentalControl` (last four marked **source-pending**) |
| 29 Nov 2026 | 1.2 | **Envelope flattened** to `responseCode`/`responseMessage`/`traceId` (removed `data` wrapper + `status`/`message`/`statusCode` on success); `checkInHistory` removed from member |
| 4 Dec 2026 | 1.3 | **Whalebone protection status bound.** Added `Member.protectionSummary` (compact `deviceSafety`/`parentalControl`/`adBlocking` + `attentionNeeded` roll-up for the Home list / family view page) and `MemberDetailResponse.protection` (`MemberProtection` → `ProtectionService[]` → `ProtectionFeature[]`). **Removed** the placeholder `deviceSafety {status, protections[]}` and `parentalControl {activated, screenTimeDailyMinutes}`. Source: Whalebone Summary API, with a tag-derived fallback that reports feature status as `UNKNOWN` (`statusSource`). Envelope unchanged. Writes live in new **Layer-3** `/protection/*`. |

## 12. Field-name change map

The swagger (`info.x-field-changes`) records the same list. Field renames applied as the contract evolved:

| Old | New | Where |
|---|---|---|
| `{ data:{…}, status, message, statusCode }` wrapper | **flat** `responseCode` + `responseMessage` + `traceId` | all responses (v1.2) |
| `transactionId` | `traceId` | envelope |
| `me` | `currentMember` | `/home` |
| `membershipId` (member card) | `memberId` | `Member` |
| `signals` / `Signals` object | `deviceStatus` / `DeviceStatus` | `Member` (shared) |
| `reachabilityReason` | `deviceStatus.unreachability` (null = reachable) | `DeviceStatus` |
| `batteryPercent` / `lastBatteryLevel` (int) | `deviceStatus.batteryStatus` (string) | `DeviceStatus` |
| `ringerMode` | `deviceStatus.ringerStatus` | `DeviceStatus` |
| `lastOnNetworkAt` | `deviceStatus.lastSeenOnNetworkTime` | `DeviceStatus` |
| — (new) | `deviceStatus.permissions`, `deviceStatus.location`, `deviceStatus.networkLastLocation` | `DeviceStatus` |
| `simStatus` | *(dropped)* | `DeviceStatus` |
| `AlertSummary.message` | `AlertSummary.summary` | `AlertSummary` |
| `AlertSummary.raisedAt` | `AlertSummary.createdOn` | `AlertSummary` |
| — (new) | `AlertSummary.alertId`, `AlertSummary.status` | `AlertSummary` |
| `MemberInfo` + `deviceDetail`/`DeviceDetail` split | single shared `Member` (with `deviceStatus` inside) | `/members` |
| `parental` | `parentalControl` | `/members` |
| `safetyReportUrl` | *(removed)* | `/members` |
| `checkInHistory` | *(removed, v1.2)* | `/members` |
| `responders[]` (top-level) | *(removed → `Member.isResponder`)* | `/home` |
| `deviceSafety { status, protections[] }` | `protection.services[]` where `service=DEVICE_SAFETY` (v1.3) | `/members` |
| `parentalControl { activated, screenTimeDailyMinutes }` | `protection.services[]` where `service=PARENTAL_CONTROL` (v1.3) | `/members` |
| — (new) | `Member.protectionSummary` (v1.3) | `/home`, `/members` |
| — (new) | `protection.statusSource`, `.statusAsOf`, `.deviceProvisioned`, `.billable` (v1.3) | `/members` |

---

*Attachments: `befe-layer1-swagger.html` (Swagger UI, Try-it-out), `befe-layer1-swagger.json` (import to Postman). This page is the source of truth for the App ↔ BEFE contract.*
