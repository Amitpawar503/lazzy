# Family Safety — BEFE Check-in API Contract (App → Channel BE)

Diagrams on this page are Mermaid. Paste each block into a Mermaid Diagram macro (or type `/mermaid`) when you create the page.

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (Check-in), v1.4 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 trigger/checkin + Device Status + UCM + History. |
| **Related page** | BEFE Layer-1 API Contract · BEFE SOS API Contract · Check-in & SOS HLD/LLD |

Sources: Figma *06 Check-ins* (`1105:270566`); PRD US 20–23; FSC v2.0 Swagger (`/fsc`); FSC↔BEFE API Requirements B26–B32.

---

## 1. Overview

Two operations cover the Check-ins journey — one GET (merged list + detail) and one unified action POST. The app calls one of them per screen; Channel BE does the fan-out behind it, so adding a downstream system does not need an app release.

| Endpoint | Method | Screen | Downstream calls |
|---|---|---|---|
| `GET /checkins` | GET | Check-ins hub (open + recent); `?checkinId` = one detail | 1–3 |
| `POST /checkins` | POST | Create / reply (okay·need help) / dismiss / pause / resume | 1–2 |

A few rules the implementation follows: the FSC trigger APIs are the system of record; names come from **UCM** and reachability/`deliveryHint` from **Device Status**, both as enrichment — if either is slow it degrades (name → masked MSISDN, hint → `NA`) rather than failing the screen. Closed/past check-ins for `scope=recent` come from **History** (`eventType=CHECK_IN`). Every response carries a `traceId` passed to each downstream, so one id follows end to end.

### Where Check-in sits

```mermaid
flowchart TB
    subgraph APP[App / PageSpace]
      S1[Check-ins hub]
      S2[Check in on Mom / everyone]
      S3[Reply: I'm fine / I need help]
      S4[Schedules · pause while travelling]
    end
    subgraph BEFE[BEFE / Guardian  /befe/fsc/v1]
      G[GET /checkins]
      P[POST /checkins]
    end
    subgraph CBE[Channel BE — orchestrator]
      AGG[Aggregate · compose · role-scope]
    end
    FSC[(FSC v2.0<br/>trigger/checkin · status/check)]
    DS[(Device Status<br/>device/status/fetch)]
    UCM[(UCM<br/>names / relationship)]
    HIST[(History<br/>history/fetch CHECK_IN)]
    S1 --> G
    S2 --> P
    S3 --> P
    S4 --> P
    G --> AGG
    P --> AGG
    AGG --> FSC
    AGG --> DS
    AGG --> UCM
    AGG --> HIST
```

### End-to-end flow (tiers: App → BEFE → Channel BE → downstream)

```mermaid
flowchart TB
    subgraph T1[App tier]
      APP[Thanks App]
    end
    subgraph T2[BEFE / Guardian — Layer-2 gateway]
      BE[/checkins · GET and POST/]
    end
    subgraph T3[Channel BE — Family Safety orchestrator]
      OR[auth · validate · fan-out · compose · role-scope]
    end
    subgraph T4[Downstream systems]
      FSC[FSC / Network  /fsc<br/>trigger/checkin · status/check<br/>device/status/fetch · history/fetch]
      UCM[UCM<br/>names / relationship]
      WB[Whalebone<br/>device-safety / parental — NOT used for check-in]
    end
    APP -->|HTTPS Bearer token| BE
    BE -->|forward + caller from token| OR
    OR --> FSC
    OR --> UCM
    OR -. not called .- WB
    FSC -->|state + device status| OR
    UCM -->|names| OR
    OR -->|CheckinActionData / CheckinInfo| BE
    BE -->|200 - data, status:SUCCESS| APP
```

### End-to-end sequence (App → BEFE → Channel BE → Network/UCM)

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE / Guardian
    participant CBE as Channel BE
    participant FSC as FSC / Network (/fsc)
    participant UCM
    participant WB as Whalebone
    App->>BEFE: POST /checkins { action:CREATE, targetMsisdns[], schedule }
    BEFE->>CBE: forward (caller MSISDN + role from token)
    CBE->>UCM: verify caller ∈ circle (+ titles)
    UCM-->>CBE: membership, names/relationship
    CBE->>FSC: device/status/fetch(target) — reachability
    FSC-->>CBE: device status → deliveryHint
    CBE->>FSC: trigger/checkin/ CREATE (familyId, initiator, target, schedule)
    FSC-->>CBE: ResponseGenericPojo (triggerId)
    Note over CBE,WB: Whalebone not involved for check-in (device-safety / parental only)
    CBE->>CBE: compose + role-scope (need-help visibility)
    CBE-->>BEFE: CheckinActionData { checkinId, action, status, deliveryHint }
    BEFE-->>App: 200 { data, status:SUCCESS, traceId }
```

> **Read path** (`GET /checkins`) uses the same tiers: `BEFE → Channel BE →` (FSC `status/check` **‖** UCM names **‖** History `CHECK_IN`) → compose → back up to the App. Whalebone is never called on the Check-in journey.

---

## 2. Conventions

### Request headers

| Header | Required | Purpose |
|---|---|---|
| `Authorization: Bearer <token>` | Yes | Guardian auth. Caller MSISDN + role derived from the token. |
| `Accept: application/json` | Yes | |
| `X-Request-Id` | No | Client correlation id. Echoed back as `traceId`. |

### Success envelope
Every 200 response wraps the payload.

| Field | Type | Notes |
|---|---|---|
| `data` | object | the payload |
| `traceId` | string | correlation id, passed to every downstream |
| `status` | string | `SUCCESS` on 2xx |
| `message` | string | e.g. "Check-ins fetched successfully" |
| `errors` | ApiError[] | `null` on success |
| `statusCode` | int | mirrors the HTTP status (200) |

### Error envelope — `ErrorResponse`

| Field | Type | Required | Notes |
|---|---|---|---|
| `data` | object | — | `null` on error |
| `traceId` | string | No | same id as the success path |
| `status` | string | Yes | always `FAILURE` |
| `message` | string | No | human-readable summary |
| `errors` | ApiError[] | Yes | one or more structured errors |
| `statusCode` | int | Yes | mirrors the HTTP status |

**`ApiError`:** `code` (string, app code e.g. `SH-40001`), `message` (string), `field` (string, offending param if any).

### Error codes (same across both operations)

| HTTP | Code | Meaning |
|---|---|---|
| 400 | `SH-40001` | missing/invalid param or `action` (bad enum, missing `checkinId` on a non-CREATE action) |
| 401 | `SH-40101` | missing or invalid token |
| 403 | `SH-40301` | caller is not a member of the circle |
| 404 | `SH-40401` | circle / member / check-in not found |
| 409 | `SH-40901` | state conflict — already responded, check-in already dismissed/expired |
| 429 | `SH-42901` | per-MSISDN rate limit — retry after backoff |
| 500 | `SH-50000` | unexpected error |
| 502 | `SH-50302` | FSC state call failed (enrichment failures do not 502) |
| 504 | `SH-50401` | downstream timed out |

**Example error body:**
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "checkinId is required for action RESPONSE",
  "errors": [ { "code": "SH-40001", "message": "checkinId is required for action RESPONSE", "field": "checkinId" } ],
  "statusCode": 400 }
```

---

## 3. GET /checkins

Returns the Check-ins hub for the circle; with `?checkinId` it returns that one check-in's full detail (incl. `responses[]`). `operationId: getCheckins`, tag `Check-in`.

### Downstream calls

| System | API | What it contributes | If it fails |
|---|---|---|---|
| FSC | `GET /api/v1/trigger/checkin/status/check?familyId` (or `triggerId`) | `checkins[]` — status, schedule, responses | 502 if this fails |
| UCM | names batch for the target MSISDNs | `targetDisplayName` | falls back to a masked MSISDN |
| History | `GET /api/v1/history/fetch?familyId&eventType=CHECK_IN` | `scope=recent` (closed/past) | recent list comes back empty |

### Request

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `familyId` | query | string | Yes | Circle id |
| `checkinId` | query | string | No | Return ONE check-in's detail instead of the list |
| `msisdn` | query | string | No | Filter to one member |
| `scope` | query | enum | No | `open` (awaiting) · `recent` (answered/closed) · `all` |
| `role` | query | string | No | Caller role (re-derived from token; hint only) |

```http
GET /befe/fsc/v1/checkins?familyId=FAM1024&scope=open HTTP/1.1
Host: guardian.airtel.com
Authorization: Bearer <token>
Accept: application/json
```

### Response — `data.checkins[]` of `CheckinInfo`

| Field | Type | Description |
|---|---|---|
| `checkinId` | string | = FSC `triggerId` |
| `familyId`, `initiatorMsisdn` | string | |
| `targetMsisdn` | string | member MSISDN |
| `targetDisplayName` | string | relation/name via UCM |
| `status` | enum | Active / Dismissed / Paused |
| `message` | string | shown to the target |
| `scheduleType` | enum | OneTime / Periodic |
| `scheduleTime` | string | HH:mm local |
| `scheduleDays` | enum[] | EVERYDAY/WEEKDAYS/MON…SUN |
| `startDate`, `endDate` | date | |
| `latestResponse` | CheckinLatestResponse | `{responseText, responseStatus, respondedAt}` |
| `requestedAt` | date-time | when raised |
| `escalationStage` | enum | AWAITING / REMINDED / IVR / RESPONDED / NEED_HELP / EXPIRED |
| `needsHelp` | bool | member replied "I need help" |
| `responses[]` | CheckinResponseInfo | full history — on the `?checkinId` view |

**Sample 200 response:**
```json
{ "data": { "checkins": [
    { "checkinId": "CK55", "familyId": "FAM1024", "initiatorMsisdn": "919812300001",
      "targetMsisdn": "919812300002", "targetDisplayName": "Mom", "status": "Active",
      "message": "Reached home yet?", "scheduleType": "Periodic", "scheduleTime": "09:00",
      "scheduleDays": ["WEEKDAYS"], "startDate": "2026-11-01", "endDate": null,
      "latestResponse": { "responseText": "I'm fine", "responseStatus": "Received", "respondedAt": "2026-11-26T09:04:00Z" },
      "requestedAt": "2026-11-26T09:00:00Z", "escalationStage": "RESPONDED", "needsHelp": false },
    { "checkinId": "CK56", "targetMsisdn": "919812300003", "targetDisplayName": "Dad", "status": "Active",
      "scheduleType": "OneTime", "scheduleTime": "18:00",
      "latestResponse": { "responseText": null, "responseStatus": "Pending", "respondedAt": null },
      "requestedAt": "2026-11-26T18:00:00Z", "escalationStage": "AWAITING", "needsHelp": false } ] },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Check-ins fetched successfully", "errors": null, "statusCode": 200 }
```

### Errors
`400` familyId missing · `401` · `403` caller not in circle · `404` check-in/family not found · `429` · `500` · `502` FSC status/check failed · `504`.

### API flow

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE / Guardian
    participant CBE as Channel BE
    participant FSC as FSC (trigger/checkin)
    participant UCM
    participant HIST as History
    App->>BEFE: GET /checkins?familyId&scope&checkinId?
    BEFE->>CBE: getCheckins(familyId, checkinId?)
    par
      CBE->>FSC: status/check(familyId | triggerId, targetMsisdn)
      CBE->>UCM: names(msisdn[])
      CBE->>HIST: history/fetch(CHECK_IN) [scope=recent]
    end
    CBE->>CBE: compose CheckinInfo[] · role-scope need-help
    CBE-->>BEFE: CheckinListData
    BEFE-->>App: 200 { data, status:SUCCESS }
```

### Fan-out

```mermaid
flowchart LR
    G[GET /checkins familyId<br/>?checkinId ?scope] --> AGG[Aggregator]
    AGG --> F[FSC status/check]
    AGG --> U[UCM names]
    AGG --> H[History recent]
    F --> C[Compose CheckinInfo]
    U --> C
    H --> C
    C --> R[CheckinListApiResponse]
```

---

## 4. POST /checkins

Single POST for all check-in writes, switched by `action`. `operationId: checkinAction`, tag `Check-in`. `checkinId` is required for every action except `CREATE`.

| `action` | Purpose | Downstream (FSC `trigger/checkin/`) |
|---|---|---|
| `CREATE` | ad-hoc check-in to `targetMsisdns[]` | `CREATE` per target (+ Device Status → `deliveryHint`) |
| `RESPONSE` | I'm okay / I need help | `RESPONSE` (`checkinResponse`, `checkinTime`) |
| `DISMISS` | sender closes | `DISMISS` |
| `PAUSE` / `RESUME` | schedule control (travel) | `PAUSE` / `RESUME` |

### Request body — `CheckinActionRequest`

| Field | Type | Applies to | Notes |
|---|---|---|---|
| `action` | enum | all | CREATE / RESPONSE / DISMISS / PAUSE / RESUME |
| `checkinId` | string | all but CREATE | = FSC triggerId |
| `targetMsisdns` | string[] | CREATE | 1+ targets (multi-target) |
| `message` | string | CREATE | shown to target |
| `scheduleType`, `scheduleTime`, `scheduleDays`, `startDate`, `endDate` | — | CREATE | schedule |
| `responseAction` | enum | RESPONSE | OKAY / NEED_HELP |
| `responseText` | string | RESPONSE | optional status text |
| `respondedAt` | date-time | RESPONSE | |

**Sample requests:**
```json
// CREATE
{ "action": "CREATE", "targetMsisdns": ["919812300002"], "message": "Reached home yet?",
  "scheduleType": "Periodic", "scheduleTime": "09:00", "scheduleDays": ["WEEKDAYS"], "startDate": "2026-12-01" }
// RESPONSE
{ "action": "RESPONSE", "checkinId": "CK55", "responseAction": "OKAY", "responseText": "I'm fine" }
// DISMISS / PAUSE / RESUME
{ "action": "PAUSE", "checkinId": "CK55" }
```

### Response — `data` = `CheckinActionData`

| Field | Type | Notes |
|---|---|---|
| `checkinId` | string | |
| `action` | enum | echo of the action performed |
| `status` | enum | Active / Dismissed / Paused |
| `deliveryHint` | enum | [CREATE] DELIVERED / TARGET_UNREACHABLE / NA — from Device Status |

**Sample 200 response:**
```json
{ "data": { "checkinId": "CK55", "action": "RESPONSE", "status": "Active", "deliveryHint": "NA" },
  "traceId": "dajkkl_12374", "status": "SUCCESS",
  "message": "Check-in action completed successfully", "errors": null, "statusCode": 200 }
```

### Errors
`400` bad/missing `action` or `checkinId` · `403` caller not in circle · `404` check-in not found · `409` already responded / dismissed / expired · `502` FSC trigger failed · `504`.

### API flow — create & respond

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE
    participant CBE as Channel BE
    participant UCM
    participant DS as Device Status
    participant FSC as FSC (trigger/checkin)
    App->>BEFE: POST /checkins { action:CREATE, targetMsisdns[], schedule }
    BEFE->>CBE: checkinAction(CREATE)
    CBE->>UCM: verify caller ∈ circle
    loop per target
      CBE->>DS: device/status/fetch(msisdn) → reachability
      CBE->>FSC: trigger/checkin/ CREATE
      FSC-->>CBE: triggerId
    end
    CBE-->>BEFE: { checkinId, action:CREATE, status:Active, deliveryHint }
    BEFE-->>App: 200
    Note over App,FSC: Target replies later
    App->>BEFE: POST /checkins { action:RESPONSE, checkinId, responseAction:OKAY|NEED_HELP }
    CBE->>FSC: trigger/checkin/ RESPONSE
    alt NEED_HELP
      FSC-->>CBE: flag escalation to responders
    end
    BEFE-->>App: 200
```

---

## 5. Models

**CheckinInfo** — §3 field table above.

**CheckinLatestResponse**

| Field | Type | Notes |
|---|---|---|
| `responseText` | string | member reply (null if none yet) |
| `responseStatus` | enum | Pending / Received / Expired / Dismissed |
| `respondedAt` | date-time | |

**CheckinResponseInfo** (detail `responses[]`)

| Field | Type | Notes |
|---|---|---|
| `responseText` | string | |
| `responseStatus` | enum | Pending / Received / Expired / Dismissed |
| `expectedAt` | date-time | when the reply was due |
| `respondedAt` | date-time | |

**CheckinActionData** — §4 field table above.

---

## 6. Who sees what / rules

- **Need-help visibility:** a `NEED_HELP` reply (`needsHelp=true`, `escalationStage=NEED_HELP`) is surfaced to **responders** and the sender, per the circle's responder/role matrix; the caller's role is re-derived from the token.
- **PRD limits:** one open check-in per target; ≤ 3 received/day; reminder/IVR at **15 min**; expire **24 h**; unreachable at send → `deliveryHint=TARGET_UNREACHABLE`, defer IVR and tell the sender.

---

## 7. Enumerations

| Enum | Values |
|---|---|
| `action` | CREATE, RESPONSE, DISMISS, PAUSE, RESUME |
| `responseAction` | OKAY, NEED_HELP |
| `status` | Active, Dismissed, Paused |
| `scheduleType` | OneTime, Periodic |
| `scheduleDays` | EVERYDAY, WEEKDAYS, MON…SUN |
| `responseStatus` | Pending, Received, Expired, Dismissed |
| `escalationStage` | AWAITING, REMINDED, IVR, RESPONDED, NEED_HELP, EXPIRED |
| `deliveryHint` | DELIVERED, TARGET_UNREACHABLE, NA |
| `status` (envelope) | SUCCESS, FAILURE |

---

## 8. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial Check-in API contract (Layer-1 format): GET /checkins (list + `?checkinId` detail), POST /checkins (unified action); FSC v2.0 + Device Status + UCM + History mapping; `{data,…}` envelope; sample JSON + flow/fan-out diagrams |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI), `befe-layer2-swagger.json` (Postman). Pairs with the BEFE SOS API Contract and the Check-in & SOS HLD/LLD.*
