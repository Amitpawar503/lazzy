# Family Safety — BEFE Layer-2 Check-in & SOS: HLD & LLD

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-2 (Check-in & SOS), v1.4 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Date** 30 Nov 2026 |
| **Status** | For review. Downstream = FSC v2.0 (`/fsc`); device signals = Device Status API; names = UCM. |
| **Related** | BEFE Layer-1 contract (`/home`, `/members/{id}`, `/history`) |

**Sources:** Figma *06 Check-ins* (`1105:270566`), *07 SOS* (`1105:279341`) + SOS live-takeover screen; *Safety Circle PRD* US 15–23; **FSC v2.0 Swagger** (trigger/checkin, trigger/sos, alarm, device/status/fetch, history/fetch); *FSC↔BEFE API Requirements* B26–B38.

> Diagrams are Mermaid. In Confluence, paste each block into a Mermaid Diagram macro (or type `/mermaid`).

---

## 1. Overview

Layer-2 drives the two **action** journeys on top of the Layer-1 read screens. BEFE exposes **two resources, each GET + POST**; the GET merges list & detail, the POST is one unified action switched by an `action` enum. Channel BE orchestrates FSC + Device Status + UCM and composes one DTO per screen.

| Endpoint | Method | Purpose |
|---|---|---|
| `/checkins` | GET | hub list; `?checkinId` → one check-in detail |
| `/checkins` | POST | action `CREATE \| RESPONSE \| DISMISS \| PAUSE \| RESUME` |
| `/sos` | GET | active SOS; `?sosId` → one SOS live detail |
| `/sos` | POST | action `CREATE \| ACKNOWLEDGE \| RESOLVE \| DISSOLVE \| LOCATION` |

### Where Layer-2 sits

```mermaid
flowchart TB
    subgraph APP[App / PageSpace]
      A1[Check-ins hub]
      A2[Member check-in / I'm fine / I need help]
      A3[SOS countdown & live takeover map]
      A4[Responder: I'm responding]
    end
    subgraph BEFE[BEFE / Guardian  /befe/fsc/v1]
      E1[GET/POST /checkins]
      E2[GET/POST /sos]
    end
    subgraph CBE[Channel BE — Family Safety Orchestrator]
      AGG[Aggregate + compose + role-scope]
    end
    subgraph DOWN[Downstream]
      FSC[(FSC v2.0  /fsc<br/>trigger/checkin, trigger/sos,<br/>alarm, status/check)]
      DS[(Device Status<br/>device/status/fetch)]
      UCM[(UCM<br/>names / relationship)]
      HIST[(History<br/>history/fetch)]
      NET[(Network LBS<br/>SOS location fallback)]
    end
    A1 --> E1
    A2 --> E1
    A3 --> E2
    A4 --> E2
    E1 --> AGG
    E2 --> AGG
    AGG --> FSC
    AGG --> DS
    AGG --> UCM
    AGG --> HIST
    FSC -. SOS location fallback .-> NET
```

---

## 2. Data sources & enrichment — what each contributes

**The FSC trigger APIs are the system of record for check-in/SOS state. BEFE must enrich them** with device signals (battery/network/ringer/reachability), display names, and — for the "recent" tab and SOS history — the history feed. This is the answer to "is any other data needed from History / UCM / Device Status":

| Source | FSC API | Contributes to | Needed because |
|---|---|---|---|
| **FSC trigger** | `trigger/checkin/status/check`, `trigger/sos/status/check` | state, schedule, responses, responders, ack/resolution, location, timestamps | system of record |
| **Device Status** | `device/status/fetch` | **SOS live view:** `batteryPercent`, `networkStrength`, `ringerMode`; **check-in CREATE:** target reachability → `deliveryHint` | FSC SOS status has no battery/signal/ringer; the live-takeover card shows **76% + bars + bell**. Check-in "unreachable at send → defer IVR, tell sender" needs reachability |
| **UCM** | (profile / titles) | `targetDisplayName`, `initiatorDisplayName`, responder `displayName`, relationship | FSC returns MSISDNs only; cards show "Mom"/"Dad" |
| **History** | `history/fetch` (`eventType=CHECK_IN`/`SOS`) | `/checkins?scope=recent` (closed/past), SOS history tab, alert correlation | status/check returns live per-trigger; closed history & the alerts timeline live in the history feed |
| **Network LBS** | (via FSC on SOS) | `location` when GPS absent (`locationSource=LBS`) | PRD: if phone can't send GPS, Network falls back to LBS during SOS |

**Compose rule:** FSC call is primary; Device Status/UCM are **enrichment** — if they fail or are slow the screen still renders (battery/signal null, name falls back to masked MSISDN), it does **not** fail the whole response. Only losing the FSC state call is a 502.

---

## 3. Conventions & envelope

- **Headers:** `Authorization: Bearer <token>` (caller MSISDN + role derived), `Accept: application/json`, `X-Request-Id` → `traceId`.
- **Envelope (same as Layer-1):** `{ data, traceId, status, message, errors, statusCode }`. Success: `data`=payload, `status="SUCCESS"`, `errors=null`, `statusCode=200`. Error: `data=null`, `status="FAILURE"`, `errors=[{code,message,field}]`.
- **Unified POST:** one body with `action` + conditional fields `[ACTION]`. `checkinId`/`sosId` (= FSC `triggerId`) required for every action except `CREATE`.
- **Field naming:** people → `…DisplayName`; numbers → `…Msisdn`; timestamps → `…At`; reply → `responseText`; battery → `batteryPercent`.

---

## 4. Check-in (Figma 06, PRD US 20–23)

### 4.1 Screens → data
Check-ins hub (open + recent); check in on one/everyone; schedules + pause while travelling; replies app/SMS/IVR + "I need help"; close/dismiss; already-answered; daily limit; phone-off. Member card shows *"Check-ins · Replied 'I've reached' at 8:03 am"*.

### 4.2 Downstream calls

| BEFE op | System | Call | Contributes / if-fails |
|---|---|---|---|
| `POST /checkins` CREATE | FSC | `POST /trigger/checkin/` `CREATE` (per target) | creates trigger |
| | Device Status | `device/status/fetch?msisdn` | `deliveryHint`; unreachable → defer IVR, tell sender |
| `POST /checkins` RESPONSE/DISMISS/PAUSE/RESUME | FSC | `POST /trigger/checkin/` same enum | state transition |
| `GET /checkins` (list) | FSC | `GET /trigger/checkin/status/check?familyId` | `checkins[]`; 502 if it fails |
| | UCM | names batch | `targetDisplayName`; falls back to masked MSISDN |
| | History | `history/fetch?eventType=CHECK_IN` | `scope=recent` closed check-ins |
| `GET /checkins?checkinId` | FSC | `…status/check?triggerId` | single `CheckinInfo` incl. `responses[]` |

### 4.3 API flow — create & respond

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE / Guardian
    participant CBE as Channel BE
    participant UCM
    participant DS as Device Status
    participant FSC as FSC (trigger/checkin)
    App->>BEFE: POST /checkins { action:CREATE, targetMsisdns[], schedule }
    BEFE->>CBE: checkinAction(CREATE, caller)
    CBE->>UCM: verify caller ∈ circle (+ titles)
    loop per target
      CBE->>DS: device/status/fetch(msisdn)
      CBE->>FSC: POST /trigger/checkin/ CREATE (familyId, initiator, target, schedule)
      FSC-->>CBE: ResponseGenericPojo (triggerId)
    end
    CBE-->>BEFE: { checkinId, action:CREATE, status:Active, deliveryHint }
    BEFE-->>App: 200 { data, status:SUCCESS }
    Note over App,FSC: Later — target replies
    App->>BEFE: POST /checkins { action:RESPONSE, checkinId, responseAction:OKAY|NEED_HELP }
    BEFE->>CBE: checkinAction(RESPONSE)
    CBE->>FSC: POST /trigger/checkin/ RESPONSE (triggerId, checkinResponse, checkinTime)
    alt responseAction = NEED_HELP
      FSC-->>CBE: flag escalation to responders
    end
    CBE-->>BEFE: { checkinId, action:RESPONSE, status }
    BEFE-->>App: 200
```

### 4.4 Fan-out — GET /checkins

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

### 4.5 LLD — contract

**`CheckinInfo`** (list row & detail): `checkinId`, `familyId`, `initiatorMsisdn`, `targetMsisdn`, `targetDisplayName`, `status`(Active/Dismissed/Paused), `message`, `scheduleType`(OneTime/Periodic), `scheduleTime`, `scheduleDays[]`, `startDate`, `endDate`, `latestResponse{responseText,responseStatus,respondedAt}`, `requestedAt`, `escalationStage`(AWAITING/REMINDED/IVR/RESPONDED/NEED_HELP/EXPIRED), `needsHelp`, `responses[]{responseText,responseStatus,expectedAt,respondedAt}` (detail view).

**`CheckinActionRequest`:** `action`(req); `checkinId`(all but CREATE); `targetMsisdns[]`,`message`,`scheduleType`,`scheduleTime`,`scheduleDays[]`,`startDate`,`endDate` [CREATE]; `responseAction`(OKAY/NEED_HELP),`responseText`,`respondedAt` [RESPONSE].
**`CheckinActionData`** (response): `{ checkinId, action, status, deliveryHint(DELIVERED/TARGET_UNREACHABLE/NA) }`.

PRD rules: one open check-in per target; ≤3 received/day; IVR at 15 min; expire 24 h; unreachable-at-send → `deliveryHint=TARGET_UNREACHABLE`, defer IVR.

---

## 5. SOS (Figma 07, PRD US 15–17)

### 5.1 Screens → data
First-time educate; countdown cancel/send; **live takeover with map**; responders "I'm responding" + multi-responder; mistake/dissolve; silent phone; no internet → 112; history + Live Activity. The live card shows **location (map), `batteryPercent` 76%, signal bars, ringer bell, "SOS from Dad · 1 min ago", responder "Mom · Alerted", Get directions, Call Dad**.

### 5.2 Downstream calls

| BEFE op | System | Call | Contributes / rule |
|---|---|---|---|
| `POST /sos` CREATE | FSC | `POST /trigger/sos/` `CREATE` (familyId, initiator, location) | raises SOS; responders alerted first |
| `POST /sos` ACKNOWLEDGE | FSC | `POST /trigger/sos/` `ACKNOWLEDGE` | responder "I'm responding" |
| `POST /sos` RESOLVE | FSC | `POST /trigger/sos/` `RESOLVE` | close |
| `POST /sos` DISSOLVE | FSC | `DELETE /trigger/sos/cancel` + `POST /alarm/sos/kill` | **initiator only** |
| `POST /sos` LOCATION | FSC | `trigger/sos/` update *(GAP B38)* | live ping |
| `GET /sos` (active / `?sosId`) | FSC | `GET /trigger/sos/status/check` | `SosInfo[]`; 502 if it fails |
| | Device Status | `device/status/fetch?msisdn=initiator` | `batteryPercent`, `networkStrength`, `ringerMode` (live card) |
| | UCM | names | `initiatorDisplayName`, responder `displayName` |

### 5.3 API flow — raise, escalate, live view

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE
    participant CBE as Channel BE
    participant FSC as FSC (trigger/sos)
    participant DS as Device Status
    participant UCM
    App->>App: client countdown (cancel window)
    App->>BEFE: POST /sos { action:CREATE, location }
    BEFE->>CBE: sosAction(CREATE, initiator)
    CBE->>FSC: POST /trigger/sos/ CREATE (familyId, initiator, location)
    FSC-->>CBE: triggerId - responders alerted first
    CBE-->>BEFE: { sosId, action:CREATE, alarmStatus:Active }
    BEFE-->>App: 200
    Note over FSC: 2-min responder window (Figma 03)
    alt no responder acknowledges in 2 min
      FSC->>FSC: escalatedToCircle = true (whole circle alerted)
    end
    Note over App,UCM: Live takeover poll
    App->>BEFE: GET /sos?sosId=SOS901
    BEFE->>CBE: getSos(sosId)
    par enrich
      CBE->>FSC: sos status/check(triggerId)
      CBE->>DS: device/status/fetch(initiator)
      CBE->>UCM: names(initiator, responders)
    end
    CBE-->>BEFE: SosInfo { location, batteryPercent, networkStrength, ringerMode, responders[], escalatedToCircle }
    BEFE-->>App: 200
```

### 5.4 Sequence — responder acknowledge & dissolve

```mermaid
sequenceDiagram
    autonumber
    participant App as Responder app
    participant BEFE
    participant FSC
    App->>BEFE: POST /sos { action:ACKNOWLEDGE, sosId }
    BEFE->>FSC: POST /trigger/sos/ ACKNOWLEDGE (triggerId, acknowledgedBy, ts)
    FSC-->>BEFE: ok - responder.status = Responding
    BEFE-->>App: 200
    Note over App,FSC: Sent by mistake — INITIATOR ONLY
    App->>BEFE: POST /sos { action:DISSOLVE, sosId }
    BEFE->>FSC: DELETE /trigger/sos/cancel (triggerId, initiator)
    BEFE->>FSC: POST /alarm/sos/kill (sosAlarmId, Kill)
    FSC-->>BEFE: alarmStatus = Inactive
    BEFE-->>App: 200 (403 if caller ≠ initiator)
```

### 5.5 Fan-out — GET /sos live

```mermaid
flowchart LR
    G[GET /sos familyId ?sosId] --> AGG[Aggregator  budget ~1.5s]
    AGG --> F[FSC sos status/check]
    AGG --> D[Device status/fetch]
    AGG --> U[UCM names]
    F --> C[Compose SosInfo]
    D --> C
    U --> C
    C --> POL[Visibility: responder-only fields]
    POL --> R[SosListApiResponse]
```

### 5.6 LLD — contract

**`SosInfo`:** `sosId`, `familyId`, `initiatorMsisdn`, `initiatorDisplayName`, `alarmStatus`(Active/Inactive), `acknowledgementStatus`(Acknowledged/UnAcknowledged), `resolutionStatus`(Resolved/UnResolved), `location`, `locationSource`(GPS/LBS/NONE), `batteryPercent`, `networkStrength`(STRONG/MODERATE/WEAK/NONE), `ringerMode`(NORMAL/VIBRATE/SILENT), `startedAt`, `escalatedToCircle`, `responders[]{msisdn,displayName,status(Alerted/Responding/Acknowledged),acknowledgedAt}`, `resolvedByMsisdn`, `resolvedAt`.

**`SosActionRequest`:** `action`(req); `sosId`(all but CREATE); `location` [CREATE,LOCATION]; `capturedAt` [LOCATION]; `note` [CREATE,ACKNOWLEDGE,RESOLVE]. Actor MSISDN from token.
**`SosActionData`** (response): `{ sosId, action, alarmStatus }`.

Rules: countdown client-side; responders alerted first, whole circle after 2 min (`escalatedToCircle`); only initiator dissolves; auto-resolve 24 h.

---

## 6. Error handling (both journeys)

| `code` | `statusCode` | When |
|---|---|---|
| `SH-40001` | 400 | missing/invalid param or `action` (bad enum, missing `checkinId`/`sosId` on non-CREATE, missing `location`) |
| `SH-40101` | 401 | missing/invalid token |
| `SH-40301` | 403 | not a member / not responder / **not initiator (DISSOLVE)** |
| `SH-40401` | 404 | circle / member / check-in / SOS not found |
| `SH-40901` | 409 | stateful conflict — already responded, SOS already active, resolve-after-resolve |
| `SH-42901` | 429 | per-MSISDN rate limit |
| `SH-50000` | 500 | unexpected |
| `SH-50302` | 502 | FSC state call failed (enrichment failures do **not** 502 — they null out) |
| `SH-50401` | 504 | downstream timeout |

```mermaid
flowchart TD
    R[Action / read] --> V{valid + authorized?}
    V -- no --> E4[400 / 401 / 403]
    V -- yes --> S{state allows action?}
    S -- no --> E9[409 SH-40901]
    S -- yes --> FSCc{FSC state call ok?}
    FSCc -- timeout --> T[504]
    FSCc -- fail --> B[502]
    FSCc -- ok --> ENR{enrichment ok?}
    ENR -- partial --> OKp[200 - null battery/signal/name]
    ENR -- ok --> OK[200 SUCCESS]
```

---

## 7. Non-functional

- **Countdown client-side** — `POST /sos CREATE` only after cancel window lapses; BEFE never runs the timer.
- **Degrade, don't fail** — Device Status/UCM are enrichment; on failure the screen renders with nulls, not a 5xx.
- **Latency budget** — SOS live `GET /sos` fans out FSC + Device Status + UCM in parallel, ~1.5 s target; poll/refresh drives the live card.
- **Role scoping** — `NEED_HELP` check-ins and SOS escalation respect the responder/role matrix; role re-derived from token.
- **Idempotency** — RESPONSE/ACKNOWLEDGE/RESOLVE/DISSOLVE idempotent per actor+state; invalid transition → `409`.
- **Tracing** — `X-Request-Id` propagated App → BEFE → Channel BE → FSC/Device/UCM; returned as `traceId`.

---

## 8. Change log

| Date | Version | Change |
|---|---|---|
| 30 Nov 2026 | 1.0 | Initial HLD & LLD for Check-in & SOS: flow, sequence, block diagrams; FSC v2.0 mapping; **Device Status + UCM + History enrichment** (battery/signal/ringer on SOS live, `deliveryHint`, names, recent tab); responder `Alerted` state; complete `{data,…}` contract (swagger v1.4) |

---

*Attachments: `befe-layer2-swagger.html` (Swagger UI), `befe-layer2-swagger.json` (Postman), `BEFE-Layer2-Confluence` (API contract). Pairs with BEFE Layer-1.*
