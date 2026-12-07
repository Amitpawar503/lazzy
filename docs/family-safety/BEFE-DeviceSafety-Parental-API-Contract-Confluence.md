> **SUPERSEDED — Layer-3 v1.0.** Replaced by `BEFE-Protection-API-Contract-Confluence.md` and `BEFE-Protection-HLD-LLD.md` (Layer-3 **v2.0**, 6 operations). Kept for history only; do not build from this page.

# Family Safety — BEFE Device Safety & Parental Control API Contract (App → Channel BE → Whalebone)

Diagrams on this page are Mermaid. Paste each block into a Mermaid Diagram macro (or type `/mermaid`) when you create the page.

| | |
|---|---|
| **Swagger** | Family Safety — BEFE Layer-3 (Device Safety & Parental Control), v1.0 |
| **Base URL** | `https://guardian.airtel.com/befe/fsc/v1` |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 4 Dec 2026 |
| **Status** | For review. Downstream = Whalebone Device Management + Events / URL events / Content APIs + UCM. |
| **Related page** | BEFE Layer-1 API Contract · BEFE Check-in API Contract · BEFE SOS API Contract · Device Safety & Parental HLD/LLD |

Downstream references:
- **Device Management API** — `https://retail.apac-01.whalebone.io/3`, Swagger: <https://apidocs.whalebone.io/devicemanagement/>
- **Events / URL events / Content API** — `https://api.apac-01.whalebone.io/whalebone/2`, auth headers `Wb-Access-Key` + `Wb-Secret-Key`
- **Summary API** (in development) — `GET /management/subscriptions/{familyId}/devices/protection-status`

---

## 1. Overview

This is **Layer-3** of the BEFE surface. Layer-1 is the aggregate reads (`/home`, `/members/{membershipId}`, `/history`); Layer-2 is Check-in & SOS; Layer-3 is the **Device Safety / Parental Control / Ad Blocking** journeys, whose system of record is **Whalebone**, not FSC.

| Endpoint | Method | Screen / flow | Whalebone calls |
|---|---|---|---|
| `GET /protection` | GET | Family view page; one member's protection detail | 1 (Summary API) or 1+3n (fallback) |
| `POST /protection/services` | POST | Device safety / Parental / Ad-blocking toggle, admin **or** member | 2–4 |
| `GET` `POST /protection/filter` | GET·POST | Content filtering + threat types detail | 1 · 2 |
| `GET` `POST /protection/apps` | GET·POST | App blocking detail | 1 · 2 |
| `GET` `POST /protection/schedule` | GET·POST | Content filter schedule screen | 1 · 1 |
| `GET` `POST /protection/lists` | GET·POST | Allow list / deny list (family level, admin only) | 2 · 2 |
| `GET /protection/activity` | GET | Feature details: threats blocked, scam links, content, ads | 1–2 |
| `POST /protection/pairing` | POST | App pairing (token issue / revoke) | 1 |

### Why a new layer rather than extending Layer-1/Layer-2

| Decision | Where it landed | Reason |
|---|---|---|
| Family **view page** service/feature status | **Stays in Layer-1** `/home` + `/members/{membershipId}` (their existing `deviceSafety` / `parentalControl` blocks are now fed by the Summary API), **and** is available standalone as `GET /protection` | The page already makes one Layer-1 call; adding a second call for status would be a regression. `GET /protection` exists for the dedicated protection screens and for a status-only refresh. |
| Toggles, filter, apps, schedule, allow/deny, activity, pairing | **New Layer-3** | New resource family, new system of record (Whalebone), write-heavy, none of it fits a Check-in/SOS or an aggregate read. Folding it into Layer-1 would make the home payload a write surface. |
| Provisioning (create subscription / create device) | **No endpoint** — folded into `POST /protection/services` | Whalebone creates nothing at pack purchase. Provisioning is a side effect of the first ENABLE, so the app never sees it. |
| Member removal / family unsubscribe | **Layer-1 / billing flows**, not Layer-3 | They are membership lifecycle, not a protection setting. Layer-3 only documents the Whalebone calls they must make (§12). |

### Where Device Safety & Parental Control sits

```mermaid
flowchart TB
    subgraph APP[App / PageSpace]
      V1[Family view page]
      V2[Device safety toggle]
      V3[Parental control toggle]
      V4[Content filter · apps · schedule]
      V5[Allow / deny list]
      V6[Feature details: blocked lists]
    end
    subgraph BEFE[BEFE / Guardian  /befe/fsc/v1]
      G1[GET /protection]
      G2[POST /protection/services]
      G3[GET·POST /protection/filter · /apps · /schedule]
      G4[GET·POST /protection/lists]
      G5[GET /protection/activity]
    end
    subgraph CBE[Channel BE — orchestrator]
      AGG[authorise · ensure · read-modify-write · normalise]
    end
    WBM[(Whalebone Device Mgmt<br/>subscriptions · devices · tags<br/>filter · applications · scheduled-filter)]
    WBE[(Whalebone Events / Content<br/>events · urlevents · content)]
    UCM[(UCM<br/>names · may-manage check)]
    V1 --> G1
    V2 --> G2
    V3 --> G2
    V4 --> G3
    V5 --> G4
    V6 --> G5
    G1 --> AGG
    G2 --> AGG
    G3 --> AGG
    G4 --> AGG
    G5 --> AGG
    AGG --> WBM
    AGG --> WBE
    AGG --> UCM
```

### End-to-end flow (tiers: App → BEFE → Channel BE → Whalebone/UCM)

```mermaid
flowchart TB
    subgraph T1[App tier]
      APP[Thanks App]
    end
    subgraph T2[BEFE / Guardian — Layer-3 gateway]
      BE[/protection · services · filter · apps<br/>schedule · lists · activity · pairing/]
    end
    subgraph T3[Channel BE — Family Safety orchestrator]
      OR[auth · UCM may-manage · ensure sub+device<br/>read-modify-write · enum normalise · compose]
    end
    subgraph T4[Downstream systems]
      WBM[Whalebone Device Mgmt<br/>retail.apac-01.whalebone.io/3]
      WBE[Whalebone Events / Content<br/>api.apac-01.whalebone.io/whalebone/2]
      UCM[UCM<br/>names · may-manage]
      FSC[FSC / Network  /fsc<br/>NOT used for device-safety / parental]
    end
    APP -->|HTTPS Bearer token| BE
    BE -->|forward + caller from token| OR
    OR --> UCM
    OR --> WBM
    OR --> WBE
    OR -. not called .- FSC
    WBM -->|tags · filter · apps · schedule| OR
    WBE -->|blocked events · counts| OR
    UCM -->|names · authorisation| OR
    OR -->|ProtectionStatusData / ServiceToggleData / ...| BE
    BE -->|200 - data, status:SUCCESS| APP
```

> Mirror of the Check-in/SOS diagrams: there, **Whalebone is marked "not called"**; here, **FSC is marked "not called"**. The two downstream domains do not overlap — FSC owns circle/check-in/SOS, Whalebone owns device-safety/parental/ad-blocking.

### End-to-end sequence (toggle a member's services — the hardest path)

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE / Guardian
    participant CBE as Channel BE
    participant UCM
    participant WB as Whalebone Device Mgmt
    App->>BEFE: POST /protection/services { membershipId, services:[DEVICE_SAFETY,PARENTAL_CONTROL], action:DISABLE }
    BEFE->>CBE: forward (caller MSISDN + role from token)
    CBE->>UCM: may caller manage this member?
    UCM-->>CBE: allowed (+ display name)
    CBE->>WB: GET /management/subscriptions/{familyId}
    alt family missing (404)
        CBE->>WB: POST /management/subscriptions { subscription_id }
        WB-->>CBE: created (family only, no devices)
    else found
        WB-->>CBE: subscription
    end
    CBE->>WB: GET /management/devices/{msisdn}
    alt device missing (404)
        Note over CBE,WB: ENABLE -> POST /management/devices { device_id, subscription_id, tags } · DISABLE -> no-op success
    else device exists
        WB-->>CBE: tags + name + friendly_name
        CBE->>WB: PUT /management/devices/{msisdn} (ALL fields, tags minus the removed services)
        WB-->>CBE: updated
    end
    CBE->>CBE: normalise enums · build warnings (deleted schedules) · compute activeServices
    CBE-->>BEFE: ServiceToggleData { results[], activeServices, billable, warnings }
    BEFE-->>App: 200 { data, status:SUCCESS, traceId }
```

---

## 2. Conventions

### Request headers

| Header | Required | Purpose |
|---|---|---|
| `Authorization: Bearer <token>` | Yes | Guardian auth. Caller MSISDN + role derived from the token. |
| `Accept: application/json` | Yes | |
| `X-Request-Id` | No | Client correlation id. Echoed back as `traceId`, and passed to every downstream. |

`familyId` is **never** an app-supplied parameter — Channel BE resolves it from the caller's token via UCM. The app addresses members by `membershipId`, never by raw MSISDN.

### Success envelope
Identical to Layer-1 / Layer-2.

| Field | Type | Notes |
|---|---|---|
| `data` | object | the payload |
| `traceId` | string | correlation id, passed to every downstream |
| `status` | string | `SUCCESS` on 2xx |
| `message` | string | e.g. "Services updated successfully" |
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

### Error codes

| HTTP | Code | Meaning |
|---|---|---|
| 400 | `SH-40001` | missing/invalid param, bad enum, non-whole-hour schedule slot, unknown `appId` |
| 400 | `SH-40002` | `membershipId` sent to `/protection/lists` — allow/deny lists are family-level only |
| 401 | `SH-40101` | missing or invalid token |
| 403 | `SH-40301` | caller may not manage this member (UCM check failed), or not an admin for a family-level write |
| 404 | `SH-40401` | circle / member not found |
| 404 | `SH-40402` | **device not provisioned at Whalebone** — no service has ever been enabled for this member |
| 409 | `SH-40901` | service already in the requested state (also returned as `changed:false` on the toggle rather than an error) |
| 409 | `SH-40902` | **family device limit reached** at Whalebone (`TOO_MANY_RECORDS`) |
| 429 | `SH-42901` | per-MSISDN rate limit — retry after backoff |
| 500 | `SH-50000` | unexpected error |
| 502 | `SH-50303` | **Whalebone call failed** (distinct from `SH-50302` = FSC failed) |
| 504 | `SH-50401` | downstream timed out |

**Example error body:**
```json
{ "data": null, "traceId": "b70f89b1", "status": "FAILURE",
  "message": "membershipId is not supported - allow/deny lists are family-level only",
  "errors": [ { "code": "SH-40002", "message": "membershipId is not supported - allow/deny lists are family-level only", "field": "membershipId" } ],
  "statusCode": 400 }
```

---

## 3. What BEFE absorbs (read this before implementing)

Four properties of the Whalebone API would leak into every app screen if BEFE passed them through. BEFE owns all four.

| # | Whalebone behaviour | What BEFE does | If BEFE did not |
|---|---|---|---|
| 1 | **Nothing is created at pack purchase.** The family does not exist; devices do not exist. | First `ENABLE` runs ensure-subscription (`GET` sub → 404 → `POST` sub) then ensure-device (`GET` device → 404 → `POST` device **with** the tag). | Every toggle screen would need to implement a 3-step provisioning dance and handle 404 as "normal". |
| 2 | **Every PUT is a full replacement.** An omitted `tags`, `name`, `friendly_name`, threat type, content type, or app is **silently cleared**. | BEFE always does **read-modify-write**: read the current object, apply only the delta in the request, write the whole object back. | Turning on ad-blocking would switch off device-safety. Blocking one app would unblock every other. This is the single biggest footgun in the API. |
| 3 | **No authorisation of the actor.** Whalebone will happily change any device in the subscription. | For a member target, BEFE verifies in **Airtel UCM** that the caller may manage that member **before** any Whalebone call. Own-device toggles skip the check. | Any family member could disable another member's protection. |
| 4 | **kebab-case, open-ended enums** (`device-safety`, `not-configured`, new content types added without notice). | BEFE exposes `UPPER_SNAKE` and maps unknown downstream values to `UNKNOWN` instead of failing. | A new Whalebone content type would break the app's parser. |

### Billing — `disable all` ≠ `remove member`

A Whalebone device becomes **billable the moment it is created**, with or without tags; the device's `billable` field (`GET /management/devices/{MSISDN}`) is the source of truth. Consequences the product team must agree on:

- Disabling every service leaves `tags: []`. The device stays provisioned and **stays billable**. `POST /protection/services` returns `billable:true` so the UI can be honest about it.
- Only **removing the member** (`DELETE /management/devices/{MSISDN}`) stops billing for that device.
- The **family itself is not billed** — only devices are.

### Settings are not restored on re-enable

Whalebone deletes settings when a service is switched off and does **not** restore them when it is switched back on. BEFE surfaces this in the toggle response's `warnings[]` so the app can warn before the tap:

| Service removed | What Whalebone clears |
|---|---|
| `device-safety` | threat types no longer blocked |
| `parental-control` | **schedule deleted**; content types other than `advertisement` no longer blocked; apps no longer blocked |
| `ad-blocking` | `advertisement` no longer blocked |

---

## 4. GET /protection — family view page & member detail

One call for the view page. Omit `membershipId` for the whole family; pass it for one member.

### Downstream calls

| Mode | Whalebone | `statusSource` |
|---|---|---|
| **Preferred** | `GET /management/subscriptions/{familyId}/devices/protection-status` (Summary API — one call per family, returns services → features → status) | `SUMMARY_API` |
| **Fallback** (Summary API in development) | `GET /management/subscriptions/{familyId}/devices` → tags = which services are ON; then **per member** `GET …/filter`, `GET …/applications`, `GET …/scheduled-filter` → feature settings | `DERIVED_FROM_TAGS` |

> In fallback mode the real protection status **cannot be known** — there is no on-device signal — so every `FeatureStatus.status` is `UNKNOWN`. **The app must render `UNKNOWN` as "status unavailable", never as "off".** Names come from UCM as enrichment; if UCM degrades, `memberDisplayName` falls back to a masked MSISDN rather than failing the page.

### Request

| Param | In | Required | Notes |
|---|---|---|---|
| `membershipId` | query | No | Omit = all members (view page). Present = that member only. |
| `include` | query | No | Repeatable subset: `SERVICES` `FILTER` `APPS` `SCHEDULE`. Omit = fetch all. Use `SERVICES` alone for a cheap status refresh. |

### Response — `data` = `ProtectionStatusData`

| Field | Type | Notes |
|---|---|---|
| `familyId` | string | resolved by Channel BE |
| `statusSource` | enum | `SUMMARY_API` \| `DERIVED_FROM_TAGS` |
| `statusAsOf` | date-time | when the status was read |
| `members[]` | MemberProtectionStatus | one per member, or exactly one |
| `members[].membershipId` | string | |
| `members[].memberMsisdn` | string | |
| `members[].memberDisplayName` | string | UCM; masked MSISDN on degrade |
| `members[].role` | enum | `ADMIN` `SUB_ADMIN` `SPONSER` `MEMBER` |
| `members[].deviceProvisioned` | boolean | `false` = no Whalebone device yet (no service ever enabled) |
| `members[].billable` | boolean | Whalebone `billable`; true from creation, independent of tags |
| `members[].services[]` | ServiceStatus | `service`, `status` (`ENABLED`/`DISABLED`), `features[]` |
| `…services[].features[]` | FeatureStatus | `feature`, `status`, `inactivityReason` |

### Sample 200

```json
{
  "data": {
    "familyId": "FAM1024",
    "statusSource": "SUMMARY_API",
    "statusAsOf": "2026-12-04T09:12:00Z",
    "members": [
      {
        "membershipId": "MEM002", "memberMsisdn": "919812300002", "memberDisplayName": "Mom",
        "role": "MEMBER", "deviceProvisioned": true, "billable": true,
        "services": [
          { "service": "DEVICE_SAFETY", "status": "ENABLED", "features": [
            { "feature": "DANGEROUS_DOMAINS", "status": "ACTIVE", "inactivityReason": null },
            { "feature": "SCAM_LINKS", "status": "BLOCKED", "inactivityReason": "INSUFFICIENT_PERMISSIONS" } ] },
          { "service": "PARENTAL_CONTROL", "status": "ENABLED", "features": [
            { "feature": "CONTENT_FILTER", "status": "NOT_CONFIGURED", "inactivityReason": "CONTENT_FILTER_NOT_CONFIGURED" },
            { "feature": "APPLICATION_BLOCKING", "status": "NOT_CONFIGURED", "inactivityReason": "APP_FILTER_NOT_CONFIGURED" } ] },
          { "service": "AD_BLOCKING", "status": "DISABLED", "features": [
            { "feature": "AD_BLOCKING", "status": "DISABLED", "inactivityReason": "SERVICE_DISABLED" } ] }
        ]
      }
    ]
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Protection status fetched successfully", "errors": null, "statusCode": 200
}
```

### When is a feature `ACTIVE`? (Whalebone rules, passed through)

| Service | Feature | `ACTIVE` when |
|---|---|---|
| Device safety | `DANGEROUS_DOMAINS` | DNS protection enabled and running on the member's phone, **and** ≥1 threat type blocked |
| Device safety | `SCAM_LINKS` | URL inspection enabled **AND** DNS protection enabled and running, **and** ≥1 threat type blocked |
| Parental control | `CONTENT_FILTER` | DNS protection running, **and** ≥1 content type other than `advertisement` blocked |
| Parental control | `APPLICATION_BLOCKING` | DNS protection running, **and** ≥1 app blocked |
| Ad blocking | `AD_BLOCKING` | DNS protection running, **and** `advertisement` content type blocked |

> **Scam links works on two layers** — DNS protection blocks known scam/phishing domains, and URL inspection checks the full link opened. If **either** layer is off, `SCAM_LINKS` is not active.

### Feature status values

| Status | Meaning |
|---|---|
| `ACTIVE` | up and running; the device is protected by the feature |
| `BLOCKED` | enabled, but the device is not properly set up (permissions not granted, accessibility service not running, VPN not allowed) |
| `NOT_CONFIGURED` | enabled and the device is set up, but no filtration criteria / schedules / apps are configured, so nothing can be blocked |
| `DISABLED` | the whole service the feature belongs to is disabled |
| `UNKNOWN` | Summary API unavailable — render as "status unavailable", **not** as off |

---

## 5. POST /protection/services — unified service toggle

Covers all four toggle flows in one operation: device safety, parental control, ad blocking, and **device + parental together** (pass both in `services`). Works for the **admin's own device** and for **a member's device** — at Whalebone the admin is a device like every other member.

### Downstream sequence

1. **UCM** — may the caller manage `membershipId`? (skipped for own-device) → else `403 SH-40301`.
2. `GET /management/subscriptions/{familyId}` → `404` → `POST /management/subscriptions {"subscription_id":"{familyId}"}`.
3. `GET /management/devices/{msisdn}` →
   - `404` + `ENABLE` → `POST /management/devices {"device_id","subscription_id","tags":[…]}` — device created with the service on, **done**.
   - `404` + `DISABLE` → **no-op success** (nothing to switch off), not a 404.
4. Device exists → read `tags`, `name`, `friendly_name`; add/remove the service tags; `PUT /management/devices/{msisdn}` with **all** of them.

### Request body — `ServiceToggleRequest`

| Field | Type | Required | Notes |
|---|---|---|---|
| `membershipId` | string | No | Target member. **Omit to toggle the caller's own device.** |
| `services[]` | enum[] | Yes | ≥1 of `DEVICE_SAFETY` `PARENTAL_CONTROL` `AD_BLOCKING` |
| `action` | enum | Yes | `ENABLE` \| `DISABLE` |

**Sample requests**

```json
// member: disable device safety + parental in one tap
{ "membershipId": "MEM002", "services": ["DEVICE_SAFETY", "PARENTAL_CONTROL"], "action": "DISABLE" }

// admin, own device: turn on ad blocking (creates the device if this is the first service ever)
{ "services": ["AD_BLOCKING"], "action": "ENABLE" }
```

### Response — `data` = `ServiceToggleData`

| Field | Type | Notes |
|---|---|---|
| `membershipId` / `memberMsisdn` | string | target |
| `action` | enum | echo |
| `deviceProvisioned` | boolean | `true` after an ENABLE created the device |
| `billable` | boolean | **still true after disabling everything** — see §3 |
| `results[]` | ServiceToggleResult | `service`, `status`, `changed` (`false` = already in this state, no downstream write) |
| `activeServices[]` | enum[] | services still ON after the call (= remaining tags) |
| `warnings[]` | string[] | settings Whalebone deleted and will not restore |

### Sample 200

```json
{
  "data": {
    "membershipId": "MEM002", "memberMsisdn": "919812300002", "action": "DISABLE",
    "deviceProvisioned": true, "billable": true,
    "results": [
      { "service": "DEVICE_SAFETY", "status": "DISABLED", "changed": true },
      { "service": "PARENTAL_CONTROL", "status": "DISABLED", "changed": true }
    ],
    "activeServices": ["AD_BLOCKING"],
    "warnings": ["Parental control schedules were deleted by Whalebone and are not restored on re-enable."]
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Services updated successfully", "errors": null, "statusCode": 200
}
```

### Errors
`400 SH-40001` · `401 SH-40101` · `403 SH-40301` (UCM says no) · `404 SH-40401` · `409 SH-40902` (family device limit, `TOO_MANY_RECORDS`) · `429` · `500` · `502 SH-50303` · `504`

### API flow

```mermaid
flowchart TB
    A[POST /protection/services] --> B{own device?}
    B -- no --> C[UCM: may caller manage member?]
    C -- no --> E403[403 SH-40301]
    C -- yes --> D
    B -- yes --> D[GET subscription familyId]
    D -- 404 --> D2[POST subscription] --> F
    D -- found --> F[GET device msisdn]
    F -- 404 and ENABLE --> G[POST device with tags] --> OK[200 provisioned + enabled]
    F -- 404 and DISABLE --> NOOP[200 no-op, changed:false]
    F -- found --> H[read tags + name + friendly_name]
    H --> I[PUT device: ALL fields, tags +/- services]
    I -- TOO_MANY_RECORDS --> E409[409 SH-40902]
    I -- ok --> J[normalise + warnings + activeServices] --> OK
```

---

## 6. GET · POST /protection/filter — content filtering & threat types

### Downstream

| Op | Whalebone |
|---|---|
| GET | `GET /management/devices/{msisdn}/filter` — complete `threats` + `contents` lists with blocked status |
| POST | `GET …/filter` **then** `PUT …/filter` with the complete lists |

> **Full replacement.** Any threat or content type left out of the Whalebone PUT becomes **not blocked** — including the device-safety threat types and `advertisement` (ad blocking). BEFE reads the current catalogue, applies only the entries in the request, and writes the whole merged catalogue back, so the app sends **only the delta** and cannot switch off a sibling feature.

### Request

GET: `membershipId` (query, **required**).
POST body — `FilterUpdateRequest`:

| Field | Type | Required | Notes |
|---|---|---|---|
| `membershipId` | string | Yes | |
| `threats[]` | ThreatSetting | No | `threatType` + `blocked`. Only the entries that change. |
| `contents[]` | ContentSetting | No | `contentType` + `blocked`. Only the entries that change. |

```json
{ "membershipId": "MEM002",
  "threats":  [ { "threatType": "CRYPTOMINING", "blocked": true } ],
  "contents": [ { "contentType": "GAMES", "blocked": true } ] }
```

### Response — `data` = `FilterData` (same shape for GET and POST; POST returns the resulting state)

```json
{
  "data": {
    "membershipId": "MEM002", "memberMsisdn": "919812300002",
    "threats": [
      { "threatType": "MALWARE", "blocked": true },
      { "threatType": "PHISHING", "blocked": true },
      { "threatType": "CRYPTOMINING", "blocked": false }
    ],
    "contents": [
      { "contentType": "PORN", "blocked": true },
      { "contentType": "GAMBLING", "blocked": true },
      { "contentType": "GAMES", "blocked": false },
      { "contentType": "ADVERTISEMENT", "blocked": true }
    ]
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Filter settings fetched successfully", "errors": null, "statusCode": 200
}
```

### Errors
`400 SH-40001` · `401` · `403 SH-40301` · `404 SH-40402` (device not provisioned — enable the service first) · `429` · `500` · `502 SH-50303` · `504`

---

## 7. GET · POST /protection/apps — app blocking

### Downstream

| Op | Whalebone |
|---|---|
| GET | `GET /management/devices/{msisdn}/applications` — whole catalogue with each app's blocked status |
| POST | `GET …/applications` **then** `PUT …/applications` with `{"applications":[ …every app that should be blocked… ]}` |

> Apps **not present** in the Whalebone PUT become unblocked, so BEFE reads the current blocked set, applies the delta, and sends the full resulting blocked list. `appId` must exist in the catalogue — unknown ids are rejected `400 SH-40001` with the id in `errors[].field`.

### Request / Response

GET: `membershipId` (query, required).
POST body — `AppsUpdateRequest`: `membershipId` + `applications[]` of `{appId, blocked}` (delta only).

```json
{ "membershipId": "MEM002", "applications": [ { "appId": "instagram", "blocked": true } ] }
```

Response `data` = `AppsData`:

```json
{
  "data": {
    "membershipId": "MEM002", "memberMsisdn": "919812300002",
    "applications": [
      { "appId": "tiktok",    "appDisplayName": "TikTok",    "blocked": true },
      { "appId": "instagram", "appDisplayName": "Instagram", "blocked": false },
      { "appId": "whatsapp",  "appDisplayName": "WhatsApp",  "blocked": false }
    ]
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Blocked applications fetched successfully", "errors": null, "statusCode": 200
}
```

---

## 8. GET · POST /protection/schedule — content filter schedule

### Downstream

| Op | Whalebone |
|---|---|
| GET | `GET /management/devices/{msisdn}/scheduled-filter` |
| POST | `PUT /management/devices/{msisdn}/scheduled-filter` with `{"contents":[{"content_type":"games","blocking_schedule":{"mon":[{"start":"20:00","end":"23:00"}]}}]}` |

**Rules**
- **Whole hours only.** `startTime`/`endTime` must match `HH:00`; anything else is `400 SH-40001`.
- A schedule only takes effect for a content type that is **switched on** in `/protection/filter`. BEFE does not fail the save — it returns the offending content types in `warnings[]`.
- Turning **Parental control off deletes the schedules** at Whalebone; they are not restored on re-enable.

### Request body — `ScheduleUpdateRequest`

```json
{ "membershipId": "MEM002",
  "schedules": [
    { "contentType": "GAMES",
      "blockingSchedule": [ { "day": "MON", "slots": [ { "startTime": "20:00", "endTime": "23:00" } ] } ] } ] }
```

BEFE maps `blockingSchedule[]` (day + slots) to Whalebone's `blocking_schedule` object keyed by lowercase day (`mon`, `tue`, …), and `startTime`/`endTime` to `start`/`end`.

### Response — `data` = `ScheduleData`

```json
{
  "data": {
    "membershipId": "MEM002", "memberMsisdn": "919812300002",
    "schedules": [
      { "contentType": "GAMES", "blockingSchedule": [
        { "day": "MON", "slots": [ { "startTime": "20:00", "endTime": "23:00" } ] },
        { "day": "TUE", "slots": [ { "startTime": "20:00", "endTime": "23:00" } ] } ] }
    ]
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Schedule fetched successfully", "errors": null, "statusCode": 200
}
```

---

## 9. GET · POST /protection/lists — allow list & deny list (family level)

> **This is the separate subscription-level API that was asked for.** Whalebone has **no per-device** allow/deny list. Both lists live on the **subscription (family)** and apply to **every device in the family**. Only an **admin** may read or write them. Passing `membershipId` is rejected with `400 SH-40002` rather than silently implying a per-device list.

### Downstream

| Op | Whalebone |
|---|---|
| GET | `GET /management/subscriptions/{familyId}/whitelist` (allow) **+** `GET /management/subscriptions/{familyId}/blacklist` (deny) — merged into one response |
| POST | `GET` the target list **then** `PUT /management/subscriptions/{familyId}/whitelist|blacklist` |

### Request body — `ListsUpdateRequest`

| Field | Type | Required | Notes |
|---|---|---|---|
| `listType` | enum | Yes | `ALLOW` \| `DENY` |
| `action` | enum | Yes | `ADD` \| `REMOVE` \| `REPLACE` |
| `domains[]` | string[] | Yes | ≥1. For `ADD`/`REMOVE` only the changing domains; `REPLACE` overwrites the whole list. |

`ADD` and `REMOVE` are read-modify-write, so the app never has to send the full list. `REPLACE` is the only destructive option. Domains already present on `ADD` (or absent on `REMOVE`) come back in `skippedDomains` instead of failing.

```json
{ "listType": "DENY", "action": "ADD", "domains": ["casino.example", "bet.example"] }
```

### Response

GET → `ListsData`:
```json
{ "data": { "familyId": "FAM1024",
    "allowList": [ { "domain": "school.edu",     "addedAt": "2026-11-20T10:00:00Z" } ],
    "denyList":  [ { "domain": "casino.example", "addedAt": "2026-11-22T18:30:00Z" } ] },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Allow and deny lists fetched successfully", "errors": null, "statusCode": 200 }
```

POST → `ListsActionData`:
```json
{ "data": { "familyId": "FAM1024", "listType": "DENY", "action": "ADD",
    "appliedDomains": ["casino.example", "bet.example"], "skippedDomains": [],
    "listSize": 3, "appliesTo": "ALL_FAMILY_DEVICES" },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Deny list updated successfully", "errors": null, "statusCode": 200 }
```

> **Open decision (carried from the Whalebone notes):** allow/deny lists are aligned with Surili, and whether the product uses them at all is still undecided. The contract is defined so the screen can be built either way; if the answer is "not used", this endpoint is simply not called.

---

## 10. GET /protection/activity — blocked threats, scam links, content & ads

One endpoint behind every "view details" screen. `category` selects the downstream.

| `category` | Feature screen | Whalebone |
|---|---|---|
| `THREATS` | Device safety — dangerous websites blocked | Events API `GET /events/search?device_id={msisdn}&days=N` (or `subscription_id={familyId}` for the family). Paging `scroll=true`. |
| `SCAM_LINKS` | Device safety — scam links blocked | URL events API `GET /urlevents/search?device_id={msisdn}&days=N`. Up to 90 days; `device_id` repeats for up to 50 members. |
| `CONTENT` | Content filtering — blocked history & counts | Content API `GET /content/search` + `GET /content/stats` |
| `ADS` | Ad blocking — blocked history & counts | the same Content API calls with `content_types=advertisement` |

### Request

| Param | In | Required | Notes |
|---|---|---|---|
| `category` | query | **Yes** | `THREATS` `SCAM_LINKS` `CONTENT` `ADS` |
| `membershipId` | query | No | Omit = whole family |
| `fromDate` / `toDate` | query | No | `yyyy-MM-dd`. Default last 30 days. **Max 90 days back** (downstream retention). |
| `contentTypes[]` | query | No | `[CONTENT]` only records matching ≥1 of these |
| `apps[]` | query | No | only records belonging to ≥1 of these apps |
| `countsOnly` | query | No | `true` → `counts` only, `events` omitted (dashboard tiles) |
| `limit` | query | No | 1–500, default 50 |
| `cursor` | query | No | opaque next-page cursor from `nextCursor` (maps to downstream `scroll_token`, **valid ~60s**) |

### Response — `data` = `ActivityData`

| Field | Type | Notes |
|---|---|---|
| `category` | enum | echo |
| `available` | boolean | `false` = category not live yet |
| `unavailableReason` | enum | `CONTENT_API_NOT_RELEASED` \| `RETENTION_EXCEEDED` \| `NONE` |
| `fromDate` / `toDate` | date | resolved window |
| `counts.total` | int | records counted |
| `counts.byContentType[]` | {contentType,count} | highest first |
| `counts.byApp[]` | {appId,count} | highest first |
| `events[]` | ActivityEvent | omitted when `countsOnly=true` |
| `nextCursor` | string | empty/null = last page |

`ActivityEvent`: `occurredAt`, `memberMsisdn`, `domain`, `contentTypes[]`, `apps[]`, `action` (`BLOCK` = blocked, `ALLOW` = a blocked domain was let through), `blockedBy[]` (`CONTENT_TYPE` \| `APP` \| `DENY_LIST`), `threat` (also blocked as a security threat).

> **Counting rule:** a record is counted once in `total`, and once under **each** of its content types and apps — so the per-type counts can add up to more than `total`. Ad blocking = content type `ADVERTISEMENT`; content filtering = the other types.

> **Availability:** the Content API (`CONTENT`, `ADS`) is live **from Fri 18 Dec 2026**. Until then BEFE returns `200` with `available:false`, `unavailableReason:CONTENT_API_NOT_RELEASED`, so the screen shows "coming soon" rather than an error. `THREATS` and `SCAM_LINKS` are available now.

### Sample 200

```json
{
  "data": {
    "familyId": "FAM1024", "membershipId": "MEM002", "category": "CONTENT",
    "available": true, "fromDate": "2026-11-04", "toDate": "2026-12-04",
    "counts": { "total": 42,
      "byContentType": [ { "contentType": "ADVERTISEMENT", "count": 30 }, { "contentType": "GAMBLING", "count": 12 } ],
      "byApp": [ { "appId": "tiktok", "count": 5 } ] },
    "events": [
      { "occurredAt": "2026-12-01T12:00:00Z", "memberMsisdn": "919812300002", "domain": "casino.example",
        "contentTypes": ["GAMBLING"], "apps": [], "action": "BLOCK", "blockedBy": ["CONTENT_TYPE"], "threat": false },
      { "occurredAt": "2026-12-01T12:05:00Z", "memberMsisdn": "919812300002", "domain": "ads.example",
        "contentTypes": ["ADVERTISEMENT"], "apps": [], "action": "BLOCK", "blockedBy": ["CONTENT_TYPE"], "threat": false }
    ],
    "nextCursor": "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9"
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Blocked activity fetched successfully", "errors": null, "statusCode": 200
}
```

---

## 11. POST /protection/pairing — app pairing token

### Downstream
`POST /management/devices/{msisdn}/pair-app` → `pairing_response.token`, or `POST /management/devices/{msisdn}/unpair-app`.

**Security — the reason this endpoint exists:** the Whalebone **API key must never reach the handset**. BEFE calls Whalebone server-side and returns only the **single-use** pairing token to the app. A second `PAIR` issues a new token and invalidates the previous one.

### Request / Response

```json
// request
{ "membershipId": "MEM002", "action": "PAIR" }

// response data
{ "membershipId": "MEM002", "action": "PAIR",
  "pairingToken": "wb_pair_9f2c…single-use",
  "expiresAt": "2026-12-04T09:27:00Z", "singleUse": true }
```

`action: UNPAIR` removes the app pairing at Whalebone and returns `pairingToken: null`.

---

## 12. Lifecycle calls that are NOT Layer-3 endpoints

These are membership/billing lifecycle, owned by the Layer-1 member flows and the pack-purchase handler. Listed here so the Whalebone side is documented in one place.

| Trigger | Whalebone call | Notes |
|---|---|---|
| Admin buys the Airtel Secure pack | `GET /management/subscriptions/{familyId}` → `404` → `POST /management/subscriptions {"subscription_id":"{familyId}"}` | Creates the **family only** — no devices, no tags. The family is not billed. If the family already exists, nothing to do. BEFE also does this lazily on the first ENABLE, so a missed purchase hook is self-healing. |
| Admin removes a member, or the number leaves Airtel | `DELETE /management/devices/{MSISDN}` | Removes the device and all its settings. **Billing for that device stops.** |
| Family unsubscribes | `DELETE /management/subscriptions/{familyId}` | **Destructive and irreversible** — deletes the family and all its data: every member's device, settings, allow/deny lists and blocking history. Re-subscribing starts from scratch. Must be gated behind an explicit confirmation; never call it to "reset" a family. |

---

## 13. BEFE → Whalebone wiring matrix

| BEFE endpoint | Whalebone call(s) | Base | Pattern |
|---|---|---|---|
| `GET /protection` | `/management/subscriptions/{familyId}/devices/protection-status` | Device Mgmt | single read (Summary API) |
| `GET /protection` *(fallback)* | `/management/subscriptions/{familyId}/devices` + per-member `/filter`, `/applications`, `/scheduled-filter` | Device Mgmt | fan-out read |
| `POST /protection/services` | `GET`+`POST /management/subscriptions`, `GET`+`POST`/`PUT /management/devices/{msisdn}` | Device Mgmt | ensure + read-modify-write |
| `GET /protection/filter` | `GET /management/devices/{msisdn}/filter` | Device Mgmt | single read |
| `POST /protection/filter` | `GET` + `PUT /management/devices/{msisdn}/filter` | Device Mgmt | read-modify-write |
| `GET /protection/apps` | `GET /management/devices/{msisdn}/applications` | Device Mgmt | single read |
| `POST /protection/apps` | `GET` + `PUT /management/devices/{msisdn}/applications` | Device Mgmt | read-modify-write |
| `GET /protection/schedule` | `GET /management/devices/{msisdn}/scheduled-filter` | Device Mgmt | single read |
| `POST /protection/schedule` | `PUT /management/devices/{msisdn}/scheduled-filter` | Device Mgmt | write |
| `GET /protection/lists` | `GET …/whitelist` + `GET …/blacklist` | Device Mgmt | 2 reads, merged |
| `POST /protection/lists` | `GET` + `PUT …/whitelist`\|`/blacklist` | Device Mgmt | read-modify-write |
| `GET /protection/activity?category=THREATS` | `GET /events/search` | Events | paged read (`scroll=true`) |
| `GET /protection/activity?category=SCAM_LINKS` | `GET /urlevents/search` | URL events | paged read |
| `GET /protection/activity?category=CONTENT\|ADS` | `GET /content/search` + `GET /content/stats` | Content | paged read + counts |
| `POST /protection/pairing` | `POST /management/devices/{msisdn}/pair-app` \| `/unpair-app` | Device Mgmt | write |

### Field & enum mapping (BEFE ↔ Whalebone)

| BEFE | Whalebone | Note |
|---|---|---|
| `familyId` | `subscription_id` | resolved from token via UCM, never app-supplied |
| `memberMsisdn` | `device_id` / `{MSISDN}` | the device **is** the member |
| `membershipId` | — | BEFE/UCM concept; mapped to MSISDN before any Whalebone call |
| `DEVICE_SAFETY` | tag `device-safety` | |
| `PARENTAL_CONTROL` | tag `parental-control` | |
| `AD_BLOCKING` | tag `ad-blocking` | also = content type `advertisement` |
| `ENABLED` / `DISABLED` | presence/absence of the tag | |
| `ACTIVE` `BLOCKED` `NOT_CONFIGURED` `DISABLED` | `active` `blocked` `not-configured` `disabled` | kebab → UPPER_SNAKE |
| `INSUFFICIENT_PERMISSIONS` etc. | `inactivity_reason` | `null`/omitted when active |
| `contentType: ADVERTISEMENT` | `content_type: advertisement` | unknown values → `UNKNOWN` |
| `startTime` / `endTime` | `start` / `end` | whole hours only |
| `blockingSchedule[].day: MON` | `blocking_schedule.mon` | array → keyed object |
| `occurredAt` | `timestamp` | |
| `nextCursor` | `scroll_token` | ~60s validity |
| `blockedBy: CONTENT_TYPE\|APP\|DENY_LIST` | `blocked_by: content_type\|app\|blacklist` | |
| `billable` | `billable` | true from device creation |

---

## 14. Flow coverage — the six flows that were asked for

| # | Flow | BEFE | Whalebone |
|---|---|---|---|
| 1 | Device safety / Parental / **Device+Parental** toggle disable — **admin** | `POST /protection/services` (omit `membershipId`) | get subscription → get device → PUT device (tags minus services) |
| 2 | Same toggles — **member** | `POST /protection/services` (`membershipId`) **+ UCM may-manage** | get subscription → get device → PUT device (tags minus services) |
| 3 | **View page** for member/admin on family | `GET /protection` — and the same status feeds Layer-1 `/home` + `/members/{id}` | Summary API `…/devices/protection-status` (fallback: devices + per-member reads) |
| 4 | **View details on each feature** — content filter status, apps blocked, threats blocked, URLs blocked | `GET /protection/filter`, `GET /protection/apps`, `GET /protection/activity?category=THREATS\|SCAM_LINKS\|CONTENT\|ADS` | `/filter`, `/applications`, `/events/search`, `/urlevents/search`, `/content/search`+`/content/stats` |
| 5 | **Content filter schedule** | `GET` · `POST /protection/schedule` | `/scheduled-filter` (GET, PUT) |
| 6 | **Allow list / Deny list** — admin only, all devices, subscription-scoped | `GET` · `POST /protection/lists` (**no `membershipId`** — 400 `SH-40002`) | `/subscriptions/{familyId}/whitelist`, `/blacklist` |

On flow 1 & 2, "all services and features under device safety would be disabled" is handled by the toggle removing the `device-safety` tag; the subsequent `GET /protection` then reports `DANGEROUS_DOMAINS` and `SCAM_LINKS` as `DISABLED` with `inactivityReason: SERVICE_DISABLED`.

---

## 15. Who sees what / rules

| Rule | Behaviour |
|---|---|
| Caller toggling **own** device | allowed without a UCM may-manage check |
| Caller toggling **another member's** device | UCM may-manage check first; `403 SH-40301` if not permitted |
| Allow/deny lists | **admin only**, family-scoped; `400 SH-40002` if `membershipId` is sent |
| Member viewing the family page | sees members they are permitted to see; others' feature detail is not expanded |
| Enrichment degrade | UCM name failure → masked MSISDN. Summary API failure → `statusSource: DERIVED_FROM_TAGS`, feature status `UNKNOWN`. Neither returns 5xx. |
| Whalebone failure | `502 SH-50303` — Whalebone **is** the system of record here, so its failure is not degradable (unlike enrichment) |

---

## 16. Enumerations

| Enum | Values |
|---|---|
| `service` | `DEVICE_SAFETY` `PARENTAL_CONTROL` `AD_BLOCKING` |
| service `status` | `ENABLED` `DISABLED` |
| `feature` | `DANGEROUS_DOMAINS` `SCAM_LINKS` `CONTENT_FILTER` `APPLICATION_BLOCKING` `AD_BLOCKING` |
| feature `status` | `ACTIVE` `BLOCKED` `NOT_CONFIGURED` `DISABLED` `UNKNOWN` |
| `inactivityReason` | `INSUFFICIENT_PERMISSIONS` `CONTENT_FILTER_NOT_CONFIGURED` `APP_FILTER_NOT_CONFIGURED` `DNS_NOT_RUNNING` `VPN_NOT_ALLOWED` `ACCESSIBILITY_NOT_RUNNING` `SERVICE_DISABLED` `UNKNOWN` |
| `action` (services) | `ENABLE` `DISABLE` |
| `action` (lists) | `ADD` `REMOVE` `REPLACE` · `listType`: `ALLOW` `DENY` |
| `action` (pairing) | `PAIR` `UNPAIR` |
| `category` (activity) | `THREATS` `SCAM_LINKS` `CONTENT` `ADS` |
| `contentType` | `PORN` `GAMBLING` `AUDIO_VIDEO` `ADVERTISEMENT` `TRACKING` `GAMES` `DRUGS` `WEAPONS` `SOCIAL_NETWORKS` `RACISM` `FAKENEWS` `VIOLENCE` `CHAT` `TERRORISM` `COINMINER` `P2P` `DOH` `CHILD_ABUSE` `VPN_PROXIES` `FREEMAIL` + `UNKNOWN` (**new values may be added downstream — accept unknown**) |
| `blockedBy` | `CONTENT_TYPE` `APP` `DENY_LIST` · activity `action`: `BLOCK` `ALLOW` |
| `statusSource` | `SUMMARY_API` `DERIVED_FROM_TAGS` |
| `day` | `MON` `TUE` `WED` `THU` `FRI` `SAT` `SUN` |

---

## 17. Open items / decisions needed

| # | Item | Impact | Owner |
|---|---|---|---|
| 1 | **Summary API** endpoint, fields and rules are in development and may change before release | `GET /protection` runs in `DERIVED_FROM_TAGS` mode until it ships — feature status shows as `UNKNOWN` on the view page | Whalebone |
| 2 | **Tag-driven feature switching** (Whalebone Requirements No. 6) is in development | Until it ships, removing a tag may not actually stop the blocking it describes in §3 | Whalebone |
| 3 | **Content API** (`/content/search`, `/content/stats`) available by **Fri 18 Dec 2026** | `activity?category=CONTENT\|ADS` returns `available:false` until then | Whalebone |
| 4 | **Allow/deny list** — aligned with Surili; whether the product uses it at all is undecided | `/protection/lists` is specified but may not be called | Product |
| 5 | **Family device limit** — exact number not documented; exceeded → `TOO_MANY_RECORDS` | Needed for the UI message on `409 SH-40902` | Whalebone |
| 6 | **Threat type catalogue** — the full list of `threatType` values is not in the supplied docs | `ThreatSetting.threatType` is an open string; the app renders whatever the GET returns | Whalebone |
| 7 | **Billing vs "disable all"** — product must confirm the UI tells the user that disabling every service does **not** stop billing | Copy on the toggle screen | Product |
| 8 | **Pack-purchase hook** — confirm whether a purchase event reliably reaches BEFE, or whether lazy provisioning on first ENABLE is the only path | Lazy provisioning already makes this self-healing; affects reporting only | Channel BE |

---

## 18. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 4 Dec 2026 | First version. New Layer-3 contract for Device Safety / Parental Control / Ad Blocking over Whalebone: `GET /protection`, `POST /protection/services`, `GET·POST /protection/filter` `/apps` `/schedule` `/lists`, `GET /protection/activity`, `POST /protection/pairing`. Protection status also feeds Layer-1 `/home` + `/members/{id}`. |
