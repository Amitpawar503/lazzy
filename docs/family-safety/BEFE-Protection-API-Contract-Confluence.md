# BEFE Protection — API Contract (Device Safety · Parental Control · Ad Blocking)

| | |
|---|---|
| **Swagger** | `befe-swagger.json` — **v4.0** · `https://guardian.airtel.com/befe/fsc` |
| **Operations** | 6 (12 in v1.0, 6 in v2.0/v3.0, re-shaped in v4.0) |
| **Downstream** | Whalebone Device Management `/3` · Whalebone Events/Content `/2` · Airtel UCM |
| **Design** | `BEFE-Protection-HLD-LLD.md` — block diagram, sequence/state diagrams, LLD |
| **Flow binding** | `BEFE-Protection-Flow-and-API-Binding.md` — every app action → BEFE → Whalebone, with the call budget |
| **Downstream collection** | `whalebone-collection/` — Whalebone requests, each annotated with the BEFE operation that makes it |

---

## 1. The surface

Six descriptive resources under `/v1/protection`. The **feature** (Device Safety / Parental Control / Ad Blocking) is never a URL segment — it is a property/enum, so a new feature adds no endpoint.

| # | Operation | Purpose |
|---|---|---|
| 1 | `GET /v1/protection/family-overview` | Family dashboard — every member, each feature on/off + 30-day blocked count |
| 2 | `GET /v1/protection/member-status` | One member's status and full per-feature settings |
| 3 | `POST /v1/protection/member-settings` | Change features/settings for one or more members in one call |
| 4 | `GET /v1/protection/blocked-activity` | Blocked activity + counts, grouped per member |
| 5 | `POST /v1/protection/website-lists` | Family allow / deny website list (admin only) |
| 6 | `POST /v1/protection/device-pairing` | Issue / revoke the app pairing token |

**Two shapes carry the whole contract.**

- **One read envelope.** `family-overview`, `member-status` and `blocked-activity` all return `{familyId, source, members[]}`. The dashboard is every member; member-status is the one requested member with its settings; activity is each member with its own counts and events. The app binds one shape everywhere.
- **One generic settings list.** A member's controls are a flat `settings[]` of `{key, label, group, isEnabled, options}`. The UI renders each item by its **`group`**; a new control is a new `key`, never a schema change. BEFE maps keys to Whalebone objects on the way down.

Identifiers are `familyId` and `memberId` throughout — every path, request and response.

## 2. Envelope

Every response:

```json
{ "data": { }, "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS",
  "message": "Family overview fetched", "errors": null, "statusCode": 200 }
```

`status` is `SUCCESS`, `FAILURE`, or **`PARTIAL`** — for a multi-change write where some changes applied and others did not. On `FAILURE`, `data` is null and `errors[]` carries `{code, message, field}`.

Headers in: `Authorization: Bearer <token>`, `X-Request-Id` (echoed as `traceId`), `X-Idempotency-Key` on writes, `If-None-Match` on the two cacheable reads.

**Nullability.** Swagger 2.0 has no `nullable` keyword, and several fields are genuinely null in normal responses — `errors` on success, `data` on failure, `options` on a toggle, `errorCode` when nothing failed, `threatType`/`contentCategory`/`appId`/`sourceChannel`/`blockedBy`/`narrative` on events that do not carry them, `nextCursor` on the last page. Each carries **`x-nullable: true`**, which swagger-codegen, openapi-generator, NSwag and swagger-ui all honour, so generated clients emit a nullable type instead of rejecting the response the API actually sends. The markings are **derived from the examples** by the generator rather than maintained by hand, and the build fails if an example and its schema disagree. This is the clearest argument for eventually moving to OpenAPI 3.0, where `nullable` is native.

---

## 3. `GET /v1/protection/family-overview`

The dashboard read — all members, each feature's on/off state and 30-day blocked count. Flat and compact.

### Request

| Param | In | Req | Notes |
|---|---|---|---|
| `familyId` | query | — | Defaults to the authenticated admin's family; pass it to pick one explicitly. Echoed back as `familyId` |
| `If-None-Match` | header | — | ETag from a previous read → `304` |
| `X-Request-Id` | header | — | Echoed as `traceId` |

```
GET /v1/protection/family-overview            → the admin's own family
GET /v1/protection/family-overview?familyId=FAM1024
```

### Response

```json
{
  "data": {
    "familyId": "FAM1024", "source": "SUMMARY_API",
    "members": [
      { "memberId": "MEM-0001", "name": "Vaibhav", "msisdn": "9198123XXXXX", "relationship": "SELF",
        "features": [
          { "feature": "DEVICE_SAFETY",    "label": "Device Safety",    "enabled": true,  "blockedCount": 8 },
          { "feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": false, "blockedCount": 0 },
          { "feature": "AD_BLOCKING",      "label": "Ad Blocking",      "enabled": false, "blockedCount": 0 } ] },
      { "memberId": "MEM-0002", "name": "Riya", "msisdn": "9198123XXXXX", "relationship": "DAUGHTER",
        "features": [
          { "feature": "DEVICE_SAFETY",    "label": "Device Safety",    "enabled": true, "blockedCount": 14 },
          { "feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": true, "blockedCount": 27 },
          { "feature": "AD_BLOCKING",      "label": "Ad Blocking",      "enabled": false, "blockedCount": 0 } ] }
    ]
  },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Family overview fetched",
  "errors": null, "statusCode": 200
}
```

| Field | Why it is here |
|---|---|
| `source` | `SUMMARY_API` = 1 downstream call. `DEVICE_APIS` = the one-call tag fallback. **Same contract either way**, so the app ships once and the Summary API lands server-side. |
| `feature.enabled` | What the dashboard toggle binds to. Per-feature settings are **not** here — open a member to load them. |
| `blockedCount` | Blocks in the last 30 days, for the per-feature badge. `null` if not counted. |

---

## 4. `GET /v1/protection/member-status`

Everything behind a member's protection screen, in the same `{familyId, source, members[]}` shape as the dashboard but with **one** member and that member's full settings.

### Request

| Param | In | Req | Notes |
|---|---|---|---|
| `memberId` | query | ✓ | The member to read |
| `feature` | query | — | `DEVICE_SAFETY \| PARENTAL_CONTROL \| AD_BLOCKING` — omit for all three |
| `If-None-Match` | header | — | ETag → `304` |

```
GET /v1/protection/member-status?memberId=MEM-0002                       → all features
GET /v1/protection/member-status?memberId=MEM-0002&feature=PARENTAL_CONTROL → one feature
```

### Response

```json
{
  "data": {
    "familyId": "FAM1024", "source": "DEVICE_APIS",
    "members": [
      { "memberId": "MEM-0002", "msisdn": "9198123XXXXX", "relationship": "DAUGHTER",
        "features": [
          { "feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": true, "blockedCount": 14,
            "settings": [
              { "key": "malware",  "label": "Malware",  "group": "threats", "isEnabled": true,  "options": null },
              { "key": "phishing", "label": "Phishing", "group": "threats", "isEnabled": true,  "options": null },
              { "key": "cryptomining", "label": "Cryptomining", "group": "threats", "isEnabled": false, "options": null } ] },
          { "feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": true, "blockedCount": 27,
            "settings": [
              { "key": "adult-content", "label": "Adult content", "group": "content-filter", "isEnabled": true, "options": null },
              { "key": "social-media",  "label": "Social media",  "group": "content-filter", "isEnabled": false, "options": null },
              { "key": "blocked-apps",  "label": "Blocked apps",  "group": "apps", "isEnabled": ["tiktok"],
                "options": [ { "key": "tiktok", "label": "TikTok", "iconUrl": "https://cdn.airtel.in/apps/tiktok.png" },
                             { "key": "instagram", "label": "Instagram", "iconUrl": "https://cdn.airtel.in/apps/instagram.png" } ] },
              { "key": "schedule", "label": "Blocking schedule", "group": "schedule", "options": null,
                "isEnabled": [ { "category": "games-and-streaming", "days": ["MON","TUE","WED","THU","FRI"],
                                 "startTime": "20:00", "endTime": "23:00" } ] } ] },
          { "feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": false, "blockedCount": 0,
            "settings": [
              { "key": "advertisement", "label": "Advertisement", "group": "ads", "isEnabled": false, "options": null } ] } ] }
    ]
  },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Member status fetched",
  "errors": null, "statusCode": 200
}
```

**The generic `settings[]` is the heart of the design.**

| Field | Meaning |
|---|---|
| `group` | How the UI renders the item. `schedule` → list of time windows; `apps` → multi-select driven by `options`; every other group (`threats`, `content-filter`, `allowlist`, `ads`) → a plain on/off toggle. |
| `isEnabled` | Current state, by `group`: a toggle group → boolean; `apps` → array of selected option keys; `schedule` → array of windows `{category, days:[MON..SUN], startTime:"HH:00", endTime:"HH:00"}` (Whalebone needs whole-hour start/end). |
| `options` | Choices for the `apps` multi-select (`key`, `label`, `iconUrl`); `null` for toggles and schedules. `label`/`iconUrl` come from the **BEFE catalogue** — Whalebone's `/applications` returns ids only. |
| `key` | Stable id. A write sends it straight back. BEFE groups keys by the Whalebone object that owns them (§10). |

A new control (say a new threat type) is a new `key` in an existing `group` — no contract change, no app release.

---

## 5. `POST /v1/protection/member-settings` — the batched write

One body changes features and settings for **one or more members at once**. Send only what changes; omitted features and settings are untouched.

### Request

```json
{ "familyId": "FAM1024",
  "members": [
    { "memberId": "MEM-0002",
      "features": [
        { "featureName": "PARENTAL_CONTROL", "enabled": true,
          "settings": [
            { "key": "social-media", "isEnabled": true },
            { "key": "blocked-apps", "isEnabled": ["tiktok", "instagram"] },
            { "key": "schedule",     "isEnabled": [ { "category": "games-and-streaming",
                                                      "days": ["MON","TUE","WED","THU","FRI"],
                                                      "startTime": "20:00", "endTime": "23:00" } ] } ] } ] } ] }
```

| Field | Req | Notes |
|---|---|---|
| `familyId` | ✓ | The family (circle) the members belong to |
| `members[]` | ✓ | At least one. Several members can get changes in one call; the caller must be allowed to manage each |
| `members[].memberId` | ✓ | Who to change |
| `members[].features[]` | ✓ | At least one feature per member |
| `features[].featureName` | ✓ | `DEVICE_SAFETY \| PARENTAL_CONTROL \| AD_BLOCKING` |
| `features[].enabled` | — | Turn the feature on/off. Omit to leave as is |
| `features[].settings[]` | — | `{key, isEnabled}` changes; send only what changes |

Every request object is strict (`additionalProperties: false`), so a `memberID` / `featurename` typo is a `400`, not a silent no-op.

> **Send the delta, never the state.** Every Whalebone PUT behind this endpoint is a **full replacement**. Device Safety threats, Parental Control categories and the Ad Blocking `advertisement` flag all live in one `/filter` object downstream, so a naïve pass-through of one toggle would make Whalebone treat the other entries as *not blocked* — one tap disabling three features. BEFE pre-reads, merges the delta and writes the complete object, so this is unreachable from the app.

> **`schedule` replaces rather than merges.** Whalebone schedule entries carry no id, so there is nothing stable to merge on. `isEnabled: []` on `schedule` clears it. This asymmetry is in the downstream data model, not a design choice.

### Response

```json
{ "data": {
    "members": [
      { "memberId": "MEM-0002", "featureName": "PARENTAL_CONTROL", "enabled": true,
        "provisionedNow": false, "billableNow": true,
        "results": [
          { "target": "FEATURE",      "status": "APPLIED", "message": "Parental Control enabled", "errorCode": null },
          { "target": "social-media", "status": "APPLIED", "message": "Blocked", "errorCode": null },
          { "target": "blocked-apps", "status": "APPLIED", "message": "1 app blocked", "errorCode": null },
          { "target": "schedule",     "status": "FAILED",
            "message": "Whalebone rejected the schedule: start/end must be whole hours",
            "errorCode": "SH-50303" } ] } ] },
  "traceId": "a1f2c3d4-5e6f", "status": "PARTIAL", "message": "3 of 4 changes applied",
  "errors": null, "statusCode": 200 }
```

`data.members[]` has one entry per member-and-feature changed. Each `results[]` entry names its own `target` — a setting `key`, or `FEATURE` for the on/off change — so outcomes match back without positional guessing.

**Three behaviours the app must handle**

- `provisionedNow: true` means **this call created the device and billing started.** Enabling a feature on a member with no Whalebone device provisions it first, in the same call.
- `billableNow` stays `true` after turning everything off. By design — a device with no tags is still billable. Removing the member is a Layer-1 operation, deliberately not reachable from a protection toggle.
- `status: PARTIAL` is normal. Nothing is rolled back — Whalebone has no transaction — so read `results[]` per entry.

### Validation done before any downstream write

Returned as `400`, not `502`: whole-hour schedule times (enforced in the schema, so a generated client catches it first), known feature/setting keys only, and a schedule only on a category that is actually blocked.

---

## 6. `GET /v1/protection/blocked-activity`

Blocked activity grouped per member, in the shared `{familyId, source, members[]}` shape — each member carries its own `counts` and `events[]`.

### Request

| Param | Notes |
|---|---|
| `memberId` | Omit for the whole family |
| `feature` | `DEVICE_SAFETY \| PARENTAL_CONTROL \| AD_BLOCKING` — omit for all |
| `category` (multi) | `THREATS \| SCAM_LINKS \| CONTENT \| ADS` — omit for all four |
| `days` | Rolling window, max **90** (Whalebone's event horizon) |
| `countsOnly` | Counts without events — for the dashboard badges |
| `limit`, `cursor` | `limit` default 50, max 200; `cursor` wraps Whalebone's `scroll` |

### Response

```json
{ "data": {
    "familyId": "FAM1024", "source": "DEVICE_APIS",
    "range": { "days": 30, "from": "2026-11-10T00:00:00+05:30",
               "to": "2026-12-10T11:30:00+05:30", "granularity": "ROLLING_DAYS" },
    "members": [
      { "memberId": "MEM-0002",
        "counts": { "total": 44, "threats": 14, "scamLinks": 3, "content": 27, "ads": 0,
                    "byCategory": [ { "key": "GAMBLING", "count": 18 }, { "key": "SOCIAL_MEDIA", "count": 9 } ],
                    "byApp": [ { "key": "tiktok", "count": 5 } ] },
        "events": [
          { "eventId": "ev-91023", "category": "THREATS", "occurredAt": "2026-12-06T19:44:00+05:30",
            "domain": "parcel-fee-refund.top", "threatType": "PHISHING", "contentCategory": null,
            "appId": null, "sourceChannel": null, "outcome": "BLOCKED", "blockedBy": null,
            "isThreat": true, "narrative": "Tried to charge her card for a fake parcel fee", "seen": false },
          { "eventId": "ev-91031", "category": "CONTENT", "occurredAt": "2026-12-06T21:10:00+05:30",
            "domain": "casino.example", "threatType": null, "contentCategory": "GAMBLING",
            "appId": null, "sourceChannel": null, "outcome": "BYPASSED", "blockedBy": ["CONTENT_TYPE"],
            "isThreat": false, "narrative": null, "seen": false } ] } ],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ==" },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Activity fetched", "statusCode": 200,
  "errors": null }
```

**Four limitations surfaced in the contract rather than hidden**

| Field | Reality |
|---|---|
| `range.granularity` | `/events/search` and `/urlevents/search` take **`days=N` only**. A calendar month is not expressible; `ROLLING_DAYS` tells the UI to label it "last 30 days". `CALENDAR` only when the data came solely from `/content/search`, which does take a real range. |
| `sourceChannel` | The SMS / WhatsApp / browser origin. Returns `UNKNOWN` until `url-events-api.yaml` arrives (**W-1**). The field exists now so no contract change is needed then. |
| `narrative` | "What it tried" — from the **BEFE** copy store, not Whalebone. `null` when no template matches. |
| `counts.content` / `.ads` | From `/content/*`, **due 18 Dec 2026**. Returns **`501 SH-50100`** until then, not `0` — a zero is indistinguishable from "nothing was blocked". `THREATS` and `SCAM_LINKS` work now. |

`outcome: BYPASSED` means a block was circumvented; `blockedBy` says what matched (incl. `DENY_LIST` for the family's own list); `isThreat` explains how one event can appear under both Device Safety and Parental Control. Whalebone counts a record once in `total` **and** once per content type, so per-type counts can legitimately exceed `total`. `nextCursor` is `null` on the last page.

---

## 7. `POST /v1/protection/website-lists` — family-scoped, admin only

### Request

```json
{ "familyId": "FAM1024", "memberId": "MEM-0001",
  "deny":  [ { "domain": "teenpatti-gold.co", "listed": true  } ],
  "allow": [ { "domain": "oldsite.example",   "listed": false } ] }
```

| Field | Req | Notes |
|---|---|---|
| `familyId` | ✓ | The family whose lists are changing |
| `memberId` | — | The member making the change (the family admin), for the audit record |
| `allow` / `deny` | — | `{domain, listed}` — `listed: true` adds, `false` removes; BEFE merges onto the current list |

No `REPLACE`: on a list the whole family shares, replace is a lost update waiting to happen. A manage-list screen already holds the current list from the read, so it sends the difference.

### Response

```json
{ "data": {
    "familyId": "FAM1024", "scope": "FAMILY",
    "appliesTo": "Every member of the family - Whalebone has no per-member list",
    "allow": [ { "domain": "khanacademy.org", "addedAt": "2026-11-02T08:00:00+05:30",
                 "addedByMemberId": "MEM-0001" } ],
    "deny":  [ { "domain": "teenpatti-gold.co", "addedAt": "2026-11-20T21:30:00+05:30",
                 "addedByMemberId": "MEM-0001" } ] },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Lists updated", "statusCode": 200,
  "errors": null }
```

> **P-1, the one hard blocker.** Whalebone's `/whitelist` and `/blacklist` hang off the subscription and take **no `device_id`**. One list per family, applied to every device. The Figma shows these lists **on a member screen** — BEFE cannot deliver that and, unlike every other gap here, cannot fake it: there is no per-member dimension downstream to simulate against. So the contract returns **`scope: FAMILY`** and a BEFE-generated **`appliesTo`** in every response, as payload rather than documentation, to make it hard for a screen to imply otherwise. **Product must decide:** a family-level websites screen (recommended) or per-member with explicit "applies to everyone" copy.

`scope`, `appliesTo`, `addedAt` and `addedByMemberId` are **BEFE-owned** — Whalebone stores bare domains with no scope, timestamp or actor.

---

## 8. `POST /v1/protection/device-pairing`

```json
// request
{ "memberId": "MEM-0002", "action": "PAIR" }

// response
{ "data": { "memberId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
            "pairingToken": "wb-pair-7f3a9c2e-single-use",
            "expiresAt": "2026-12-10T11:45:00+05:30", "previousTokenInvalidated": true },
  "traceId": "a1f2c3d4-5e6f", "status": "SUCCESS", "message": "Pairing token issued", "statusCode": 200,
  "errors": null }
```

> **The Whalebone API key must never reach the handset.** It is a family-wide credential — on a rooted device it would expose and allow changes to every family's settings. BEFE calls `pair-app` server-side and returns only the short-lived single-use token. `previousTokenInvalidated: true` lets the UI warn before reissuing to a device that may still be waiting.

`PAIR` calls `POST …/pair-app` and returns `pairing_response.token`; a second `PAIR` invalidates the previous token. `UNPAIR` calls `…/unpair-app`, after which on-device features report as not enabled.

---

## 9. Error codes

| HTTP | Code | When |
|---|---|---|
| 400 | `SH-40001` | Validation — unknown feature or setting key, bad value, non-whole-hour schedule, or an unexpected field |
| 401 | `SH-40101` | Missing / invalid token |
| 403 | `SH-40301` | UCM may-manage failed, or a non-admin changing the lists |
| 404 | `SH-40401` | Circle or member not found |
| 404 | `SH-40402` | Member not provisioned at Whalebone — enable a feature first |
| 409 | `SH-40902` | Family device limit — Whalebone `TOO_MANY_RECORDS`. **The number is undocumented (W-3)** |
| 409 | `SH-40903` | Domain already on the other list |
| 429 | `SH-42901` | Per-MSISDN rate limit |
| 500 | `SH-50000` | Unexpected |
| 501 | `SH-50100` | Content / ad counts not released yet (due 18 Dec 2026) |
| 502 | `SH-50303` | Whalebone call failed |
| 504 | `SH-50401` | Downstream timeout |

A `404` from Whalebone on a **read** is never an error to the app — the member has simply never enabled anything.

---

## 10. BEFE → Whalebone wiring

| BEFE operation | Whalebone calls |
|---|---|
| `GET /family-overview` | `GET /subscriptions/{familyId}/devices/protection-status` (Summary API) **or** `GET /subscriptions/{familyId}/devices` (fallback, tags only) |
| `GET /member-status` | per requested feature, in parallel: `GET …/filter` (`threats[]` + `contents[]`), `GET …/applications`, `GET …/scheduled-filter` |
| `POST /member-settings` — `enabled` | `GET`+`PUT /devices/{msisdn}` (tags); `POST /devices` (+ lazy `POST /subscriptions`) on first enable |
| `POST /member-settings` — `threats`/`content-filter`/`ads` keys | `GET`+`PUT …/filter` |
| `POST /member-settings` — `apps` keys | `GET`+`PUT …/applications` |
| `POST /member-settings` — `schedule` | `PUT …/scheduled-filter` (+`GET` only to merge) |
| `GET /blocked-activity` | `/events/search` · `/urlevents/search` · `/content/search` · `/content/stats` |
| `POST /website-lists` | `GET`+`PUT …/whitelist` and/or `…/blacklist` |
| `POST /device-pairing` | `POST …/pair-app` / `…/unpair-app` |
| *(not Layer-3)* member removal | `DELETE /devices/{msisdn}` — the only call that stops billing |
| *(not app-facing)* pack cancellation | `DELETE /subscriptions/{familyId}` — irreversible |

The key/group → Whalebone-object map is **BEFE-owned and versioned**: the app sends stable `key`s, and renaming or adding downstream threat/content types is a BEFE map change, not an app release. The full binding and call budget are in `BEFE-Protection-Flow-and-API-Binding.md`.

---

## 11. Open items

See `BEFE-Protection-HLD-LLD.md` §12 for the full table. The ones that touch this contract:

- **P-1** — per-member websites are impossible downstream (§7). **Blocker.** No contract change fixes it; it is a product/design decision, and `scope`/`appliesTo` are in the payload so the screen cannot mislead.
- **P-3** — Ad Blocking: own feature, or a sub-feature of Device Safety. No contract change either way — `feature` is an enum and settings are generic.
- **D-1** — sign-off on the key/group → Whalebone map, including that "malware / scam sites" are **threat types** on the Device Safety side of `/filter`, not Parental Control content types.
- **W-1/W-2/W-3** — Whalebone owes the url-events spec (`sourceChannel`), the `/events/search` field list, and the device-limit number behind `409 SH-40902`.
- **W-4** — Whalebone's create-on-conflict semantics, which gate dropping the first-enable provisioning pre-flight.
- **Device Management auth is unverified** — `Wb-Access-Key`/`Wb-Secret-Key` is confirmed for Events/Content only and assumed for Device Management; `apidocs.whalebone.io` was unreachable from the build environment.

## 12. Change log

| Version | Date | Change |
|---|---|---|
| 4.0 | 2026-12-10 | Re-shaped for the app. URLs moved from a single `/protection` (+`include`) to six descriptive `/v1/protection/{resource}` endpoints with the feature as a property/enum, not a path segment. `family-overview`, `member-status` and `blocked-activity` unified on one `{familyId, source, members[]}` envelope — activity now grouped per member. Member settings collapsed to a generic `settings[]` of `{key, label, group, isEnabled, options}` rendered by `group`, replacing the nested `filter/apps/schedule` tree; `value` → `isEnabled`; `type`/`editable` dropped. The settings write became one batched body `{familyId, members:[{memberId, features:[{featureName, enabled?, settings:[{key, isEnabled}]}]}]}`; `website-lists` carries `familyId` + the acting `memberId`. Identifiers standardised to `familyId`/`memberId` (was `membershipId`). Dropped from read responses: `catalogueVersion`, `generatedAt`, `friendlyName`, `provisioned`, `billable`, feature `status`, `inactivityReason`; `blockedCount30d` → `blockedCount`. **Consent removed end to end** (endpoint, fields, `412`) — the Whalebone collection has no consent call. Validator extended; all examples still conform and `x-nullable` is regenerated from them. |
| 3.0 | 2026-12-07 | One write idiom (array of `{subject, desiredState}`); two protection writes merged into `POST /protection`; consent split into `POST /protection/consent`; `REPLACE` removed from lists; `x-nullable` added, derived from examples; all enums documented; whole-hour schedule enforced by pattern. 6 operations. |
| 2.0 | 2026-12-07 | Rewrite: 12 → 6 operations. Fixed the `include` schema defect; unified the three settings writes with `PARTIAL` reporting; added BEFE-owned lifecycle/consent; added ETag + `blockedOnly`; `501` for unreleased content endpoints. |
| 1.0 | 2026-12-04 | Initial Layer-3 contract — 12 operations. |
