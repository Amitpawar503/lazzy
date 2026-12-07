# Cross-check — every Whalebone downstream call against the BEFE layer

| | |
|---|---|
| **Checked against** | the Whalebone flow table, Summary API spec and Content API spec as supplied 2026-12-07 |
| **BEFE spec** | `befe-swagger.json` **v3.0** — 6 operations |
| **Verdict** | **All 19 downstream calls are wired.** No orphans, no BEFE operation calling something that is not in the table. |
| **But** | 2 enum mismatches that would have broken normalisation, 4 response fields BEFE was dropping, and 4 calls BEFE depends on that are **not in the supplied table at all** |

---

## 1. Coverage — downstream call → BEFE operation

| Flow | Downstream call | BEFE operation | Wired |
|---|---|---|---|
| 3.1 | `GET /management/devices/{MSISDN}` | `POST /protection` `services` — read half | ✅ |
| 3.2 | `PUT /management/devices/{MSISDN}` | `POST /protection` `services` — write half | ✅ |
| 4.1 | `GET /management/devices/{MSISDN}` | `POST /protection` `services` (enabled:false) — read half | ✅ |
| 4.2 | `PUT /management/devices/{MSISDN}` | `POST /protection` `services` (enabled:false) — write half | ✅ |
| 5 | `GET /subscriptions/{familyId}/devices/protection-status` **(Summary API)** | `GET /protection` → `source: SUMMARY_API` | ✅ |
| 5.1 | `GET /management/subscriptions/{familyId}/devices` | `GET /protection` → `source: DEVICE_APIS` | ✅ |
| 5.2 | `GET /management/devices/{MSISDN}/filter` | `GET /protection?include=FILTER` | ✅ |
| 5.3 | `GET /management/devices/{MSISDN}/applications` | `GET /protection?include=APPS` | ✅ |
| 5.4 | `GET /management/devices/{MSISDN}/scheduled-filter` | `GET /protection?include=SCHEDULE` | ✅ |
| 6.1 | `GET /events/search` | `GET /protection/activity?category=THREATS` | ✅ |
| 6.4 | `GET /urlevents/search` | `GET /protection/activity?category=SCAM_LINKS` | ✅ |
| 6.7 | `GET /management/devices/{MSISDN}/filter` | `GET /protection?include=FILTER`, and the pre-read of `POST /protection` `filter` | ✅ |
| 6.8 | `PUT /management/devices/{MSISDN}/filter` | `POST /protection` `filter` | ✅ |
| 6.9 | `GET /management/devices/{MSISDN}/applications` | `GET /protection?include=APPS`, and the pre-read of `POST /protection` `apps` | ✅ |
| 6.10 | `PUT /management/devices/{MSISDN}/applications` | `POST /protection` `apps` | ✅ |
| 6.11 | `GET /content/search` | `GET /protection/activity?category=CONTENT,ADS` (events) | ✅ |
| 6.12 | `GET /content/stats` | `GET /protection/activity?countsOnly=true` | ✅ |
| 7.1 | `GET /management/devices/{MSISDN}/scheduled-filter` | `GET /protection?include=SCHEDULE` | ✅ |
| 7.2 | `PUT /management/devices/{MSISDN}/scheduled-filter` | `POST /protection` `schedule` | ✅ |
| 8 | `GET .../whitelist` · `GET .../blacklist` | `GET /protection?include=LISTS` | ✅ |
| 9 | `DELETE /management/devices/{MSISDN}` | **not Layer-3** — circle member removal (Layer-1). The only call that stops billing | ✅ by design |

**No BEFE operation reads or writes anything outside this table**, with the four exceptions in §3.

---

## 2. Mismatches found, and fixed

### 2.1 Two feature names did not match — normalisation would have silently failed

The Summary API sends `dangerous-domains` and `application-blocking`. BEFE's enum had
`DANGEROUS_WEBSITES` and `APP_BLOCKING`.

Because BEFE maps unrecognised downstream values to `UNKNOWN` rather than failing, this would **not**
have thrown. Two of the five features would simply have reported `UNKNOWN` forever, and the view page
would have shown two permanently unknown rows with nothing in any log to explain it. Fixed to
`DANGEROUS_DOMAINS` and `APPLICATION_BLOCKING`.

| Whalebone | BEFE before | BEFE now |
|---|---|---|
| `dangerous-domains` | ❌ `DANGEROUS_WEBSITES` | ✅ `DANGEROUS_DOMAINS` |
| `scam-links` | ✅ | ✅ `SCAM_LINKS` |
| `content-filter` | ✅ | ✅ `CONTENT_FILTER` |
| `application-blocking` | ❌ `APP_BLOCKING` | ✅ `APPLICATION_BLOCKING` |
| `ad-blocking` | ✅ | ✅ `AD_BLOCKING` |
| *(none)* | `SCHEDULE` | `SCHEDULE` — **BEFE-only**, now labelled as such: Whalebone reports no feature status for schedules, so BEFE derives it from whether an entry exists |

### 2.2 Four `/content/search` fields were being dropped

The Content API returns more than BEFE was modelling. One of them matters a lot:

| Whalebone field | Status before | Now |
|---|---|---|
| `action` (`allow` / `block`) | **dropped** | `outcome: BLOCKED \| BYPASSED` |
| `blocked_by` (`content_type` / `app` / `blacklist`) | **dropped** | `blockedBy: [CONTENT_TYPE \| APP \| DENY_LIST]` |
| `threat` (boolean) | **dropped** | `isThreat` |
| `apps[]` per-app counts from `/content/stats` | **dropped** | `counts.byApp[]` |
| `content_types[]` counts from `/content/stats` | collapsed to one `content` total | `counts.byCategory[]` **and** the total |

**`action: allow` is the important one.** The spec defines it as *"a blocked domain was let through
(block bypassed)"*. That is the only signal anywhere in this integration that a protection control was
circumvented — exactly the thing a parent would want to know and a support agent would need. BEFE was
discarding it. It is now `outcome: BYPASSED`.

`blocked_by: blacklist` is the second useful one: it tells an admin that *their own deny list* caused a
block, rather than a content rule. Without it, "why was this blocked?" has no answer in the payload.

`threat: true` explains how one event can legitimately appear under both Device Safety and Parental
Control, instead of looking like double counting.

### 2.3 `501` was overstating the problem

BEFE returned `501 SH-50100` saying the content endpoints were "unreleased". They are now **fully
specified with an availability date: Friday 18 December 2026.** The error text now says so, and names
what still works meanwhile (`THREATS`, `SCAM_LINKS`). A client can show "available from 18 Dec"
instead of a generic unsupported error.

**This also resolves the discrepancy flagged in the collection.** The earlier flow table said 6.11 was
"a new endpoint, not available yet"; the Content API tab specified `/content/search` and
`/content/stats` in full. The supplied table settles it: **6.11 = `/content/search` (history),
6.12 = `/content/stats` (counts)**, both due 18 Dec. The collection is updated and the
"DISCREPANCY TO RESOLVE" note removed.

### 2.4 The feature-ACTIVE rules are now in the contract

The supplied spec gives the rules for when each feature is active, and they explain the one thing
most likely to be mis-built: **a service can be `enabled` while its feature is not `ACTIVE`.**
`enabled` comes from the device tag; `ACTIVE` needs DNS protection actually running on the phone
*plus* something configured to filter. `SCAM_LINKS` needs **two** layers — URL inspection *and* DNS
protection — so it alone can be inactive while everything looks on.

Those rules, and the four status meanings, are now in the spec description rather than left for
whoever implements the view page to infer.

---

## 3. BEFE depends on four calls that are **not in the supplied table**

Not errors — but all four need a one-line confirmation, because BEFE calls them and this table is the
authority.

| # | Call BEFE makes | Why BEFE needs it | Status in the supplied table |
|---|---|---|---|
| **1** | `PUT /management/subscriptions/{familyId}/whitelist` and `.../blacklist` | `POST /protection/lists` writes allow/deny entries | **Only `GET` is listed.** The table says *"Need decision if allow/deny list is used or not"*, and an earlier version carried *"Can you please add API"*. So the write may not exist yet |
| **2** | `POST /management/subscriptions` and `POST /management/devices` | Lazy provisioning — the first ENABLE creates the family then the device. This is where **billing starts** | **Absent** (flows 1–2 were in the earlier table, not this one). Assumed still valid |
| **3** | `POST .../pair-app` / `.../unpair-app` | `POST /protection/pairing` — and `inactivityReason: APP_NOT_PAIRED` depends on pairing existing | **Absent entirely** — no pairing flow in this table |
| **4** | `DELETE /management/subscriptions/{familyId}` | Pack cancellation | **Flow 10 is listed but empty** |

Items 1 and 3 are the ones that can block build: without the list `PUT`, `POST /protection/lists`
has nothing to call; without pairing, the on-device features can never report anything but inactive.

---

## 4. Confirmed correct — so nobody re-opens these

- **All 20 content types match exactly**, and BEFE already accepts unknown values as the spec requires
  ("New values may be added, so accept unknown ones").
- **Three documented `inactivity_reason` values** — `insufficient-permissions`,
  `content-filter-not-configured`, `app-filter-not-configured` — are all present. BEFE carries seven
  more (`DNS_NOT_RUNNING`, `VPN_NOT_ALLOWED`, `ACCESSIBILITY_NOT_RUNNING`, `APP_NOT_PAIRED`,
  `SERVICE_DISABLED`, `CONSENT_PENDING`, `UNKNOWN`), now **labelled in the spec as inferred** from the
  prose describing `blocked` status rather than from Whalebone's enum. They may never be emitted; the
  app must not depend on them.
- **`inactivity_reason` is null or omitted when active** — BEFE's `x-nullable` handling covers both.
- **90-day retention** on events and content records matches BEFE's `days` cap of 90.
- **`/events/search` `scroll=true`** and **`/content/search` `scroll_token`** are both wrapped by
  BEFE's single opaque `cursor`. Note the content token is **valid for 60 seconds** — BEFE must not
  hand a stale cursor back to the app, so cursors are short-lived by contract.
- **Per-family vs per-member** on `/events/search` (`subscription_id` or `device_id`) maps to
  `membershipId` present or omitted.
- **Counting rule** — a record counts once in `total` and once per content type and app, so per-type
  counts can exceed `total` — is documented on `ActivityCounts`.

## 5. Still-standing gaps, unchanged by this cross-check

| | |
|---|---|
| **Calendar month** | `/events/search` and `/urlevents/search` take `days=N` only, so "Blocked this month" is **not expressible** for threats and scam links. `/content/search` *does* take `timestamp_from`/`timestamp_to`, so from 18 Dec it is expressible for content and ads. `range.granularity` reports which applies — `ROLLING_DAYS` or `CALENDAR` |
| **W-1** | `url-events-api.yaml` is referenced as "sent as a file" but has not been supplied. `sourceChannel` (the SMS / WhatsApp / browser origin the Figma shows) returns `UNKNOWN` until it arrives |
| **W-2** | `/events/search` response fields are still undocumented in this table |
| **W-3** | Family device limit behind `TOO_MANY_RECORDS` still has no number |
| **P-1** | Allow/deny lists are family-level with no `device_id` — per-member website lists remain impossible. Compounded by §3 item 1: the write may not exist either |
| **Auth** | Device Management auth scheme still unverified — `Wb-Access-Key`/`Wb-Secret-Key` is confirmed for Events/Content only |
| **`/applications` response** | Still no documented field list, so whether app display names and icons come back, or only ids, is unknown |
