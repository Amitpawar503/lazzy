# Family Safety — BEFE SOS API Contract (App → Channel BE)

Diagrams on this page are Mermaid. Paste each block into a Mermaid Diagram macro (or type `/mermaid`) when you create the page.

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (SOS), v1.4 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 trigger/sos + alarm + Device Status + UCM. |
| **Related page** | BEFE Layer-1 API Contract · BEFE Check-in API Contract · Check-in & SOS HLD/LLD |

Sources: Figma *07 SOS* (`1105:279341`) + SOS live-takeover screen; PRD US 15–17; FSC v2.0 Swagger (`/fsc`); FSC↔BEFE API Requirements B33–B38.

---

## 1. Overview

Two operations cover the SOS journey — one GET (active SOS, merged with by-id detail) and one unified action POST. The app calls one of them per screen; Channel BE does the fan-out behind it.

| Endpoint | Method | Screen | Downstream calls |
|---|---|---|---|
| `GET /sos` | GET | Active SOS / home takeover / Live Activity; `?sosId` = one detail | 1–3 |
| `POST /sos` | POST | Raise / acknowledge / resolve / dissolve / location ping | 1–2 |

A few rules the implementation follows: the FSC trigger APIs are the system of record; the live-takeover card's **battery, signal and ringer** come from **Device Status** and names from **UCM**, both as enrichment — if either is slow it degrades (battery/signal null, name → masked MSISDN) rather than failing the screen. The **countdown is client-side** — `POST /sos action=CREATE` is called only after the cancel window lapses. Responders are alerted first; if none acknowledges within **2 min** the whole circle is alerted (`escalatedToCircle=true`). Every response carries a `traceId` passed to each downstream.

### Where SOS sits

```mermaid
flowchart TB
    subgraph APP[App / PageSpace]
      S1[SOS countdown]
      S2[Live takeover map]
      S3[Responder: I'm responding]
      S4[Sent by mistake / dissolve]
    end
    subgraph BEFE[BEFE / Guardian  /befe/fsc/v1]
      G[GET /sos]
      P[POST /sos]
    end
    subgraph CBE[Channel BE — orchestrator]
      AGG[Aggregate · compose · role-scope]
    end
    FSC[(FSC v2.0<br/>trigger/sos · status/check<br/>cancel · alarm/sos/kill)]
    DS[(Device Status<br/>device/status/fetch)]
    UCM[(UCM<br/>names / relationship)]
    NET[(Network LBS<br/>location fallback)]
    S1 --> P
    S2 --> G
    S3 --> P
    S4 --> P
    G --> AGG
    P --> AGG
    AGG --> FSC
    AGG --> DS
    AGG --> UCM
    FSC -. no GPS .-> NET
```

### End-to-end flow (tiers: App → BEFE → Channel BE → downstream)

```mermaid
flowchart TB
    subgraph T1[App tier]
      APP[Thanks App]
    end
    subgraph T2[BEFE / Guardian — Layer-2 gateway]
      BE[/sos · GET and POST/]
    end
    subgraph T3[Channel BE — Family Safety orchestrator]
      OR[auth · validate · fan-out · compose · role-scope]
    end
    subgraph T4[Downstream systems]
      FSC[FSC / Network  /fsc<br/>trigger/sos · status/check<br/>cancel · alarm/sos/kill · device/status/fetch]
      UCM[UCM<br/>names / relationship]
      NET[Network LBS<br/>location fallback — no GPS]
      WB[Whalebone<br/>device-safety / parental — NOT used for SOS]
    end
    APP -->|HTTPS Bearer token| BE
    BE -->|forward + caller from token| OR
    OR --> FSC
    OR --> UCM
    OR -. not called .- WB
    FSC -. no GPS .-> NET
    FSC -->|state + device status| OR
    UCM -->|names| OR
    OR -->|SosActionData / SosInfo| BE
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
    participant NET as Network LBS
    participant UCM
    participant WB as Whalebone
    App->>App: client countdown (cancel window)
    App->>BEFE: POST /sos { action:CREATE, location }
    BEFE->>CBE: forward (initiator MSISDN + role from token)
    CBE->>FSC: trigger/sos/ CREATE (familyId, initiator, location)
    alt location absent / no GPS
      FSC->>NET: LBS lookup
      NET-->>FSC: lat,long (locationSource=LBS)
    end
    FSC-->>CBE: triggerId ; responders alerted first
    Note over CBE,WB: Whalebone not involved for SOS (device-safety / parental only)
    CBE-->>BEFE: SosActionData { sosId, action, alarmStatus:Active }
    BEFE-->>App: 200 { data, status:SUCCESS }
    Note over FSC: 2-min responder window → escalatedToCircle
    App->>BEFE: GET /sos?sosId (live takeover poll)
    BEFE->>CBE: getSos(sosId)
    par enrich
      CBE->>FSC: sos status/check(triggerId)
      CBE->>FSC: device/status/fetch(initiator) → battery / signal / ringer
      CBE->>UCM: names(initiator, responders)
    end
    CBE-->>BEFE: SosInfo { location, batteryPercent, networkStrength, ringerMode, responders[] }
    BEFE-->>App: 200
```

> `ACKNOWLEDGE` / `RESOLVE` / `DISSOLVE` follow the same `App → BEFE → Channel BE → FSC` chain (DISSOLVE fans to `trigger/sos/cancel` + `alarm/sos/kill`, initiator-only). Whalebone is never called on the SOS journey.

---

## 2. Conventions

### Request headers

| Header | Required | Purpose |
|---|---|---|
| `Authorization: Bearer <token>` | Yes | Guardian auth. Actor MSISDN (initiator/responder/resolver) + role derived from the token. |
| `Accept: application/json` | Yes | |
| `X-Request-Id` | No | Client correlation id. Echoed back as `traceId`. |

### Success envelope

| Field | Type | Notes |
|---|---|---|
| `data` | object | the payload |
| `traceId` | string | correlation id, passed to every downstream |
| `status` | string | `SUCCESS` on 2xx |
| `message` | string | e.g. "SOS fetched successfully" |
| `errors` | ApiError[] | `null` on success |
| `statusCode` | int | mirrors the HTTP status (200) |

### Error envelope — `ErrorResponse`
`data=null`, `traceId`, `status=FAILURE`, `message`, `errors[]`, `statusCode`. **`ApiError`:** `code` (e.g. `SH-40301`), `message`, `field`.

### Error codes (same across both operations)

| HTTP | Code | Meaning |
|---|---|---|
| 400 | `SH-40001` | missing/invalid param or `action` (bad enum, missing `sosId` on non-CREATE, missing `location`) |
| 401 | `SH-40101` | missing or invalid token |
| 403 | `SH-40301` | caller not a member / not responder / **not initiator (DISSOLVE)** |
| 404 | `SH-40401` | circle / member / SOS not found |
| 409 | `SH-40901` | state conflict — SOS already active, resolve-after-resolve, acknowledge-after-resolve |
| 429 | `SH-42901` | per-MSISDN rate limit — retry after backoff |
| 500 | `SH-50000` | unexpected error |
| 502 | `SH-50302` | FSC state call failed (enrichment failures do not 502) |
| 504 | `SH-50401` | downstream timed out |

**Example error body:**
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "Only the initiator can dissolve this SOS",
  "errors": [ { "code": "SH-40301", "message": "Only the initiator can dissolve this SOS", "field": null } ],
  "statusCode": 403 }
```

---

## 3. GET /sos

Returns the circle's **active SOS** (0 or 1); with `?sosId` it returns that one SOS's live detail. `operationId: getSos`, tag `SOS`.

### Downstream calls

| System | API | What it contributes | If it fails |
|---|---|---|---|
| FSC | `GET /api/v1/trigger/sos/status/check?familyId` (or `triggerId`) | `sosEvents[]` — status, responders, location, timestamps | 502 if this fails |
| Device Status | `GET /api/v1/device/status/fetch?msisdn=<initiator>` | `batteryPercent`, `networkStrength`, `ringerMode` (live card) | those fields come back null / NONE |
| UCM | names for initiator + responders | `initiatorDisplayName`, responder `displayName` | masked MSISDN |

### Request

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `familyId` | query | string | Yes | Circle id |
| `sosId` | query | string | No | Return ONE SOS's detail instead of the active one |

```http
GET /befe/fsc/v1/sos?familyId=FAM1024 HTTP/1.1
Host: guardian.airtel.com
Authorization: Bearer <token>
Accept: application/json
```

### Response — `data.sosEvents[]` of `SosInfo`

| Field | Type | Description |
|---|---|---|
| `sosId`, `familyId`, `initiatorMsisdn` | string | |
| `initiatorDisplayName` | string | name via UCM |
| `alarmStatus` | enum | Active / Inactive |
| `acknowledgementStatus` | enum | Acknowledged / UnAcknowledged |
| `resolutionStatus` | enum | Resolved / UnResolved |
| `location` | string | `'lat,long'` |
| `locationSource` | enum | GPS / LBS / NONE |
| `batteryPercent` | int | 0–100 (Device Status); null if unknown |
| `networkStrength` | enum | STRONG / MODERATE / WEAK / NONE (Device Status) |
| `ringerMode` | enum | NORMAL / VIBRATE / SILENT (Device Status) |
| `startedAt` | date-time | `sosAlarmTimestamp` |
| `escalatedToCircle` | bool | true once the 2-min responder window lapses |
| `responders[]` | SosResponder | `{msisdn, displayName, status(Alerted/Responding/Acknowledged), acknowledgedAt}` |
| `resolvedByMsisdn`, `resolvedAt` | string / date-time | |

**Sample 200 response:**
```json
{ "data": { "sosEvents": [
    { "sosId": "SOS901", "familyId": "FAM1024", "initiatorMsisdn": "919812300003", "initiatorDisplayName": "Dad",
      "alarmStatus": "Active", "acknowledgementStatus": "Acknowledged", "resolutionStatus": "UnResolved",
      "location": "19.0760,72.8777", "locationSource": "GPS",
      "batteryPercent": 76, "networkStrength": "MODERATE", "ringerMode": "NORMAL",
      "startedAt": "2026-11-26T21:14:00Z", "escalatedToCircle": false,
      "responders": [ { "msisdn": "919812300002", "displayName": "Mom", "status": "Alerted", "acknowledgedAt": "2026-11-26T21:14:40Z" } ],
      "resolvedByMsisdn": null, "resolvedAt": null } ] },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "SOS fetched successfully", "errors": null, "statusCode": 200 }
```
> When nothing is active, `sosEvents` is an empty array.

### Errors
`400` familyId missing · `401` · `403` not in circle · `404` SOS/family not found · `429` · `500` · `502` FSC status/check failed · `504`.

### API flow

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE / Guardian
    participant CBE as Channel BE
    participant FSC as FSC (trigger/sos)
    participant DS as Device Status
    participant UCM
    App->>BEFE: GET /sos?familyId (or ?sosId)
    BEFE->>CBE: getSos(familyId, sosId?)
    par enrich
      CBE->>FSC: sos status/check(familyId | triggerId)
      CBE->>DS: device/status/fetch(initiator)
      CBE->>UCM: names(initiator, responders)
    end
    CBE->>CBE: compose SosInfo · responder-only visibility
    CBE-->>BEFE: SosListData { sosEvents[] }
    BEFE-->>App: 200 { data, status:SUCCESS }
```

### Fan-out

```mermaid
flowchart LR
    G[GET /sos familyId ?sosId] --> AGG[Aggregator  budget ~1.5s]
    AGG --> F[FSC sos status/check]
    AGG --> D[Device status/fetch]
    AGG --> U[UCM names]
    F --> C[Compose SosInfo]
    D --> C
    U --> C
    C --> R[SosListApiResponse]
```

---

## 4. POST /sos

Single POST for all SOS writes, switched by `action`. `operationId: sosAction`, tag `SOS`. `sosId` required for every action except `CREATE`. Actor MSISDN is derived from the token, not the body.

| `action` | Purpose | Downstream |
|---|---|---|
| `CREATE` | raise after client countdown (location + battery snapshot) | `POST /trigger/sos/` `CREATE` |
| `ACKNOWLEDGE` | responder "I'm responding" | `POST /trigger/sos/` `ACKNOWLEDGE` |
| `RESOLVE` | close (initiator or responder) | `POST /trigger/sos/` `RESOLVE` |
| `DISSOLVE` | **initiator only** — sent by mistake | `DELETE /trigger/sos/cancel` + `POST /alarm/sos/kill` |
| `LOCATION` | live location ping while active | *GAP — `trigger/sos/` update (B38)* |

### Request body — `SosActionRequest`

| Field | Type | Applies to | Notes |
|---|---|---|---|
| `action` | enum | all | CREATE / ACKNOWLEDGE / RESOLVE / DISSOLVE / LOCATION |
| `sosId` | string | all but CREATE | = FSC triggerId |
| `location` | string | CREATE, LOCATION | `'lat,long'`; CREATE absent → Network LBS fallback |
| `capturedAt` | date-time | LOCATION | ping timestamp |
| `note` | string | CREATE, ACKNOWLEDGE, RESOLVE | optional note / ETA |

**Sample requests:**
```json
// CREATE  (after client-side countdown)
{ "action": "CREATE", "location": "19.0760,72.8777", "note": "felt unsafe near station" }
// ACKNOWLEDGE  (responder)
{ "action": "ACKNOWLEDGE", "sosId": "SOS901" }
// RESOLVE
{ "action": "RESOLVE", "sosId": "SOS901", "note": "reached, all good" }
// DISSOLVE  (initiator only)
{ "action": "DISSOLVE", "sosId": "SOS901" }
// LOCATION  (live ping)
{ "action": "LOCATION", "sosId": "SOS901", "location": "19.0765,72.8781", "capturedAt": "2026-11-26T21:16:00Z" }
```

### Response — `data` = `SosActionData`

| Field | Type | Notes |
|---|---|---|
| `sosId` | string | |
| `action` | enum | echo of the action performed |
| `alarmStatus` | enum | Active / Inactive |

**Sample 200 response:**
```json
{ "data": { "sosId": "SOS901", "action": "CREATE", "alarmStatus": "Active" },
  "traceId": "dajkkl_12375", "status": "SUCCESS",
  "message": "SOS action completed successfully", "errors": null, "statusCode": 200 }
```

### Errors
`400` bad/missing `action`/`sosId`/`location` · `403` not responder / **not initiator (DISSOLVE)** · `404` SOS not found · `409` SOS already active / resolve-after-resolve · `502` FSC/alarm failed · `504`.

### API flow — raise, escalate, respond, dissolve

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE
    participant CBE as Channel BE
    participant FSC as FSC (trigger/sos)
    App->>App: client countdown (cancel window)
    App->>BEFE: POST /sos { action:CREATE, location }
    BEFE->>CBE: sosAction(CREATE, initiator)
    CBE->>FSC: trigger/sos/ CREATE (familyId, initiator, location)
    FSC-->>CBE: triggerId ; responders alerted first
    BEFE-->>App: 200 { sosId, alarmStatus:Active }
    Note over FSC: 2-min responder window
    alt no responder acknowledges in 2 min
      FSC->>FSC: escalatedToCircle = true (whole circle alerted)
    end
    App->>BEFE: POST /sos { action:ACKNOWLEDGE, sosId }
    CBE->>FSC: trigger/sos/ ACKNOWLEDGE (acknowledgedBy, ts)
    BEFE-->>App: 200 (responder.status = Responding)
    Note over App,FSC: Sent by mistake — INITIATOR ONLY
    App->>BEFE: POST /sos { action:DISSOLVE, sosId }
    CBE->>FSC: DELETE trigger/sos/cancel + POST alarm/sos/kill
    BEFE-->>App: 200 alarmStatus:Inactive  (403 if caller ≠ initiator)
```

---

## 5. Models

**SosInfo** — §3 field table above.

**SosResponder**

| Field | Type | Notes |
|---|---|---|
| `msisdn` | string | |
| `displayName` | string | via UCM |
| `status` | enum | Alerted / Responding / Acknowledged |
| `acknowledgedAt` | date-time | |

**SosActionData** — §4 field table above.

---

## 6. Who sees what / rules

- **Responder model (Figma):** responders receive the SOS first; if none opens it within **2 min**, the whole circle is alerted (`escalatedToCircle=true`). Responder cards show `Alerted` → `Responding` → `Acknowledged`.
- **Dissolve is initiator-only** (US 17): a non-initiator `DISSOLVE` returns `403 SH-40301`.
- **Countdown client-side; auto-resolve 24 h.** Location falls back to Network LBS (`locationSource=LBS`) when GPS is absent.

---

## 7. Enumerations

| Enum | Values |
|---|---|
| `action` | CREATE, ACKNOWLEDGE, RESOLVE, DISSOLVE, LOCATION |
| `alarmStatus` | Active, Inactive |
| `acknowledgementStatus` | Acknowledged, UnAcknowledged |
| `resolutionStatus` | Resolved, UnResolved |
| `locationSource` | GPS, LBS, NONE |
| `networkStrength` | STRONG, MODERATE, WEAK, NONE |
| `ringerMode` | NORMAL, VIBRATE, SILENT |
| `responder.status` | Alerted, Responding, Acknowledged |
| `status` (envelope) | SUCCESS, FAILURE |

---

## 8. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial SOS API contract (Layer-1 format): GET /sos (active + `?sosId` detail), POST /sos (unified action); FSC v2.0 trigger/sos + alarm + Device Status + UCM mapping; `{data,…}` envelope; sample JSON + flow/fan-out diagrams; responder `Alerted`, 2-min escalation |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI), `befe-layer2-swagger.json` (Postman). Pairs with the BEFE Check-in API Contract and the Check-in & SOS HLD/LLD.*
