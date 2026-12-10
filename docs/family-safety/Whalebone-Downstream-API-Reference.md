# Whalebone Downstream API Reference — the APIs BEFE Protection consumes

| | |
|---|---|
| **Source of truth** | `Whalebone — Airtel Family Safety (flows 1–11).postman_collection.json` (the shared collection) |
| **What this is** | Every Whalebone endpoint BEFE Protection calls, with method, auth, request body and response shape, plus the BEFE v4.0 operation behind each |
| **Consumed by** | `BEFE-Protection-API-Contract-Confluence.md` · `BEFE-Protection-HLD-LLD.md` · `BEFE-Protection-Flow-and-API-Binding.md` |
| **Scope note** | The collection carries **no stored response examples**. Response shapes below are taken from the request contracts (what a PUT must send back verbatim) and the collection's own notes; anything Whalebone has not documented is called out as a **GAP** and must not be treated as confirmed. |

---

## 1. Hosts, auth and variables

Two base URLs — Device Management and Events/Content are **different hosts** with (assumed) different failure modes, so BEFE runs a separate circuit breaker per host.

| Variable | Value | Used for |
|---|---|---|
| `baseUrlDeviceMgmt` | `https://retail.apac-01.whalebone.io/3` | subscriptions, devices, filter, applications, scheduled-filter, whitelist, blacklist, pair-app |
| `baseUrlEvents` | `https://api.apac-01.whalebone.io/whalebone/2` | events, urlevents, content |
| `familyId` | e.g. `FAM1024` | the Whalebone **subscription** id = one Airtel family/circle |
| `msisdn` | e.g. `919812300002` | the Whalebone **device** id = one member's number |

**Authentication** — every call sends two headers:

```
Wb-Access-Key: <wbAccessKey>
Wb-Secret-Key: <wbSecretKey>
```

> The key pair is a **family-wide credential** and must never reach a handset. It lives only in the Channel BE credential proxy; BEFE calls Whalebone server-side. This is why app pairing (flow 11) exists — the app gets a single-use token, never the key.
>
> **Unverified (W-auth):** the collection confirms `Wb-Access-Key`/`Wb-Secret-Key` for the Events/Content host; for Device Management it is **assumed**. `apidocs.whalebone.io` was unreachable from the build environment. Confirm before go-live.

**Conventions that apply across endpoints**

- **Every `PUT` is a full replacement.** An omitted field is *cleared*, not left alone. BEFE therefore reads the complete object, merges the delta, and writes the complete object back (the read-modify-write engine). This is the single highest-severity trap in the integration.
- **Events take `days=N` only** — no `timestamp_from`/`timestamp_to`. A calendar month ("blocked this month") is not expressible; `days=30` is a rolling window. `scroll=true` pages results.
- **Identity:** subscription = family, device = member MSISDN. There is **no per-member dimension** on the family-level lists.

---

## 2. Endpoint catalogue

Grouped by the collection's 11 flows. "BEFE v4.0" names the app-facing operation that makes the call.

### Flow 1 — Create the family (subscription)

Creates the FAMILY only. No devices, no tags at purchase; the family itself is **not billed**.

#### 1.1 `GET /management/subscriptions/{familyId}` — does the family exist?
- **Host:** Device Management
- **Response:** `200` = family exists; `404` = not yet (→ create with 1.2).
- **BEFE v4.0:** provisioning pre-flight inside `POST /v1/protection/member-settings` on the first enable (kept pending **W-4**).

#### 1.2 `POST /management/subscriptions` — create the family
- **Body:**
  ```json
  { "subscription_id": "{{familyId}}" }
  ```
- **Notes:** family only, no devices/tags; not billed.
- **BEFE v4.0:** lazy `ensure-subscription` inside `POST /v1/protection/member-settings`.

### Flow 2 — First feature on (device does not exist yet)

Billing starts the moment the device is created, with or without tags — there is no separate billing call.

#### 2.1 `GET /management/devices/{msisdn}` — does the member have a device?
- **Response:** `404` = no device (→ create with 2.2); `200` = exists (use flow 3).
- **BEFE v4.0:** provisioning check inside `POST /v1/protection/member-settings`.

#### 2.2 `POST /management/devices` — create the device, feature on
- **Body:**
  ```json
  { "device_id": "{{msisdn}}", "subscription_id": "{{familyId}}", "tags": ["device-safety"] }
  ```
- **Notes:** **BILLING STARTS HERE.** `TOO_MANY_RECORDS` if the family device limit is reached (the number is undocumented — **W-3**). Airtel must first check in UCM that the admin may manage this member.
- **BEFE v4.0:** `POST /v1/protection/member-settings` with `enabled:true` on a never-provisioned member → `provisionedNow:true`, `billableNow:true`. Maps `TOO_MANY_RECORDS` → `409 SH-40902`.

### Flow 3 — Turn a feature ON (device already exists)

PUT replaces the whole device: an omitted `tags`, `name` or `friendly_name` is **cleared**, so resend all of them.

#### 3.1 `GET /management/devices/{msisdn}` — read tags, name, friendly_name
- **Response shape (from the PUT contract):**
  ```json
  { "device_id": "919812300002", "subscription_id": "FAM1024",
    "tags": ["device-safety"], "name": "...", "friendly_name": "...", "billable": true }
  ```
  *(`billable` is tracked by the collection as a captured variable; confirm presence/field name with Whalebone — the collection stores no response example.)*
- **BEFE v4.0:** the read half of the tag read-modify-write in `POST /v1/protection/member-settings`.

#### 3.2 `PUT /management/devices/{msisdn}` — add a tag
- **Body (everything from 3.1, plus the new tag):**
  ```json
  { "device_id": "{{msisdn}}", "subscription_id": "{{familyId}}",
    "tags": ["device-safety", "ad-blocking"],
    "name": "{{currentName}}", "friendly_name": "{{currentFriendlyName}}" }
  ```
- **Notes:** FULL REPLACEMENT — `name`/`friendly_name` must be resent or they are cleared. Tag-driven feature switching (Whalebone Requirements No. 6) is **in development**.
- **BEFE v4.0:** `POST /v1/protection/member-settings` with `enabled:true` on an existing device. Tags: `device-safety`, `parental-control`, `ad-blocking`.

### Flow 4 — Turn a feature OFF

Removing a tag switches the feature off downstream (in development, Req. No. 6): `device-safety` → threat types not blocked; `parental-control` → **schedule DELETED**, content types (except advertisement) not blocked, apps not blocked; `ad-blocking` → advertisement not blocked. Settings are **not** restored on re-enable.

#### 4.1 `GET /management/devices/{msisdn}` — read current device
- **BEFE v4.0:** read half of the disable read-modify-write.

#### 4.2 `PUT /management/devices/{msisdn}` — remove a tag
- **Body:**
  ```json
  { "device_id": "{{msisdn}}", "subscription_id": "{{familyId}}",
    "tags": [], "name": "{{currentName}}", "friendly_name": "{{currentFriendlyName}}" }
  ```
- **Notes:** send `"tags": []` if no feature is left. **The device stays provisioned and stays BILLABLE with `tags: []`.** Only `DELETE device` (9.1) stops billing.
- **BEFE v4.0:** `POST /v1/protection/member-settings` with `enabled:false` → `billableNow:true`, message "schedule cleared downstream" when parental-control is removed.

### Flow 5 — Family view page

Preferred: the Summary API, one call per family — **in development**. Fallback until then: 5.2 for members+tags, then 5.3–5.5 per member (cost `1 + 3n`).

#### 5.1 `GET /management/subscriptions/{familyId}/devices/protection-status` — Summary API *(IN DEVELOPMENT)*
- **Response (per the Summary API note; CONFIRM):** for each member, the features on, and each feature's status (active / blocked / not-configured / disabled) + `inactivity_reason`.
- **Notes:** expect `404` until Whalebone ships it. Path taken from the note — confirm when delivered.
- **BEFE v4.0:** `GET /v1/protection/family-overview` → `source: SUMMARY_API`.

#### 5.2 `GET /management/subscriptions/{familyId}/devices` — fallback: members + tags
- **Response:** members and their tags (which features are ON); does **not** return the features under each feature.
- **BEFE v4.0:** `GET /v1/protection/family-overview` → `source: DEVICE_APIS`.

#### 5.3 `GET /management/devices/{msisdn}/filter` — per member
- Blocked threat types (Device Safety), content types (content filtering) and `advertisement` (Ad Blocking). Same object as 6.7.
- **BEFE v4.0:** part of `GET /v1/protection/member-status`.

#### 5.4 `GET /management/devices/{msisdn}/applications` — per member
- Blocked apps. Same object as 6.9.
- **BEFE v4.0:** part of `GET /v1/protection/member-status`.

#### 5.5 `GET /management/devices/{msisdn}/scheduled-filter` — per member
- Content-filter schedules. Same object as 7.1.
- **BEFE v4.0:** part of `GET /v1/protection/member-status`.

### Flow 6 — Feature details

#### 6.1 `GET /events/search?device_id={msisdn}&days=30&scroll=true` — dangerous websites blocked
- **Host:** Events. Swap `device_id` for `subscription_id={familyId}` for the whole family. `scroll=true` for more than one page.
- **GAP (W-2):** only `days=N` is documented (no `timestamp_from/to`), and the **response schema is undocumented**.
- **BEFE v4.0:** `GET /v1/protection/blocked-activity`, category `THREATS`.

#### 6.4 `GET /urlevents/search?device_id={msisdn}&days=30` — scam links blocked
- **Host:** Events. Up to 90 days back; repeat `device_id` for up to 50 members.
- **GAP (W-1):** `url-events-api.yaml` was never supplied — response schema and the source channel (SMS / WhatsApp / browser) are unconfirmed.
- **BEFE v4.0:** `GET /v1/protection/blocked-activity`, category `SCAM_LINKS`; `sourceChannel` returns `UNKNOWN` until W-1 lands.

#### 6.7 `GET /management/devices/{msisdn}/filter` — content filtering read
- **Response:** the COMPLETE lists of threat types and content types with blocked status.
  ```json
  { "threats":  [ { "type": "malware", "blocked": true }, … ],
    "contents": [ { "content_type": "porn", "blocked": true },
                  { "content_type": "advertisement", "blocked": true }, … ] }
  ```
  *(shape mirrors the 6.8 PUT body, which must round-trip what 6.7 returns)*
- **BEFE v4.0:** part of `GET /v1/protection/member-status` (groups `threats`, `content-filter`, `ads`).

#### 6.8 `PUT /management/devices/{msisdn}/filter` — content filtering change
- **Body (minimal example — replace with the complete edited lists from 6.7):**
  ```json
  { "threats":  [ { "type": "malware", "blocked": true },
                  { "type": "phishing", "blocked": true } ],
    "contents": [ { "content_type": "porn", "blocked": true },
                  { "content_type": "gambling", "blocked": true },
                  { "content_type": "advertisement", "blocked": true },
                  { "content_type": "games", "blocked": false } ] }
  ```
- **Notes:** **FULL REPLACEMENT** — any threat or content type left out becomes NOT blocked, including the device-safety threat types and `advertisement`. Always send both complete lists.
- **BEFE v4.0:** `POST /v1/protection/member-settings` — keys in groups `threats` / `content-filter` / `ads`. Three features share this one object.

#### 6.9 `GET /management/devices/{msisdn}/applications` — app blocking read
- **Response:** the whole app catalogue with each app's blocked status.
- **GAP:** response field list undocumented — unknown whether display names/icons are returned or ids only; no paging/search. BEFE sources names/icons from its own catalogue.
- **BEFE v4.0:** part of `GET /v1/protection/member-status` (group `apps`).

#### 6.10 `PUT /management/devices/{msisdn}/applications` — app blocking change
- **Body:**
  ```json
  { "applications": ["tiktok", "instagram"] }
  ```
- **Notes:** send EVERY app that should be blocked — apps not listed become UNBLOCKED. App ids must exist in the 6.9 catalogue.
- **BEFE v4.0:** `POST /v1/protection/member-settings` — `key: blocked-apps`, group `apps`, `isEnabled` = the array of app ids.

#### 6.11 `GET /content/search?subscription_id={familyId}&device_ids={msisdn}&limit=50` — blocked count & history *(NOT AVAILABLE YET)*
- **Host:** Events.
- **DISCREPANCY:** the latest flow table says "new endpoint — not available yet", while an earlier Content API tab specified `/content/search` + `/content/stats` with full parameters and a response schema due **Fri 18 Dec 2026**. Built from that earlier spec; expected to fail until Whalebone confirms which is correct.
- **BEFE v4.0:** `GET /v1/protection/blocked-activity`, categories `CONTENT`/`ADS` → returns `501 SH-50100` until released.

#### 6.11b `GET /content/stats?subscription_id={familyId}&device_ids={msisdn}&content_types=advertisement` — counts *(NOT AVAILABLE YET)*
- Counts per content type and per app; `content_types=advertisement` gives the Ad Blocking count.
- **Counting rule:** a record counts once in `total` and once under EACH of its content types and apps, so per-type counts can exceed `total`.
- **BEFE v4.0:** feeds `counts` in `GET /v1/protection/blocked-activity`.

### Flow 7 — Content filter schedule

Whole hours only. A schedule applies ONLY to content types switched on in `/filter` (6.8). Turning Parental Control off DELETES the schedules.

#### 7.1 `GET /management/devices/{msisdn}/scheduled-filter`
- Current schedules per content type.
- **BEFE v4.0:** part of `GET /v1/protection/member-status` (group `schedule`).

#### 7.2 `PUT /management/devices/{msisdn}/scheduled-filter`
- **Body:**
  ```json
  { "contents": [
      { "content_type": "games",
        "blocking_schedule": { "mon": [ { "start": "20:00", "end": "23:00" } ] } } ] }
  ```
- **Notes:** whole hours only (`HH:00`); schedule only on content types blocked in `/filter`; off-then-on does not restore it.
- **BEFE v4.0:** `POST /v1/protection/member-settings` — `key: schedule`, group `schedule`, `isEnabled` = array of windows `{category, days, startTime, endTime}` (BEFE maps days/times to the `blocking_schedule` shape).

### Flow 8 — Allow and deny lists (family level ONLY)

Lists apply **per family** — to every device. No per-device list exists. (Aligned with Surili; open decision whether lists are used at all.)

#### 8.1 `GET /management/subscriptions/{familyId}/whitelist` — allow list
#### 8.2 `GET /management/subscriptions/{familyId}/blacklist` — deny list
- **Response shape (from the PUT contract):** `{ "domains": ["…"] }`
- **BEFE v4.0:** read behind `POST /v1/protection/website-lists`.

#### 8.3 `PUT /management/subscriptions/{familyId}/whitelist`
#### 8.4 `PUT /management/subscriptions/{familyId}/blacklist`
- **Body:**
  ```json
  { "domains": ["teenpatti-gold.co", "casino.example"] }
  ```
- **Notes:** send the COMPLETE list — read 8.1/8.2 first and merge, or entries are lost.
- **BLOCKER (P-1):** the Figma shows allow/deny **per member**; downstream there is only a family list. BEFE returns `scope: FAMILY` + `appliesTo` so the UI cannot imply per-member.
- **BEFE v4.0:** `POST /v1/protection/website-lists` (read-modify-write per list).

### Flow 9 — Remove a member

#### 9.1 `DELETE /management/devices/{msisdn}`
- Removes the device and all its settings. **Billing for this device stops** — this is the **ONLY** way to stop billing; "disable all features" (flow 4) does not.
- **BEFE v4.0:** **not a Layer-3 Protection operation.** Driven by removing the member from the circle (Layer-1). The Protection surface has no endpoint for it (flagged for follow-up).

### Flow 10 — Family unsubscribes *(DESTRUCTIVE)*

#### 10.1 `DELETE /management/subscriptions/{familyId}` *(IRREVERSIBLE)*
- Deletes the family and ALL data — every device, settings, both lists, blocking history. Re-subscribing starts from scratch.
- **BEFE v4.0:** **not app-facing.** Driven by pack cancellation in billing; gate behind explicit confirmation. Never used to "reset" a family.

### Flow 11 — App pairing (Airtel backend only)

Called server-side so the API key never reaches the phone; tokens are **single use**.

#### 11.1 `POST /management/devices/{msisdn}/pair-app`
- **Body:** `{}`
- **Response:** `pairing_response.token` for this device. A new PAIR invalidates the previous token.
- **BEFE v4.0:** `POST /v1/protection/device-pairing` with `action: PAIR` → returns `pairingToken`, `previousTokenInvalidated`.

#### 11.2 `POST /management/devices/{msisdn}/unpair-app`
- **Body:** `{}`
- Removes the app pairing at Whalebone.
- **BEFE v4.0:** `POST /v1/protection/device-pairing` with `action: UNPAIR`.

---

## 3. BEFE v4.0 → Whalebone map (reverse index)

| BEFE v4.0 operation | Whalebone calls | Flow |
|---|---|---|
| `GET /family-overview` | `…/devices/protection-status` **or** `…/{familyId}/devices` | 5.1 / 5.2 |
| `GET /member-status` | `…/filter` + `…/applications` + `…/scheduled-filter` (parallel) | 5.3–5.5, 6.7, 6.9, 7.1 |
| `POST /member-settings` — `enabled` | `GET`+`PUT …/devices/{msisdn}`; `POST subscription`/`POST device` on first enable | 1–4 |
| `POST /member-settings` — `threats`/`content-filter`/`ads` | `GET`+`PUT …/filter` | 6.7, 6.8 |
| `POST /member-settings` — `apps` | `GET`+`PUT …/applications` | 6.9, 6.10 |
| `POST /member-settings` — `schedule` | `GET`(merge)+`PUT …/scheduled-filter` | 7.1, 7.2 |
| `GET /blocked-activity` | `/events/search` · `/urlevents/search` · `/content/search` · `/content/stats` | 6.1, 6.4, 6.11, 6.11b |
| `POST /website-lists` | `GET`+`PUT …/whitelist` and/or `…/blacklist` | 8.1–8.4 |
| `POST /device-pairing` | `…/pair-app` / `…/unpair-app` | 11.1, 11.2 |
| *(not Layer-3)* member removal | `DELETE …/devices/{msisdn}` — stops billing | 9.1 |
| *(not app-facing)* pack cancellation | `DELETE …/subscriptions/{familyId}` — irreversible | 10.1 |

---

## 4. Gaps and open items (from the collection)

| Ref | Item | Effect on BEFE |
|---|---|---|
| **Summary API** | `…/devices/protection-status` is in development; path unconfirmed. | `GET /family-overview` runs the `DEVICE_APIS` fallback until it ships; contract identical, only `source` changes. |
| **W-1** | `url-events-api.yaml` (scam links) never supplied — response schema and source channel unknown. | `blocked-activity` `sourceChannel` = `UNKNOWN`; scam-link detail ships degraded. |
| **W-2** | `/events/search` response schema undocumented; `days=N` only. | Field mapping inferred; `range.granularity = ROLLING_DAYS` (no calendar month). |
| **W-3** | Family device-limit number undocumented (`TOO_MANY_RECORDS`). | `409 SH-40902` carries no user-actionable number. |
| **W-4** | Create-on-conflict semantics for `POST subscription`/`POST device` undocumented. | Keeps the one provisioning pre-flight on the first enable. |
| **6.9 apps** | `/applications` response fields undocumented (names/icons vs ids); no paging/search. | BEFE sources `label`/`iconUrl` from its own catalogue. |
| **6.11 content** | Discrepancy: "not available yet" vs an earlier spec due 18 Dec 2026. | `CONTENT`/`ADS` return `501 SH-50100` until confirmed. |
| **Auth** | `Wb-Access-Key`/`Wb-Secret-Key` confirmed for Events/Content; assumed for Device Management. | Verify before go-live. |
| **P-1** | Per-member allow/deny lists impossible — family-level only. | `website-lists` returns `scope: FAMILY` + `appliesTo`. **Blocker** for the Websites screen. |

---

## 5. Billing rules (stated by the collection, not inferred)

1. The **family/subscription is not billed**; a **device is billable from creation**, with or without tags (flow 2).
2. Turning every feature off (`tags: []`) leaves the device **provisioned and still billable** (flow 4).
3. **`DELETE device` (9.1) is the only call that stops billing.** No protection toggle does.
4. `DELETE subscription` (10.1) wipes the family entirely and is irreversible.
