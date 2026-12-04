# Whalebone — Missing Params / Fields, API by API

Only the gaps. `REQ` = missing request parameter, `RES` = missing response field.
**Last updated** 4 Dec 2026.

---

## Device Management — `https://retail.apac-01.whalebone.io/3`

### 1. `GET /management/devices/{MSISDN}`
Returns: `device_id`, `subscription_id`, `tags[]`, `name`, `friendly_name`, `billable`

| | Missing | Needed for |
|---|---|---|
| RES | `tags[].enabled_at` (per-tag timestamp) | "Mom · **Since 13 Oct**" |
| RES | `tags[].enabled_by` (actor MSISDN) | "**Turned on by Vaibhav**" |
| RES | `consent_status` | "Not turned on · **Send request**" |

### 2. `PUT /management/devices/{MSISDN}`

| | Missing | Needed for |
|---|---|---|
| REQ | partial / PATCH update — **full replacement only** | forces a GET+merge before every write; omitting `tags`, `name` or `friendly_name` clears them |

### 3. `POST /management/devices`

| | Missing | Needed for |
|---|---|---|
| REQ | consent / acceptance field | "Each person accepts on their own phone" |

### 4. `GET /management/subscriptions/{familyId}/devices`

| | Missing | Needed for |
|---|---|---|
| RES | `enabled_at`, `enabled_by`, `consent_status` per device | same three as #1, for the circle list |

### 5. `GET /management/subscriptions/{familyId}/devices/protection-status` — **Summary API (not shipped)**
Returns: `devices[].device_id`, `services[{name, status, features[{name, status, inactivity_reason}]}]`

| | Missing | Needed for |
|---|---|---|
| REQ | `device_id` filter | fetch one member without pulling the whole family |
| RES | `services[].enabled_at` | "On for Dad **since 16 Oct**" |
| RES | `services[].enabled_by` | "Turned on by Vaibhav" |
| RES | `features[].last_checked_at` | how stale the `[Working]` badge is |

### 6. `GET` / `PUT /management/devices/{MSISDN}/filter`
Returns: `threats[]`, `contents[]` with blocked status

| | Missing | Needed for |
|---|---|---|
| RES | **threat-type catalogue values are undocumented** — no enum list supplied | rendering the Device Safety threat switches |
| REQ | `PUT` is full replacement — no delta | any omitted threat/content type becomes unblocked, incl. `advertisement` |
| — | no UI-category grouping (7 UI toggles vs 20 content types) | Airtel-side map; not Whalebone's to add |

### 7. `GET` / `PUT /management/devices/{MSISDN}/applications`

| | Missing | Needed for |
|---|---|---|
| RES | **no documented field list at all** | unknown whether app name/icon/category are returned |
| RES | `app_display_name`, icon | the app list is unrenderable with bare ids (`tiktok`) |
| REQ | paging / search | catalogue is large (~300 apps); whole list every call |
| REQ | `PUT` is full replacement — no delta | apps not listed become unblocked |

### 8. `GET` / `PUT /management/devices/{MSISDN}/scheduled-filter`

| | Missing | Needed for |
|---|---|---|
| — | **nothing material** | whole-hours-only is a rule, not a missing param |

### 9. `GET` / `PUT /management/subscriptions/{familyId}/whitelist` \| `/blacklist`

| | Missing | Needed for |
|---|---|---|
| REQ | **`device_id` — per-member scope does not exist** | Figma shows "Blocked websites (3)" / "Always allowed" **per member**. ⛔ **Hard blocker** — cannot be simulated |
| RES | `added_at` | list entry timestamps |
| RES | `added_by` | who added the domain |

---

## Events / URL events / Content — `https://api.apac-01.whalebone.io/whalebone/2`

### 10. `GET /events/search` — dangerous websites (Device safety)
Documented params: `device_id`, `subscription_id`, `days`, `scroll`

| | Missing | Needed for |
|---|---|---|
| RES | **entire response schema undocumented** — "list of blocked dangerous websites", no field list | mapping `domain`, `timestamp`, `device_id`, threat class |
| REQ | `timestamp_from` / `timestamp_to` — **only `days=N` is documented** | "**Blocked this month**" is a calendar range; `days` cannot express it |
| RES | source channel (SMS / WhatsApp / browser) | "Where it came from: **An SMS**" |
| RES | threat narrative | "**What it tried**: Charge her card for a fake parcel fee" |

### 11. `GET /urlevents/search` — scam links (Device safety)

| | Missing | Needed for |
|---|---|---|
| — | **THE ENTIRE SPECIFICATION** — `url-events-api.yaml` was promised as a file and never supplied | everything below is unconfirmable |
| RES | `domain`, `timestamp`, `device_id` | the blocked scam-link list |
| RES | source channel | "Scam link **in SMS** · 19 Oct" |
| REQ | `timestamp_from` / `timestamp_to` — only `device_id` + `days` documented | calendar-month ranges |

### 12. `GET /content/search` — content & ads *(live 18 Dec 2026)*
Returns: `scroll_token`, `records[]{timestamp, device_id, domain, content_types[], apps[], action, blocked_by[], threat}`

| | Missing | Needed for |
|---|---|---|
| RES | threat narrative | "What it tried" |
| — | request params are **complete** (`subscription_id`, `device_ids`, `timestamp_from/to`, `content_types`, `apps`, `limit`, `scroll_token`) | — |

### 13. `GET /content/stats` — counts *(live 18 Dec 2026)*

| | Missing | Needed for |
|---|---|---|
| — | **nothing** | `total`, `content_types[]`, `apps[]` cover the tiles |

### 14. `POST /management/devices/{MSISDN}/pair-app` \| `/unpair-app`

| | Missing | Needed for |
|---|---|---|
| — | **nothing** | `pairing_response.token` is sufficient |

---

## Not an API gap, but undocumented

| Item | Needed for |
|---|---|
| **Family device limit — the number** (exceeding → `TOO_MANY_RECORDS`) | the "you can add up to N" message and the `409` copy |

---

## Summary

| API | Status |
|---|---|
| `/urlevents/search` | ⛔ **no spec at all** |
| `/events/search` | ⛔ **no response schema**; `days` only, no date range |
| `whitelist` / `blacklist` | ⛔ **no `device_id`** — per-member impossible |
| `/applications` | ⚠️ no documented field list; no paging; full-replace only |
| `/devices`, `/devices/{MSISDN}` | ⚠️ no `enabled_at` / `enabled_by` / `consent_status` |
| Summary API | ⚠️ no `device_id` filter, no `enabled_at` / `enabled_by` (+ not shipped) |
| `/filter` | ⚠️ threat catalogue undocumented; full-replace only |
| `/scheduled-filter` | ✅ complete |
| `/content/search`, `/content/stats` | ✅ complete *(not live until 18 Dec 2026)* |
| `pair-app` / `unpair-app` | ✅ complete |
