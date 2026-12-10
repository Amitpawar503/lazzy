# BEFE Protection — Flow & API Binding (App → Channel BE → Whalebone)

**Scope** Device Safety · Parental Control · Ad Blocking · Allow/Deny · Activity · Pairing · the family dashboard
**Swagger** `befe-swagger.json` v4.0 · **Design** `BEFE-Protection-HLD-LLD.md` · **Downstream** Whalebone Device Management `/3`, Events/Content `/2`, Airtel UCM

This document answers two questions the integration keeps raising:

> 1. Which BEFE API does what, and how does each one wire down to Whalebone?
> 2. For a single app action — "block this category", "turn on Device Safety", "open a member" — how many Whalebone calls does Channel BE actually make?

The short answers: the surface is **seven descriptive, feature-agnostic endpoints** (the feature is a property, not a URL segment); and **every read is one downstream call, every settings write is two, and nothing is three.**

---

## 1. The API surface — which API does what

Paths follow `/v1/{domain}/{resource}`. The feature (`DEVICE_SAFETY | PARENTAL_CONTROL | AD_BLOCKING`) is a **query param on reads and a body field on writes**, never part of the URL.

| BEFE API | What it does |
|---|---|
| `GET /v1/protection/family-overview` | Dashboard: every member and the on/off + status of each feature. |
| `GET /v1/protection/member-status` | One member: per-feature state plus a generic `settings[]` the UI renders. |
| `POST /v1/protection/member-settings` | Turn a feature on/off and/or change its settings, for one or more members. |
| `GET /v1/protection/blocked-activity` | Blocked events and counts across threats, scam links, content and ads. |
| `POST /v1/protection/website-lists` | Add/remove domains on the family allow / deny list. |
| `POST /v1/protection/device-pairing` | Issue or revoke the Whalebone app pairing token. |

**Content shape.** Reads and the write share one hybrid shape: flat typed fields at the top (`feature`, `enabled`, `status`, …) plus a generic `settings[]` of `{key, label, type, value, options}`. The UI binds `settings[]` by `type` and sends back `{key, value}`; adding a feature or a control needs **no contract change**. The feature-specific detail lives downstream, where BEFE maps each key onto the right Whalebone object (§3–§4).

---

## 2. The binding at a glance

Every app action, the BEFE API behind it, and the Whalebone calls it makes. **Calls** is the optimised count; **naïve** is the pre-flight-everything count the flows started from.

| # | App action | BEFE API | Whalebone | Calls | Naïve |
|---|---|---|---|---|---|
| 1 | Open the family dashboard | `GET /family-overview` | Summary API | **1** | 1 |
| 1b | …Summary API not live yet | `GET /family-overview` | `GET /subscriptions/{familyId}/devices` | **1** | 1+3n |
| 2 | Open a member (all features) | `GET /member-status?memberId` | `GET …/filter` + `…/applications` + `…/scheduled-filter` (parallel) | **≤3** | 4 |
| 3 | Open one feature | `GET /member-status?memberId&feature` | one matching `GET …` | **1** | 2 |
| 4 | Turn a feature ON / OFF (device exists) | `POST /member-settings {enabled}` | `GET device` + `PUT device` | **2** | 3–4 |
| 5 | Turn a feature ON the first time | `POST /member-settings {enabled:true}` | `POST device` (+ lazy `POST subscription` on `404`) | **1–3 once** | 4 |
| 6 | Change threats / categories / ad flag | `POST /member-settings {settings}` | `GET …/filter` + `PUT …/filter` | **2** | 3 |
| 7 | Change blocked apps | `POST /member-settings {settings:[blocked-apps]}` | `GET …/applications` + `PUT …/applications` | **2** | 3 |
| 8 | Change the schedule | `POST /member-settings {settings:[schedule]}` | `PUT …/scheduled-filter` (+ `GET` only if merging) | **1–2** | 3 |
| 9 | Change across objects in one call | `POST /member-settings {enabled + settings}` | see §5 | **≤4** | up to 9 |
| 10 | Read / change allow & deny lists | `POST /website-lists` | `GET`/`PUT` `…/whitelist`, `…/blacklist` | **2–4** | 2–4 |
| 11 | Blocked activity + counts | `GET /blocked-activity` | `/events`, `/urlevents`, `/content/search`, `/content/stats` | per source | — |
| 12 | Pair / unpair the app | `POST /device-pairing` | `POST …/pair-app` / `…/unpair-app` | **1** | 1 |

`n` = members in the family. Nothing in the steady state costs three calls.

**The rule that sets the count:** *never make a downstream call whose only purpose is to predict the next call's `404`.* `GET device`, `GET …/filter`, `GET …/applications` and `GET …/scheduled-filter` all return the same `404` when a member has never enabled anything, so a flow that opens with `GET device` just to check provisioning spends a round-trip to learn what the next call would say. BEFE drops that pre-flight; the per-resource `404` is the provisioning signal, mapped to `SH-40402`. The only surviving `GET device` is the feature toggle (#4), where the device `tags` array *is* the thing being read and modified — a real read-modify-write, not a probe.

---

## 3. The generic `settings[]` is what binds to downstream

This is the heart of the "flat for the UI, enhanced on the wire" design. The app sees one flat list of `{key, isEnabled}`; BEFE groups those keys by the Whalebone object that owns them and makes one read-modify-write per object. The UI renders each item by its `group` — `schedule` → time windows, `apps` → a multi-select driven by `options`, every other group → a plain on/off toggle — so a new control is a new `key` in an existing `group`, never a schema change.

| `feature` | setting `key` (examples) | `group` | Whalebone target | Call to apply |
|---|---|---|---|---|
| `DEVICE_SAFETY` | `enabled` (top-level) | — | device tag `device-safety` | `GET`+`PUT` device |
| `DEVICE_SAFETY` | `malware`, `phishing`, `cryptomining`, `c-and-c`, `spam`, `blacklist` | `threats` | `…/filter` → `threats[]` | `GET`+`PUT` `…/filter` |
| `PARENTAL_CONTROL` | `enabled` (top-level) | — | device tag `parental-control` | `GET`+`PUT` device |
| `PARENTAL_CONTROL` | `adult-content`, `gambling`, `social-media`, `games-and-streaming`, … | `content-filter` | `…/filter` → `contents[]` | `GET`+`PUT` `…/filter` |
| `PARENTAL_CONTROL` | `blocked-apps` (isEnabled = app ids) | `apps` | `…/applications` | `GET`+`PUT` `…/applications` |
| `PARENTAL_CONTROL` | `schedule` (isEnabled = windows) | `schedule` | `…/scheduled-filter` | `PUT` (+`GET` if merging) |
| `AD_BLOCKING` | `enabled` (top-level) | — | device tag `ad-blocking` | `GET`+`PUT` device |
| `AD_BLOCKING` | `advertisement` | `ads` | `…/filter` → `contents[advertisement]` | `GET`+`PUT` `…/filter` |

Two consequences fall straight out of this table:

- **The map is BEFE-owned and versioned.** The app never names a Whalebone content type or threat type; it sends a stable `key`. Renaming or adding downstream types is a BEFE map change, not an app release. This is where "while wiring to downstream we can enhance" happens.
- **One object, one round-trip — no matter how many keys.** Because `malware`, `adult-content` and `advertisement` all land in the same `…/filter` object (§4), a write that changes all three is still **one `GET …/filter` + one `PUT …/filter`**, not three.

---

## 4. Device Safety, Parental Control and Ad Blocking share one `/filter` object

Easy to miss, because the UI shows three services. Downstream, **threat types** (Device Safety), **content types** (Parental content filtering) and **`advertisement`** (Ad Blocking) are all fields of the same Whalebone object, `…/devices/{msisdn}/filter`:

```
GET /management/devices/{msisdn}/filter
{
  "threats":  [ {"malware": true}, {"phishing": true}, {"cryptomining": false}, … ],   ← Device Safety
  "contents": [ {"porn": true}, {"gambling": true}, {"games": false},                   ← Parental Control
                {"advertisement": true} ]                                                ← Ad Blocking
}
```

The Whalebone `PUT` is a **full replacement**: anything omitted from `contents` is set to *not blocked*. Send only the one key the user toggled and Whalebone would switch off adult-content filtering, every threat type and `advertisement` — one tap disabling three services. The `GET …/filter` before the `PUT …/filter` is what makes that unreachable. So two calls is the floor for any `/filter` change, and the ceiling for all of them together.

---

## 5. The multi-object write — why it is still ≤ 4, not 9

`POST /member-settings` can carry a feature toggle **and** a batch of `settings` that span several Whalebone objects. The naïve fan-out — pre-flight `GET device`, then `GET`+`PUT` per object — is up to nine downstream calls. The optimised engine makes at most four, because the keys map onto only four objects and `/filter` is shared:

| Keys present | Whalebone object | Calls |
|---|---|---|
| `enabled` | device (tags) | `GET`+`PUT` device = 2 |
| threat / category / `advertisement` keys | `…/filter` | `GET`+`PUT` = 2 |
| `blocked-apps` | `…/applications` | `GET`+`PUT` = 2 |
| `schedule` | `…/scheduled-filter` | `PUT` = 1 |

The objects are independent, so BEFE fans out in **parallel** and the app waits on the slowest, not the sum. Reporting is per change: `status: PARTIAL` with a `results[]` entry naming each `target` (a setting key, or `FEATURE` for the on/off change), because Whalebone has no transaction and a half-applied write must be told truthfully rather than rolled back.

---

## 6. Provisioning — the one flow that was genuinely over-calling

Turning a feature **on for the first time** is where the pre-flight pattern was real, and where the saving is real.

**Before** (pre-flight everything): `GET sub → 404`, `POST sub`, `GET device → 404`, `POST device` — four calls, two spent only to learn a `404` the following `POST` would surface anyway.

**After** (create, handle the conflict the create itself returns):
```
POST /devices {device_id, subscription_id, tags}
  └─ 2xx                        → done, 1 call
  └─ "subscription not found"   → POST /subscriptions, then retry the device create
```
The happy path once a family has ever enabled anything is a single `POST device`. Subscription creation is paid **lazily**, only when the device create says the subscription is missing, and only ever once per family.

> **One open dependency (register item W-4).** This assumes a `POST` to an already-existing subscription or device returns a distinguishable "already exists" response rather than duplicating or erroring opaquely. Whalebone's create-on-conflict semantics are not documented. Until confirmed, the `GET`-before-`POST` provisioning pre-flight stays as the safe version — correct, just one call heavier on the **first** enable only. It never affects the read and settings-write counts in §§2–5.

---

## 7. The family dashboard — already one call, and the fallback is one too

**Summary API live** — `GET …/subscriptions/{familyId}/devices/protection-status` returns every member, every feature and every status in **one call**. The BEFE contract is identical whether or not it is live; only `data.source` changes (`SUMMARY_API` vs `DEVICE_APIS`), so the app ships once and the improvement lands server-side.

**Fallback** — the dashboard is served from `GET /subscriptions/{familyId}/devices` **alone = 1 call**. That returns each member's tags, enough to show *which features are on*. It cannot return each feature's live *status*, so in fallback status is `UNKNOWN` ("status unavailable", never "off"). The per-member `/filter` + `/applications` + `/scheduled-filter` reads are **not** made for the dashboard — they belong to `GET /member-status` and are paid only when a member is opened. Fanning them out on the dashboard would be `1 + 3n` calls to produce a status the fallback cannot determine anyway.

| Dashboard | Downstream | Calls |
|---|---|---|
| Summary API live | Summary API | **1** |
| Fallback | `GET /subscriptions/{familyId}/devices` | **1** |
| Member detail (on open) | `/filter` + `/applications` + `/scheduled-filter` | **≤3** (fewer with `feature`) |

---

## 8. What v4 changes

**The contract does change — this is a new, breaking surface (v4.0):**
1. **URLs** move from a single `/protection` (+`include`) to six descriptive `/v1/protection/{resource}` endpoints. The feature leaves the URL and becomes a property/enum.
2. **Content** is flat + generic: a hybrid of flat typed fields and a generic `settings[]`, replacing the nested `services/filter/apps/schedule` tree. The UI binds generically; new controls need no schema change.
3. **One read shape.** `family-overview`, `member-status` and `blocked-activity` all return `{familyId, source, members[]}` — the dashboard is every member, member-status is the one requested member, activity is each member with its own `counts` + `events[]`. The app binds one envelope everywhere.
4. **Identifiers** are standardised to `familyId` and `memberId` across every request, path and response (no more `membershipId`).
5. **The settings write is one batched body:** `POST /member-settings {familyId, members:[{memberId, features:[{featureName, enabled?, settings:[{key, isEnabled}]}]}]}` — many members and many features in a single call. `website-lists` carries `familyId` + the acting `memberId` in its body.

**The wiring behaviour is unchanged and still optimised:**
- Reads = 1 downstream call, settings writes = 2, dashboard = 1, pairing = 1; multi-object writes ≤ 4 in parallel.

> **Two notes from the Whalebone collection (flows 1–11).**
> **Billing** — a device is billable from creation, with or without tags; turning every feature off (`tags: []`) does **not** stop billing. Only `DELETE /management/devices/{msisdn}` does. The BEFE surface has no "remove member / stop billing" endpoint yet — flag for a follow-up if the app needs it.
> **Consent** has no Whalebone call anywhere in the collection, so it is removed from this contract (v4.0); enabling a feature goes straight to `POST /member-settings`.
- No pre-flight `GET device`; the per-resource `404` → `SH-40402` is the provisioning signal.
- The services/filter/apps/schedule split still exists where it belongs — **downstream, inside Whalebone** — mapped from the generic `settings[]` keys by the BEFE map in §3. The app no longer sees it, and the call budget is managed in one place.

**Still needs a downstream answer** before the provisioning path (§6) can drop its remaining pre-flight: Whalebone's create-on-conflict semantics (register item **W-4**).
