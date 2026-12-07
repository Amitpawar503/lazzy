# BEFE Protection — API Contract (Device Safety · Parental Control · Ad Blocking)

| | |
|---|---|
| **Swagger** | `befe-layer3-swagger.json` — **v2.0** · `https://befe.airtel.in/befe/fsc/v1` |
| **Operations** | 6 (was 12 in v1.0) |
| **Downstream** | Whalebone Device Management `/3` · Whalebone Events/Content `/2` · Airtel UCM |
| **Design** | `BEFE-Protection-HLD-LLD.md` — block diagram, 9 sequence/state diagrams, LLD |
| **Downstream collection** | `whalebone-collection/` — 31 Whalebone requests, each annotated with the BEFE operation that makes it |
| **Supersedes** | `BEFE-DeviceSafety-Parental-API-Contract-Confluence.md` (v1.0) |

---

## 1. The surface

| # | Operation | Purpose | Replaces in v1.0 |
|---|---|---|---|
| 1 | `GET /protection` | Every protection read — family view, member detail, settings | `/protection`, `/protection/filter`, `/protection/apps`, `/protection/schedule`, `/protection/lists` — **5 → 1** |
| 2 | `POST /protection/services` | Turn services ON/OFF, one member or the whole family | unchanged |
| 3 | `POST /protection/settings` | Save content filter + apps + schedule, delta only | `/filter`, `/apps`, `/schedule` POSTs — **3 → 1** |
| 4 | `POST /protection/lists` | Family allow / deny list (admin only) | unchanged |
| 5 | `GET /protection/activity` | Blocked activity + counts across all four sources | unchanged |
| 6 | `POST /protection/pairing` | Issue / revoke the app pairing token | unchanged |

Whole BEFE surface: Layer-1 **3** + Layer-2 **4** + Layer-3 **6** = **13** operations (was 19).

## 2. Envelope

Every response:

```json
{ "data": { }, "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS",
  "message": "Protection status fetched", "errors": null, "statusCode": 200 }
```

`status` is `SUCCESS`, `FAILURE`, or **`PARTIAL`** — new in v2.0, for a multi-section write where some sections applied and others did not. On `FAILURE`, `data` is null and `errors[]` carries `{code, message, field}`.

Headers in: `Authorization: Bearer <token>`, `X-Request-Id` (echoed as `traceId`), `X-Idempotency-Key` on writes.

---

## 3. `GET /protection`

### Request

| Param | In | Req | Notes |
|---|---|---|---|
| `membershipId` | query | — | Omit for the family view. **Required** when `include` asks for FILTER, APPS or SCHEDULE |
| `include` | query (multi) | — | `SERVICES` (default) `\| FILTER \| APPS \| SCHEDULE \| LISTS` |
| `blockedOnly` | query | — | Omit the catalogues, return only what is blocked. For the post-save refresh |
| `If-None-Match` | header | — | ETag from a previous read → `304` |

```
GET /protection                                                  → family view page
GET /protection?membershipId=MEM-0002&include=SERVICES&include=FILTER&include=APPS&include=SCHEDULE
                                                                 → member settings screen, ONE call
GET /protection?include=LISTS                                    → family websites screen
```

> **Guard.** `include=FILTER|APPS|SCHEDULE` without `membershipId` is **`400 SH-40002`**. Those sections are per-device downstream, so a family-wide request is the 3n fan-out. Rejecting it makes the expensive call unrepresentable rather than merely discouraged.

### Response — family view

```json
{
  "data": {
    "familyId": "FAM1024", "scope": "FAMILY", "source": "SUMMARY_API",
    "catalogueVersion": "2026-11-28", "generatedAt": "2026-12-07T11:02:00+05:30",
    "members": [
      { "membershipId": "MEM-0001", "name": "Vaibhav", "msisdn": "9198123XXXXX",
        "relationship": "SELF", "provisioned": true, "billable": true,
        "services": [
          { "service": "DEVICE_SAFETY", "enabled": true,
            "enabledAt": "2026-10-13T09:14:00+05:30",
            "enabledBy": { "membershipId": "MEM-0001", "name": "Vaibhav" },
            "consent": { "status": "NOT_REQUIRED", "requestedAt": null, "respondedAt": null },
            "features": [
              { "feature": "DANGEROUS_WEBSITES", "status": "ACTIVE",
                "inactivityReason": null, "blockedCount30d": 8 } ] } ] },
      { "membershipId": "MEM-0003", "name": "Aarav", "provisioned": false, "billable": false,
        "services": [
          { "service": "DEVICE_SAFETY", "enabled": false, "enabledAt": null, "enabledBy": null,
            "consent": { "status": "PENDING", "requestedAt": "2026-12-06T10:00:00+05:30",
                         "respondedAt": null },
            "features": [
              { "feature": "DANGEROUS_WEBSITES", "status": "DISABLED",
                "inactivityReason": "CONSENT_PENDING", "blockedCount30d": 0 } ] } ] }
    ]
  },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Protection status fetched",
  "errors": null, "statusCode": 200
}
```

**Field notes that matter to the app**

| Field | Why it is here |
|---|---|
| `source` | `SUMMARY_API` = 1 downstream call. `DEVICE_APIS` = the 1+3n fallback. **Same contract either way**, so the app ships once and the 16× improvement lands server-side. |
| `provisioned: false` | Nothing exists at Whalebone yet — the normal state before the first enable. Renders "Not turned on". It is **not** an error. |
| `billable` | A device with `tags: []` is **still billable**. Only removing the member stops it. |
| `enabledAt`, `enabledBy` | **BEFE-owned** — Whalebone stores no timestamp or actor. Drives "Since 13 Oct" and "Turned on by Vaibhav". |
| `consent` | **BEFE-owned** state machine. Whalebone has no consent concept. |
| `inactivityReason` | Why a feature is not ACTIVE. This is what tells the app to prompt for a permission or for app pairing instead of showing a broken toggle. |
| `catalogueVersion` | Changes when the category map or app catalogue changes — lets the app cache both. |

### Response — member settings (`include=...FILTER,APPS,SCHEDULE`)

Each member additionally carries:

```json
{
  "filter": {
    "threats": [ { "threatType": "MALWARE", "blocked": true },
                 { "threatType": "PHISHING", "blocked": true } ],
    "categories": [
      { "category": "ADULT_CONTENT", "label": "Adult content", "blocked": true,
        "contentTypes": ["porn", "child-abuse"], "scheduled": false },
      { "category": "GAMES_AND_STREAMING", "label": "Games and streaming", "blocked": true,
        "contentTypes": ["games", "audio-video"], "scheduled": true } ]
  },
  "apps": {
    "catalogueVersion": "2026-11-28",
    "apps": [ { "appId": "tiktok", "name": "TikTok",
                "iconUrl": "https://cdn.airtel.in/apps/tiktok.png", "blocked": true } ]
  },
  "schedule": {
    "entries": [ { "category": "GAMES_AND_STREAMING",
                   "days": ["MON","TUE","WED","THU","FRI"],
                   "startTime": "20:00", "endTime": "23:00" } ]
  }
}
```

`contentTypes` is returned deliberately: the 7-category → 20-type map is a BEFE decision, and putting it in the payload makes it auditable from a response rather than only from config. `name` and `iconUrl` come from the BEFE catalogue — Whalebone's `/applications` response fields are undocumented and may return ids only.

---

## 4. `POST /protection/services`

### Request

```json
{ "membershipId": "MEM-0002",
  "services": ["DEVICE_SAFETY", "AD_BLOCKING"],
  "action": "ENABLE",
  "requestConsent": false }
```

| Field | Req | Notes |
|---|---|---|
| `membershipId` | — | Omit to apply to **every** member — the "disable all" sheet |
| `services` | ✓ | One or more. Applied as **one** read-modify-write on the tag array, so they cannot drift apart |
| `action` | ✓ | `ENABLE` \| `DISABLE` |
| `requestConsent` | — | ENABLE only. `true` sends the consent push and returns `PENDING_CONSENT` **without touching Whalebone** |

### Response

```json
{ "data": { "familyId": "FAM1024", "results": [
    { "membershipId": "MEM-0002", "service": "DEVICE_SAFETY", "action": "ENABLE",
      "status": "APPLIED", "provisionedNow": true, "billableNow": true,
      "enabledAt": "2026-12-07T11:10:00+05:30", "consentStatus": "ACCEPTED",
      "message": "Device created at Whalebone and tagged device-safety", "errorCode": null },
    { "membershipId": "MEM-0002", "service": "AD_BLOCKING", "action": "ENABLE",
      "status": "APPLIED", "provisionedNow": false, "billableNow": true,
      "enabledAt": "2026-12-07T11:10:00+05:30", "consentStatus": "ACCEPTED",
      "message": "Tag ad-blocking added", "errorCode": null } ] },
  "status": "SUCCESS", "message": "Services updated", "statusCode": 200, "errors": null,
  "traceId": "a1f2c3d4-5e6f" }
```

**Three behaviours the app must handle**

- `provisionedNow: true` means **this call created the device and billing started.** Not at pack purchase, not later.
- `billableNow` stays `true` after `DISABLE`. By design — `tags: []` is still billable. Removing the member is a Layer-1 operation, deliberately not reachable from a protection toggle.
- Disabling `PARENTAL_CONTROL` returns `message: "schedule cleared downstream"`. Whalebone **deletes** the schedule and does not restore it on re-enable, so warn before the toggle rather than after.

`status: PARTIAL` is possible on multi-service and family-wide calls. Nothing is rolled back — Whalebone has no transaction — so read `results[]` per entry.

---

## 5. `POST /protection/settings`

### Request — send the delta, never the state

```json
{ "membershipId": "MEM-0002",
  "filter": { "categories": [ { "category": "SOCIAL_MEDIA", "blocked": true } ] },
  "apps":   { "block": ["tiktok"], "unblock": ["instagram"] },
  "schedule": { "entries": [ { "category": "GAMES_AND_STREAMING",
                               "days": ["MON","TUE","WED","THU","FRI"],
                               "startTime": "20:00", "endTime": "23:00" } ] } }
```

Omitted sections are untouched. All three sections require `membershipId` — they are per-device downstream.

> **Why delta and not state.** Every Whalebone PUT behind this endpoint is a **full replacement**. A pass-through of the two-entry `contents` array above would make Whalebone treat the other eighteen content types as *not blocked* — silently switching off adult-content filtering, the device-safety threat types, and `advertisement`, which **is** ad blocking. One toggle would disable three services. BEFE pre-reads, merges and writes the complete object, so this is unreachable from the app.

### Response

```json
{ "data": { "membershipId": "MEM-0002", "catalogueVersion": "2026-11-28", "results": [
    { "section": "FILTER",   "status": "APPLIED", "message": "3 categories changed", "errorCode": null },
    { "section": "APPS",     "status": "APPLIED", "message": "tiktok blocked, instagram unblocked", "errorCode": null },
    { "section": "SCHEDULE", "status": "FAILED",
      "message": "Whalebone rejected the schedule: start/end must be whole hours",
      "errorCode": "SH-50303" } ] },
  "status": "PARTIAL", "message": "2 of 3 sections applied", "statusCode": 200,
  "errors": null, "traceId": "a1f2c3d4-5e6f" }
```

Validation BEFE does **before** any downstream write, so these come back as `400` not `502`: whole-hour times only; known categories only; a schedule only on a category that is actually blocked in `filter`.

---

## 6. `POST /protection/lists` — family-scoped, admin only

### Request

```json
{ "action": "ADD", "list": "DENY", "domains": ["teenpatti-gold.co"] }
```

`ADD` / `REMOVE` are deltas merged by BEFE. `REPLACE` sets the list outright, for a manage-list screen that holds the whole list.

### Response

```json
{ "data": {
    "scope": "FAMILY",
    "appliesTo": "EVERY member of the family - Whalebone has no per-device list",
    "allow": [ { "domain": "khanacademy.org", "addedAt": "2026-11-02T08:00:00+05:30",
                 "addedByMembershipId": "MEM-0001" } ],
    "deny":  [ { "domain": "teenpatti-gold.co", "addedAt": "2026-11-20T21:30:00+05:30",
                 "addedByMembershipId": "MEM-0001" } ] },
  "status": "SUCCESS", "message": "Lists updated", "statusCode": 200,
  "errors": null, "traceId": "a1f2c3d4-5e6f" }
```

> **P-1, the one hard blocker.** Whalebone's `/whitelist` and `/blacklist` hang off the subscription and take **no `device_id`**. One list per family, applied to every device. The Figma shows these lists **on Riya's member screen** — BEFE cannot deliver that and, unlike every other gap here, cannot fake it: there is no per-device dimension to simulate against. Filtering a family list by member would show Riya a list that silently also applies to her parents. `appliesTo` is in the payload so a screen cannot imply otherwise. **Product must decide:** family-level screen (recommended) or per-member with explicit "applies to everyone" copy.

`addedAt` and `addedByMembershipId` are BEFE-owned — Whalebone stores bare domains.

---

## 7. `GET /protection/activity`

### Request

| Param | Notes |
|---|---|
| `membershipId` | Omit for the whole family |
| `category` (multi) | `THREATS \| SCAM_LINKS \| CONTENT \| ADS` — omit for all four |
| `days` | Rolling window, max **90** (Whalebone's event horizon) |
| `countsOnly` | Counts without events — for the view-page badges |
| `limit`, `cursor` | `cursor` wraps Whalebone's `scroll` |

### Response

```json
{ "data": {
    "familyId": "FAM1024", "membershipId": "MEM-0002",
    "range": { "days": 30, "from": "2026-11-07T00:00:00+05:30",
               "to": "2026-12-07T11:30:00+05:30", "granularity": "ROLLING_DAYS" },
    "counts": { "total": 44, "threats": 14, "scamLinks": 3, "content": 27, "ads": 0 },
    "events": [
      { "eventId": "ev-91023", "category": "THREATS",
        "occurredAt": "2026-12-06T19:44:00+05:30", "domain": "parcel-fee-refund.top",
        "threatType": "PHISHING", "contentCategory": null, "appId": null, "sourceChannel": null,
        "narrative": "Tried to charge her card for a fake parcel fee", "seen": false },
      { "eventId": "ev-91018", "category": "SCAM_LINKS",
        "occurredAt": "2026-12-05T13:02:00+05:30", "domain": "bit.ly/x9kd2",
        "threatType": "PHISHING", "sourceChannel": "UNKNOWN", "narrative": null, "seen": true } ],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ==" },
  "status": "SUCCESS", "message": "Activity fetched", "statusCode": 200,
  "errors": null, "traceId": "a1f2c3d4-5e6f" }
```

**Four limitations surfaced in the contract rather than hidden**

| Field | Reality |
|---|---|
| `range.granularity` | `/events/search` and `/urlevents/search` take **`days=N` only**. **"Blocked this month" as a calendar month is not expressible.** `ROLLING_DAYS` tells the UI to label it "last 30 days". `CALENDAR` only when the data came solely from `/content/search`, which does take a real range. |
| `sourceChannel` | The SMS / WhatsApp / browser origin the Figma shows. Returns `UNKNOWN` until `url-events-api.yaml` arrives (**W-1**). The field exists now so no contract change is needed then. |
| `narrative` | "What it tried" — from the **BEFE** copy store (**B-5 / P-2**), not Whalebone. `null` when no template matches. |
| `counts.content` / `.ads` | From `/content/*`, **unreleased**. Returns **`501 SH-50100`**, not `0`. A zero would be indistinguishable from "nothing was blocked" and would ship a screen that confidently reports nothing happened. |

Whalebone counts a record once in `total` **and** once per content type, so per-type counts can legitimately exceed `total`.

---

## 8. `POST /protection/pairing`

```json
// request
{ "membershipId": "MEM-0002", "action": "PAIR" }

// response
{ "data": { "membershipId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
            "pairingToken": "wb-pair-7f3a9c2e-single-use",
            "expiresAt": "2026-12-07T11:45:00+05:30", "previousTokenInvalidated": true },
  "status": "SUCCESS", "message": "Pairing token issued", "statusCode": 200,
  "errors": null, "traceId": "a1f2c3d4-5e6f" }
```

> **The Whalebone API key must never reach the handset.** It is a family-wide credential — on a rooted device it would expose and allow changes to every family's settings. BEFE calls `pair-app` server-side and returns only the short-lived single-use token. `previousTokenInvalidated: true` lets the UI warn before reissuing to a device that may still be waiting.

After `UNPAIR`, on-device features report through `inactivityReason`: `APP_NOT_PAIRED`, `DNS_NOT_RUNNING`, `VPN_NOT_ALLOWED`, `ACCESSIBILITY_NOT_RUNNING`.

---

## 9. Error codes

| HTTP | Code | When |
|---|---|---|
| 400 | `SH-40001` | Validation — unknown category, non-whole-hour schedule, schedule on an unblocked category |
| 400 | `SH-40002` | `include=FILTER\|APPS\|SCHEDULE` without `membershipId` |
| 401 | `SH-40101` | Missing / invalid token |
| 403 | `SH-40301` | UCM may-manage failed, or non-admin changing the lists |
| 404 | `SH-40401` | Circle or member not found |
| 404 | `SH-40402` | Member not provisioned at Whalebone — enable a service first |
| 409 | `SH-40901` | Service already in the requested state, or a concurrent write holds the device lock |
| 409 | `SH-40902` | Family device limit — Whalebone `TOO_MANY_RECORDS`. **The number is undocumented (W-3)** |
| 409 | `SH-40903` | Domain already on the other list |
| 412 | `SH-41201` | Consent not accepted — the member must accept on their own phone |
| 429 | `SH-42901` | Per-MSISDN rate limit |
| 500 | `SH-50000` | Unexpected |
| 501 | `SH-50100` | Content / ad counts not released yet |
| 502 | `SH-50303` | Whalebone call failed |
| 504 | `SH-50401` | Downstream timeout |

A `404` from Whalebone on a **read** is never an error to the app — it means `provisioned: false`.

---

## 10. BEFE → Whalebone wiring

| BEFE operation | Whalebone calls | Collection |
|---|---|---|
| `GET /protection` (family) | `GET /subscriptions/{id}/devices/protection-status` **or** `GET /subscriptions/{id}/devices` + per-member `filter`/`applications`/`scheduled-filter` | 5.1 · 5.2–5.5 |
| `GET /protection` (member, FILTER/APPS/SCHEDULE) | the three device reads, in parallel | 5.3, 5.4, 5.5 |
| `GET /protection?include=LISTS` | `GET .../whitelist` + `GET .../blacklist` | 8.1, 8.2 |
| `POST /protection/services` ENABLE | `GET`+`POST /subscriptions` → `GET`+`POST`/`PUT /devices` | 1.1, 1.2, 2.1, 2.2, 3.1, 3.2 |
| `POST /protection/services` DISABLE | `GET /devices/{id}` → `PUT /devices/{id}` | 4.1, 4.2 |
| `POST /protection/settings` filter | `GET .../filter` → `PUT .../filter` | 6.7, 6.8 |
| `POST /protection/settings` apps | `GET .../applications` → `PUT .../applications` | 6.9, 6.10 |
| `POST /protection/settings` schedule | `GET .../scheduled-filter` → `PUT .../scheduled-filter` | 7.1, 7.2 |
| `POST /protection/lists` | `GET` → `PUT .../whitelist` or `.../blacklist` | 8.1–8.4 |
| `GET /protection/activity` | `/events/search` · `/urlevents/search` · `/content/search` · `/content/stats` | 6.1, 6.4, 6.11, 6.11b |
| `POST /protection/pairing` | `POST .../pair-app` / `.../unpair-app` | 11.1, 11.2 |
| *(not Layer-3)* member removal | `DELETE /devices/{id}` — the only call that stops billing | 9.1 |
| *(not app-facing)* pack cancellation | `DELETE /subscriptions/{id}` — irreversible | 10.1 |

Every request in the Postman collection ends with a `BEFE v2.0 ->` line naming the operation above it, so the mapping is readable from either side.

---

## 11. Open items

See `BEFE-Protection-HLD-LLD.md` §12 for the full table. The ones that change this contract:

- **P-1** — per-member websites are impossible downstream. **Blocker.**
- **P-3** — Ad Blocking placement. No contract change either way: as its own toggle send one service, as a Device Safety sub-feature send `["DEVICE_SAFETY","AD_BLOCKING"]` in one call.
- **D-1** — category map sign-off, including moving "Malware and scam sites" to Device Safety where its downstream threat types actually live.
- **W-1/W-2/W-3** — Whalebone owes the url-events spec, the `/events/search` field list, and the device limit number.
- **Device Management auth is unverified** — `Wb-Access-Key`/`Wb-Secret-Key` is confirmed for Events/Content only and assumed for Device Management; `apidocs.whalebone.io` was unreachable from the build environment.

## 12. Change log

| Version | Date | Change |
|---|---|---|
| 2.0 | 2026-12-07 | Rewrite: 12 → 6 operations. Fixed the `include` schema defect; unified the three settings writes with `PARTIAL` per-section reporting; added BEFE-owned `enabledAt`/`enabledBy`/`consent`; added ETag + `blockedOnly`; added the `include`-requires-`membershipId` guard and `501` for unreleased content endpoints. |
| 1.0 | 2026-12-04 | Initial Layer-3 contract — 12 operations. |
