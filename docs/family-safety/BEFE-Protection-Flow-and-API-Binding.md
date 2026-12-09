# BEFE Protection — Flow & API Binding (App → Channel BE → Whalebone)

**Scope** Device Safety · Parental Control · Ad Blocking · Allow/Deny · Activity · the Summary (view) page
**Swagger** `befe-swagger.json` v3.1 · **Design** `BEFE-Protection-HLD-LLD.md` · **Downstream** Whalebone Device Management `/3`, Events/Content `/2`, Airtel UCM

This document answers one question the integration keeps raising:

> For a single app action — "block this category", "turn on Device Safety", "open the settings screen" — how many Whalebone calls does Channel BE actually make, and can the count come down?

The short answer: **every read is one downstream call, every write is two, and nothing is three.** The flows that looked like three calls were pre-flighting a `GET device` to find out whether the device exists — a question the next call already answers with its own `404`. That pre-flight is removed. The rest of this doc is the per-flow binding that proves it.

---

## 1. The rule that sets the call count

**Never make a downstream call whose only purpose is to predict the next call's `404`.**

Whalebone has no "does this device exist?" endpoint that is cheaper than simply asking for the thing you want. `GET /management/devices/{msisdn}`, `GET …/filter`, `GET …/applications` and `GET …/scheduled-filter` **all return the same `404`** when the member has never enabled a service. So a settings flow that opens with `GET device` purely to check provisioning spends a round-trip to learn what the very next call would have told it.

BEFE drops that pre-flight. The per-resource call's own `404` is the provisioning signal, mapped to **`SH-40402` "member is not provisioned — enable a service first."** One consequence, stated so it is not a surprise: the provisioning check now happens *inside* the resource call, so a settings **write** on an unprovisioned device fails on the `GET …/filter` step with `SH-40402` rather than on a separate pre-check — same error, same HTTP status, one fewer call.

The only place `GET device` survives is the **service toggle**, and there it is not a pre-flight — the device's `tags` array *is* the thing being read and modified. That is a genuine read-modify-write, not a provisioning probe.

---

## 2. The binding at a glance

Every BEFE operation, the app action behind it, and the Whalebone calls it makes. **Calls** is the optimised count; **naïve** is the pre-flight-everything count the flows started from.

| # | App action | BEFE (Channel BE) | Whalebone | Calls | Naïve |
|---|---|---|---|---|---|
| 1 | Open family view page | `GET /protection` | Summary API | **1** | 1 |
| 1b | …Summary API not live yet | `GET /protection` | `GET /subscriptions/{familyId}/devices` | **1** | 1+3n |
| 2 | Open a member's settings screen | `GET /protection?membershipId&include=…` | `GET …/filter` + `…/applications` + `…/scheduled-filter` (parallel) | **3** | 4 |
| 3 | Read one feature (filter / apps / schedule) | `GET /protection?membershipId&include=FILTER` | `GET …/filter` | **1** | 2 |
| 4 | Turn a service ON / OFF (device exists) | `POST /protection {services}` | `GET device` + `PUT device` | **2** | 3–4 |
| 5 | Turn a service ON the first time | `POST /protection {services}` | `POST device` (+ lazy `POST subscription` on `404`) | **1–3 once** | 4 |
| 6 | Change content filter (threats / content / ads) | `POST /protection {filter}` | `GET …/filter` + `PUT …/filter` | **2** | 3 |
| 7 | Change blocked apps | `POST /protection {apps}` | `GET …/applications` + `PUT …/applications` | **2** | 3 |
| 8 | Save a content schedule | `POST /protection {schedule}` | `PUT …/scheduled-filter` (+ `GET` only if merging) | **1–2** | 3 |
| 9 | Change several features at once | `POST /protection {filter, apps, schedule}` | see §5 | **≤4** | up to 9 |
| 10 | Read / change allow & deny lists | `GET/POST /protection/lists` | `GET`/`PUT` `…/whitelist`, `…/blacklist` | **2–4** | 2–4 |
| 11 | Blocked activity + counts | `GET /protection/activity` | `/events`, `/urlevents`, `/content/search`, `/content/stats` | per source | — |

`n` = members in the family. Nothing in the steady state costs three calls.

---

## 3. Device Safety, Parental Control and Ad Blocking share one `/filter` object

This is the single most important fact for the call count, and it is easy to miss because the UI shows three separate services.

Downstream, **threat types** (Device Safety), **content types** (Parental content filtering) and **`advertisement`** (Ad Blocking) are **all fields of the same Whalebone object**, `…/devices/{msisdn}/filter`:

```
GET /management/devices/{msisdn}/filter
{
  "threats":  [ {"malware": true}, {"phishing": true}, {"cryptomining": false}, … ],   ← Device Safety
  "contents": [ {"porn": true}, {"gambling": true}, {"games": false},                   ← Parental Control
                {"advertisement": true} ]                                                ← Ad Blocking
}
```

So a write that changes a parental content category, a device-safety threat type **and** the ad-blocking flag in one go is **still one `GET …/filter` + one `PUT …/filter` = 2 calls** — not two per service. BEFE's read-modify-write reads the whole object once, applies every section's delta onto it, and writes it back once.

This also explains why the pre-read is mandatory and cannot be optimised away. The Whalebone `PUT` is a **full replacement**: anything omitted from `contents` is set to *not blocked*. Send only the one category the user toggled and Whalebone would switch off adult-content filtering, every device-safety threat type, and `advertisement` — one tap disabling three services. The `GET …/filter` before the `PUT …/filter` is what makes that unreachable. Two calls is the floor, not a target to beat.

---

## 4. Per-service binding

### 4.1 Device Safety — threat types

| Action | BEFE | Whalebone | Calls |
|---|---|---|---|
| Read which threats are blocked | `GET /protection?membershipId&include=FILTER` | `GET …/filter` → `threats[]` | **1** |
| Turn the service on/off | `POST /protection {services:[{DEVICE_SAFETY, enabled}]}` | `GET device` + `PUT device` (tag `device-safety`) | **2** |
| Change blocked threat types | `POST /protection {filter:{threats:[…]}}` | `GET …/filter` + `PUT …/filter` | **2** |

### 4.2 Parental Control — content filter, app blocking, schedule

| Action | BEFE | Whalebone | Calls |
|---|---|---|---|
| Read content filter | `GET …&include=FILTER` | `GET …/filter` → `contents[]` | **1** |
| Change content filter | `POST /protection {filter:{categories:[…]}}` | `GET …/filter` + `PUT …/filter` | **2** |
| Read blocked apps | `GET …&include=APPS` | `GET …/applications` | **1** |
| Change blocked apps | `POST /protection {apps:[…]}` | `GET …/applications` + `PUT …/applications` | **2** |
| Read schedule | `GET …&include=SCHEDULE` | `GET …/scheduled-filter` | **1** |
| Save schedule | `POST /protection {schedule:[…]}` | `PUT …/scheduled-filter` (full replace) | **1–2** |

Schedule is the one write that can be **1 call**: Whalebone schedule entries have no id, so there is nothing to merge on — the screen sends the complete schedule and BEFE `PUT`s it directly, no pre-read. It becomes 2 only if a client sends a partial schedule that BEFE must merge onto the current one.

### 4.3 Ad Blocking

| Action | BEFE | Whalebone | Calls |
|---|---|---|---|
| Turn the service on/off | `POST /protection {services:[{AD_BLOCKING, enabled}]}` | `GET device` + `PUT device` (tag `ad-blocking`) | **2** |
| Read the ad-blocking flag | `GET …&include=FILTER` | `GET …/filter` → `contents[advertisement]` | **1** |
| Blocked-ad history / counts | `GET /protection/activity?type=ADS` | `/content/search`, `/content/stats` (`content_types=advertisement`) | per source |

Ad Blocking has no object of its own: on/off is a device **tag**, the blocked flag is the `advertisement` content type in `/filter`, and the history is the Content API. There is nothing to add to the surface for it.

---

## 5. The multi-section write — why it is still ≤ 4, not 9

`POST /protection` can carry `services`, `filter`, `apps` and `schedule` in one call. The naïve fan-out — pre-flight `GET device`, then `GET`+`PUT` per section — is up to nine downstream calls. The optimised engine makes at most four, because the sections map onto only four Whalebone objects and `filter` is shared:

| Section(s) present | Whalebone objects touched | Calls |
|---|---|---|
| `services` | device (tags) | `GET`+`PUT` device = 2 |
| `filter` (threats and/or contents and/or ads) | `/filter` | `GET`+`PUT` = 2 |
| `apps` | `/applications` | `GET`+`PUT` = 2 |
| `schedule` | `/scheduled-filter` | `PUT` = 1 |

The four objects are independent, so BEFE fans out in **parallel** and the app waits on the slowest, not the sum. Reporting is per section: `status: PARTIAL` with a `results[]` entry naming each section's outcome, because Whalebone has no transaction and a half-applied write must be told truthfully rather than rolled back.

---

## 6. Provisioning — the one flow that was genuinely over-calling

Turning a service **on for the first time** is where the pre-flight pattern was real, and where the saving is real.

**Before** (pre-flight everything):
```
GET  /subscriptions/{familyId}     → 404     (does the family exist?)
POST /subscriptions {familyId}              (create it)
GET  /devices/{msisdn}             → 404     (does the device exist?)
POST /devices {device_id, tags}             (create it)
```
Four calls, two of them (`GET sub`, `GET device`) spent only to learn a `404` the following `POST` would surface anyway.

**After** (create, handle the conflict the create itself returns):
```
POST /devices {device_id, subscription_id, tags}
  └─ 2xx                        → done, 1 call
  └─ "subscription not found"   → POST /subscriptions, then retry the device create
```
The happy path once a family has ever enabled anything is a single `POST device`. Subscription creation is paid **lazily**, only when the device create says the subscription is missing, and only ever once per family. After the device exists, every later toggle is the steady-state `GET device` + `PUT device` = 2.

> **One open dependency (register item W-4).** This assumes a `POST` to an already-existing subscription or device returns a distinguishable "already exists" response rather than duplicating or erroring opaquely. Whalebone's create semantics on conflict are not documented. Until they are confirmed, the `GET`-before-`POST` provisioning pre-flight stays as the safe version — it is correct, just one call heavier on the **first** enable only. It never affects the read and settings-write counts in §§2–5, which make no provisioning call at all.

---

## 7. The Summary (view) page — already one call, and the fallback is one too

**Summary API live** — `GET /management/subscriptions/{familyId}/devices/protection-status` returns every member, every service and every feature's status in **one call**. This is the single biggest win in the whole integration — one call where the fallback is one-per-member — and **it is not ours to build**: it is gated on Whalebone shipping the endpoint. The BEFE contract is identical on both paths; only `data.source` changes (`SUMMARY_API` vs `DEVICE_APIS`), so the app ships once and the improvement lands server-side with no client release.

**Fallback, Summary API not live** — the family view page is served from **`GET /subscriptions/{familyId}/devices` alone = 1 call**. That returns each member's tags, which is enough to show *which services are on*. It cannot return each feature's live *status* (ACTIVE / BLOCKED / NOT_CONFIGURED) — that signal exists only in the Summary API — so in fallback every feature status is `UNKNOWN`, rendered as "status unavailable", never as "off".

The per-member `/filter` + `/applications` + `/scheduled-filter` reads are **not** made for the view page. They belong to the member settings screen (§2) and are paid only when the user opens a member. Fanning them out on the family view would be `1 + 3n` calls to produce a status the fallback cannot determine anyway — so the view page does not do it.

| View page | Downstream | Calls |
|---|---|---|
| Summary API live | Summary API | **1** |
| Fallback | `GET /subscriptions/{familyId}/devices` | **1** |
| Member detail (on open) | `/filter` + `/applications` + `/scheduled-filter` | **3** (fewer with `include`) |

---

## 8. What this does and does not change

**Does not change the BEFE contract.** Every count above is a property of how Channel BE talks to Whalebone. The app sees the same `GET /protection` / `POST /protection` surface either way, so this is a server-side change that ships without a client release.

**Does change two things in the wiring, both removals:**
1. The pre-flight `GET device` is gone from every read and every settings write. The per-resource `404` → `SH-40402` is the provisioning signal.
2. The view-page fallback no longer fans out `1 + 3n`; it serves tags from one call and defers per-member reads to the detail screen.

**Still needs a downstream answer** before the provisioning path (§6) can drop its remaining pre-flight: Whalebone's create-on-conflict semantics (register item **W-4**). This is the only place a `GET`-before-`POST` remains, it costs one extra call on the first enable only, and it is isolated there on purpose.

---

## 9. Do we need all of the v1.0 endpoints?

No — and v3.0 already removed them. The five granular v1.0 reads/writes (`/protection`, `/protection/filter`, `/protection/apps`, `/protection/schedule`, plus the per-feature writes) collapsed into **`GET /protection` + `POST /protection`** with an `include` selector and a four-section body. The binding tables above are expressed against that surface. The services/filter/apps/schedule split still exists where it belongs — **downstream, inside Whalebone** — but the app no longer sees it, and the call budget is managed in one place rather than re-derived on every screen.
