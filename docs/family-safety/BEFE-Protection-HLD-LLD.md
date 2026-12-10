# BEFE Protection — HLD & LLD (Device Safety · Parental Control · Ad Blocking)

| | |
|---|---|
| **Scope** | BEFE Layer-3 — the app-facing APIs for Device Safety, Parental Control and Ad Blocking, and their wiring to Whalebone |
| **Swagger** | `befe-swagger.json` — **v4.0**, 6 operations, base `https://guardian.airtel.com/befe/fsc` |
| **Contract** | `BEFE-Protection-API-Contract-Confluence.md` — request/response for all 6 operations |
| **Flow binding** | `BEFE-Protection-Flow-and-API-Binding.md` — every app action → BEFE → Whalebone, with the call budget |
| **Downstream** | Whalebone Device Management `https://retail.apac-01.whalebone.io/3` · Whalebone Events/Content `https://api.apac-01.whalebone.io/whalebone/2` · Airtel UCM |
| **Postman** | `whalebone-collection/` — Whalebone requests, each annotated with the BEFE operation that makes it |
| **Status** | Ready for review. Open decisions in §12 (**P-1** blocks the Websites screen; **W-4** keeps one provisioning pre-flight) |

---

## 1. What v4.0 is, and why the shape changed

v4.0 keeps the six operations of v3.0 but **re-shapes them for the app**, after review against the Figma and the Whalebone Postman collection. Three structural decisions define it.

| # | Decision | Why it mattered |
|---|---|---|
| **1** | **One read envelope.** `family-overview`, `member-status` and `blocked-activity` all return `{familyId, source, members[]}`. | The app had three different response shapes to bind. Now the dashboard is every member, member-status is the one requested member with its settings, and activity is each member with its own counts and events — one envelope, one binding. |
| **2** | **One generic `settings[]`.** A member's controls are a flat list of `{key, label, group, isEnabled, options}`, rendered by `group`, replacing the nested `filter/apps/schedule` tree. | The UI bound to a fixed tree, so every new threat type, category or control was a schema change and an app release. A generic list rendered by `group` makes a new control a new `key`; BEFE maps keys to Whalebone objects on the way down. |
| **3** | **Consent removed.** No consent endpoint, fields or `412`. | The Whalebone collection has **no consent call anywhere**. Carrying a consent state machine BEFE could never drive from downstream was dead weight; enabling a feature now goes straight to the write. |

Two smaller corrections fell out of the same review: identifiers were standardised to `familyId`/`memberId` (was `membershipId`), and the read responses were trimmed of fields the app does not use (`provisioned`, `billable`, `friendlyName`, feature `status`, `inactivityReason`, `catalogueVersion`, `generatedAt`), with `blockedCount30d` renamed `blockedCount`.

What did **not** change is the wiring behaviour: the read-modify-write full-replacement guard, the single `/filter` object shared by three features, and the call budget are all exactly as before. The contract got simpler; the downstream discipline did not move.

---

## 2. Block diagram

```mermaid
flowchart TB
    subgraph CLIENT["Airtel Thanks app"]
        UI["Protection screens<br/>dashboard · member detail<br/>settings · activity"]
    end

    subgraph BEFE["BEFE — Guardian · Layer-3 Protection module"]
        direction TB
        CTRL["ProtectionController<br/>6 operations"]
        subgraph HANDLERS["Handlers"]
            H1["OverviewHandler<br/>GET /family-overview"]
            H2["StatusHandler<br/>GET /member-status"]
            H3["SettingsHandler<br/>POST /member-settings"]
            H4["ActivityHandler<br/>GET /blocked-activity"]
            H5["ListsHandler<br/>POST /website-lists"]
            H6["PairingHandler<br/>POST /device-pairing"]
        end
        subgraph CORE["Core services"]
            RMW["Read-Modify-Write engine<br/>the full-replacement guard"]
            PROV["Provisioner<br/>ensure-subscription · ensure-device"]
            AUTHZ["Authorisation<br/>may-manage check"]
            KMAP["SettingKeyMapper<br/>key + group to Whalebone object"]
        end
        subgraph STORE["BEFE-owned persistence"]
            SEEN[("alert_read_state<br/>seen badges")]
            COPY[("threat_copy<br/>narrative templates")]
            CAT[("setting_catalogue<br/>keys · groups · app list · versioned")]
        end
        CACHE[("Redis<br/>catalogues · ETags<br/>idempotency keys")]
        WBA["WhaleboneAdapter<br/>circuit breaker · retry · bulkhead"]
    end

    UCM["Airtel UCM<br/>names · may-manage"]

    subgraph CBE["Channel BE"]
        PROXY["Credential proxy<br/>holds Wb-Access-Key / Wb-Secret-Key"]
    end

    subgraph WB["Whalebone"]
        DM["Device Management /3<br/>subscriptions · devices · filter<br/>applications · scheduled-filter<br/>whitelist · blacklist · pair-app"]
        EV["Events / Content /2<br/>events · urlevents<br/>content · stats"]
    end

    UI -->|"HTTPS · Bearer"| CTRL
    CTRL --> HANDLERS
    HANDLERS --> CORE
    HANDLERS --> STORE
    HANDLERS --> CACHE
    AUTHZ --> UCM
    CORE --> WBA
    WBA --> PROXY
    PROXY --> DM
    PROXY --> EV

    classDef store fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    classDef ext fill:#fff3e0,stroke:#ef6c00
    class STORE,SEEN,COPY,CAT store
    class WB,DM,EV,UCM,CBE,PROXY ext
```

**Two things to read off this diagram.**

The **BEFE-owned store** (green) is small — three tables, no business logic. It exists only for the few things Whalebone does not store and the contract still needs: the `seen` badge on activity, the `narrative` copy on an event, and the versioned catalogue of setting keys, groups and the app list. The v3.0 lifecycle and consent tables are **gone** — the contract no longer surfaces `enabledAt`/`enabledBy`, and consent does not exist downstream.

The **credential proxy** sits in Channel BE, never in the app. The Whalebone key is a family-wide credential: on a handset it would let any rooted device read and change every family's settings. `POST /device-pairing` exists precisely so the app can be handed a single-use token instead.

---

## 3. Sequence — family dashboard (the one-call screen)

```mermaid
sequenceDiagram
    autonumber
    participant APP as App
    participant BEFE as BEFE Layer-3
    participant UCM
    participant WB as Whalebone DM

    APP->>BEFE: GET /family-overview<br/>If-None-Match: "v4-a91f"
    BEFE->>BEFE: ETag still valid?
    alt unchanged
        BEFE-->>APP: 304 Not Modified
    else changed
        BEFE->>UCM: circle members + names
        UCM-->>BEFE: members
        alt Summary API live
            BEFE->>WB: GET /subscriptions/{familyId}/devices/protection-status
            WB-->>BEFE: per-member feature on/off + counts
            Note over BEFE: source = SUMMARY_API — 1 downstream call
        else Summary API not live yet
            BEFE->>WB: GET /subscriptions/{familyId}/devices
            WB-->>BEFE: devices + tags
            Note over BEFE: source = DEVICE_APIS — 1 call, tags give on/off
        end
        BEFE->>BEFE: normalise · derive enabled + blockedCount per feature
        BEFE-->>APP: 200 FamilyOverviewApiResponse<br/>ETag: "v4-b02c"
    end
```

Both branches cost **one** downstream call for the dashboard. The contract is identical on both paths — only `data.source` changes (`SUMMARY_API` vs `DEVICE_APIS`) — so the app ships once and the Summary API lands server-side with no client release. The dashboard carries only `enabled` + `blockedCount` per feature; it does **not** fan out `/filter` + `/applications` + `/scheduled-filter` per member (that would be `1 + 3n` calls). Those per-member reads belong to `GET /member-status` and are paid only when a member is opened (§5).

A member whose device `404`s has simply never enabled anything; the dashboard renders every feature `enabled: false`.

---

## 4. Sequence — first ENABLE (lazy provisioning + billing)

```mermaid
sequenceDiagram
    autonumber
    participant APP as App · admin
    participant BEFE as BEFE Layer-3
    participant UCM
    participant WB as Whalebone DM

    APP->>BEFE: POST /member-settings<br/>{familyId, members:[{memberId:MEM-0002,<br/> features:[{featureName:DEVICE_SAFETY, enabled:true},<br/> {featureName:AD_BLOCKING, enabled:true}]}]}
    BEFE->>UCM: may caller manage this member?
    alt not allowed
        UCM-->>BEFE: no
        BEFE-->>APP: 403 SH-40301
    else allowed
        UCM-->>BEFE: yes
        Note over BEFE,WB: ensure-subscription (pre-flight kept — W-4)
        BEFE->>WB: GET /subscriptions/{familyId}
        WB-->>BEFE: 404
        BEFE->>WB: POST /subscriptions {subscription_id}
        Note over BEFE,WB: ensure-device
        BEFE->>WB: GET /devices/{msisdn}
        WB-->>BEFE: 404
        BEFE->>WB: POST /devices<br/>{device_id, subscription_id, tags:[device-safety, ad-blocking]}
        alt family device limit reached
            WB-->>BEFE: TOO_MANY_RECORDS
            BEFE-->>APP: 409 SH-40902
        else created
            WB-->>BEFE: 201 — BILLING STARTS HERE
            BEFE-->>APP: 200 results[] — provisionedNow true · billableNow true
        end
    end
```

Two things this flow settles.

**Billing is a side effect of a toggle.** The device becomes billable at the device-create step, not at pack purchase and not at some later confirmation. `billableNow` is in the response so the app can say so, and so nobody later has to reverse-engineer when charging began.

**Two features, one write.** `[DEVICE_SAFETY, AD_BLOCKING]` is one read-modify-write on the tag array. This is what makes open decision **P-3** — whether Ad Blocking is its own feature or part of Device Safety — a UI choice with **no contract change**: `featureName` is an enum and the settings are generic.

The `GET subscription` / `GET device` before the `POST`s is the one surviving pre-flight, kept only because Whalebone's create-on-conflict semantics are undocumented (**W-4**). It costs one extra call once per device lifetime and touches none of the read or settings-write counts in §5a. The lazy-create version that removes it is in the flow-binding doc.

---

## 5. Sequence — member settings screen: one read, then one write

```mermaid
sequenceDiagram
    autonumber
    participant APP as App
    participant BEFE as BEFE Layer-3
    participant WB as Whalebone DM

    rect rgb(232,245,233)
    Note over APP,WB: READ — 1 app round-trip, 3 parallel downstream
    APP->>BEFE: GET /member-status?memberId=MEM-0002
    par
        BEFE->>WB: GET /devices/{msisdn}/filter
    and
        BEFE->>WB: GET /devices/{msisdn}/applications
    and
        BEFE->>WB: GET /devices/{msisdn}/scheduled-filter
    end
    BEFE->>BEFE: map Whalebone objects into one settings[] by key + group
    BEFE-->>APP: 200 — members[0].features[].settings[]<br/>ETag
    end

    rect rgb(255,243,224)
    Note over APP,WB: WRITE — delta only, read-modify-write per object
    APP->>BEFE: POST /member-settings<br/>{familyId, members:[{memberId, features:[{featureName:PARENTAL_CONTROL,<br/> settings:[{key:social-media, isEnabled:true},<br/> {key:blocked-apps, isEnabled:[tiktok]}]}]}]}
    par filter (group: content-filter)
        BEFE->>WB: GET .../filter
        WB-->>BEFE: complete current object
        BEFE->>BEFE: map social-media -> content types<br/>merge onto current
        BEFE->>WB: PUT .../filter — COMPLETE object
    and apps (group: apps)
        BEFE->>WB: GET .../applications
        WB-->>BEFE: complete current list
        BEFE->>BEFE: merge blocked-apps delta
        BEFE->>WB: PUT .../applications — COMPLETE list
    end
    BEFE-->>APP: 200 results[] per target<br/>status SUCCESS or PARTIAL
    end
```

**One `GET`, one `PUT` per object — and no pre-flight `GET device`.** The write makes exactly the calls it needs: `GET …/filter` then `PUT …/filter`, and the same for `applications`. There is no `GET device` first to check provisioning — `GET …/filter` returns the same `404` (→ `SH-40402`) if the member is not provisioned, so a pre-flight would spend a round-trip to learn what the read is about to tell it. **The pre-*read* of the object being changed is not the same thing and is not optional.** Every Whalebone PUT replaces the whole object: a pass-through of `{"contents":[{"social-networks":true}]}` would make Whalebone treat every other content type, every device-safety threat type and `advertisement` as *not blocked* — one toggle disabling three features. The read-modify-write engine (§9) exists to make that unreachable from the app.

**Why one write endpoint, batched over members.** The body can carry several members, several features each, and several settings per feature. `status: PARTIAL` with a `results[]` entry per `target` (a setting `key`, or `FEATURE` for the on/off change) reports exactly what applied and what failed. Nothing is rolled back — Whalebone has no transaction — so reporting precisely is the honest alternative to pretending.

---

## 5a. Downstream call budget

Every count is BEFE-to-Whalebone; the app always makes one call. The governing rule is **never make a downstream call whose only job is to predict the next call's `404`**. `GET device`, `GET …/filter`, `GET …/applications` and `GET …/scheduled-filter` all `404` identically on an unprovisioned member, so the provisioning check lives inside the resource call, not in a pre-flight before it.

| Flow | Downstream calls | Count |
|---|---|---|
| Dashboard | Summary API, else `GET /subscriptions/{familyId}/devices` | **1** |
| Open one feature (`member-status?feature=`) | the one matching `GET …` | **1** |
| Open a member (all features) | `/filter` + `/applications` + `/scheduled-filter`, parallel | **≤3** |
| Change threats / categories / ad flag | `GET …/filter` + `PUT …/filter` | **2** |
| Change apps | `GET …/applications` + `PUT …/applications` | **2** |
| Save schedule | `PUT …/scheduled-filter` (full replace; `GET` only to merge a partial) | **1–2** |
| Feature on/off, device exists | `GET device` + `PUT device` | **2** |
| Feature on, first time | `POST device` (+ lazy `POST subscription`) | **1–3, once** |
| Multi-object write in one call | see below | **≤4, parallel** |

Two structural facts hold the counts down. **One `/filter` object** carries Device Safety (`threats[]`), Parental content filtering (`contents[]`) and Ad Blocking (`advertisement`), so a write changing all three is one `GET` + one `PUT` = 2, not 2×3 — the engine merges the three onto the single object it already read. **Four independent objects** (device tags, `/filter`, `/applications`, `/scheduled-filter`) mean a write spanning all of them fans out in parallel to at most four `GET`+`PUT` pairs and the app waits on the slowest, not the sum. The full binding is in `BEFE-Protection-Flow-and-API-Binding.md`.

---

## 6. Sequence — DISABLE, and the schedule side effect

```mermaid
sequenceDiagram
    autonumber
    participant APP as App
    participant BEFE as BEFE Layer-3
    participant WB as Whalebone DM

    APP->>BEFE: POST /member-settings<br/>{familyId, members:[{memberId,<br/> features:[{featureName:PARENTAL_CONTROL, enabled:false}]}]}
    BEFE->>WB: GET /devices/{msisdn}
    WB-->>BEFE: tags:[device-safety, parental-control], name, friendly_name
    BEFE->>BEFE: remove parental-control<br/>KEEP name + friendly_name
    BEFE->>WB: PUT /devices/{msisdn}<br/>{tags:[device-safety], name, friendly_name}
    WB-->>BEFE: 200
    Note over WB: Whalebone DELETES the schedule.<br/>It is NOT restored on re-enable.
    BEFE-->>APP: 200 — results[] APPLIED · billableNow STILL TRUE<br/>message "schedule cleared downstream"
```

**`billableNow` stays `true` and that is correct.** A device with no tags remains provisioned and remains billable. Only `DELETE /devices/{msisdn}` stops billing, and that is driven by **removing the member from the circle** — a Layer-1 operation, deliberately not reachable from a protection toggle. "Turn everything off" and "remove this person" must not be the same button. The BEFE surface has no "remove member / stop billing" endpoint yet; it is flagged for a follow-up if the app needs it.

**The schedule loss is irreversible and must be said out loud.** Whalebone deletes the blocking schedule when `parental-control` is removed and does not restore it. BEFE surfaces this as `message: "schedule cleared downstream"` so the UI can warn *before* the toggle, not apologise after. BEFE deliberately does **not** cache and replay the schedule: silently resurrecting a restriction the parent may have abandoned months ago is worse than making them set it again.

---

## 7. Sequence — allow / deny list, and why it is family-scoped

```mermaid
sequenceDiagram
    autonumber
    participant APP as App · admin
    participant BEFE as BEFE Layer-3
    participant UCM
    participant WB as Whalebone DM

    APP->>BEFE: POST /website-lists<br/>{familyId, memberId, deny:[{domain:teenpatti-gold.co, listed:true}]}
    BEFE->>UCM: is caller the family admin?
    alt not admin
        UCM-->>BEFE: no
        BEFE-->>APP: 403 SH-40301
    else admin
        BEFE->>WB: GET /subscriptions/{familyId}/blacklist
        WB-->>BEFE: complete current list
        BEFE->>BEFE: merge — the entry is a delta, the PUT is not
        BEFE->>WB: PUT /subscriptions/{familyId}/blacklist<br/>COMPLETE list
        BEFE-->>APP: 200 ListsData<br/>scope FAMILY · appliesTo "every member of the family"
    end
```

**This is open decision P-1, the one hard blocker.** Whalebone's `/whitelist` and `/blacklist` hang off the *subscription* and take **no `device_id`**. There is one list per family.

The Figma shows "Blocked websites" and "Always allowed" **on a member screen**. BEFE cannot deliver that, and — unlike every other gap in this integration — cannot fake it: there is no per-member dimension downstream to simulate against. Filtering a family list by member in BEFE would show a child a list that silently also applies to the parents.

So the contract returns **`scope: FAMILY`** and a BEFE-generated **`appliesTo`** in every response, as payload rather than documentation, to make it hard for a screen to imply otherwise. The body still carries `familyId` and the acting `memberId` — the latter only for the audit record (`addedByMemberId`), not to scope the list. Resolution is product's: move Websites to a family-level screen (recommended), or keep it per-member with explicit "applies to everyone" copy.

---

## 8. Device lifecycle — state machine

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NoFamily
    NoFamily --> FamilyOnly: pack purchased<br/>nothing created at Whalebone
    FamilyOnly --> DeviceTagged: first ENABLE<br/>POST device + tags<br/>BILLING STARTS
    DeviceTagged --> DeviceTagged: ENABLE / DISABLE another feature<br/>PUT tags
    DeviceTagged --> DeviceNoTags: last feature off<br/>tags [] — STILL BILLABLE
    DeviceNoTags --> DeviceTagged: re-enable<br/>schedule NOT restored
    DeviceNoTags --> Removed: member removed<br/>DELETE device — BILLING STOPS
    DeviceTagged --> Removed: member removed<br/>DELETE device — BILLING STOPS
    Removed --> FamilyOnly: re-add member
    FamilyOnly --> Wiped: pack cancelled<br/>DELETE subscription — IRREVERSIBLE
    Wiped --> [*]
```

`DeviceNoTags` is the state that costs money for nothing, and the one an implementer will get wrong. It is why `billableNow` is on every `member-settings` result — the app must be able to say "still billable" after a user turns everything off.

`Removed` (`DELETE /devices/{msisdn}`) is the **only** transition that stops billing, and it is driven by removing the member from the circle — a Layer-1 operation, not any protection toggle. `Wiped` (`DELETE /subscriptions/{familyId}`) deletes the family, every device, all settings, both lists and the whole blocking history; it is driven by pack cancellation in billing, never by a user action, and is not reachable from any Layer-3 operation.

There is **no consent state machine** in v4.0. Whalebone has no consent concept and the collection has no consent call, so enabling a feature goes straight to `POST /member-settings` and the device-create.

---

## 9. LLD — the read-modify-write engine

Every Whalebone write in this integration is a full replacement. One component handles all of them.

```mermaid
flowchart TD
    A["Change request with a DELTA<br/>(one feature, one object)"] --> B{"Idempotency key seen?"}
    B -->|yes| B1["Return the stored result<br/>do not re-apply"]
    B -->|no| C["Acquire per-device lock<br/>Redis, 5s TTL"]
    C --> D{"Lock acquired?"}
    D -->|no| D1["409 — another write in flight<br/>caller retries on fresh state"]
    D -->|yes| E["GET the current complete object"]
    E --> F{"404?"}
    F -->|"yes, and action is ENABLE"| G["Provision: POST subscription then device"]
    F -->|"yes, and action is a settings change"| H["404 SH-40402<br/>nothing to change"]
    F -->|no| I["Merge delta onto the complete object"]
    G --> I
    I --> J["Validate: whole hours · known keys<br/>schedule only on a blocked category"]
    J --> K{"Valid?"}
    K -->|no| K1["400 SH-40001 — before any write"]
    K -->|yes| L["PUT the COMPLETE object<br/>never a fragment"]
    L --> M{"2xx?"}
    M -->|no| N["Map to SH-50303<br/>target status FAILED"]
    M -->|yes| O["Invalidate ETag"]
    O --> P["Release lock · store idempotency result"]
    N --> P
    P --> Q["Return results[] per target"]

    classDef danger fill:#ffebee,stroke:#c62828
    class L danger
```

**The per-device lock is not optional.** Two concurrent writes to the same device — a parent on the settings screen while a scheduled job re-applies a policy — both pre-read the same state, both merge their own delta, and the second PUT silently discards the first's change. A 5-second Redis lock keyed on `msisdn` makes the lost update impossible; the loser gets `409` and retries against fresh state. Because the batched body can touch several members, the engine runs this loop **per (member, object)** and collects the outcomes into the per-member `results[]`.

---

## 10. LLD — BEFE-owned data model

Three tables. No business logic lives here; they exist only for what Whalebone does not store and the contract still needs.

| Table | Key | Columns | Written by | Drives |
|---|---|---|---|---|
| `alert_read_state` | `(member_id, event_id)` | `seen_at` | activity screen open | the unread badge (`events[].seen`) |
| `threat_copy` | `(threat_type, content_category, locale)` | `template`, `version` | content management | `events[].narrative` — "Tried to charge her card for a fake parcel fee" |
| `setting_catalogue` | `(version, key)` | `group`, `label`, `whalebone_types[]`, `app_meta`, `active` | config release | the settings list: which `key`s exist, their `group`, their `options`, and the key→Whalebone-object map |

**Retention.** `alert_read_state` prunes at 90 days, matching Whalebone's event horizon — no point holding read state for events that no longer exist. The catalogue and copy tables live for the life of the config.

**The catalogue is versioned, not constant.** Changing which Whalebone content types sit behind a `key` such as `social-media` changes what is filtered on every device in the estate. A version lets a change be rolled out, observed and reverted. (In v4.0 the version is internal to BEFE and no longer surfaced to the app as `catalogueVersion` — the app binds by `key`, so it does not need to track the map's version.)

### Key → Whalebone object map — the current proposal (needs sign-off, register item D-1)

| `feature` | setting `key` (examples) | `group` | Whalebone target |
|---|---|---|---|
| `DEVICE_SAFETY` | `malware`, `phishing`, `cryptomining`, `c-and-c`, `spam`, `blacklist` | `threats` | `…/filter` → `threats[]` |
| `PARENTAL_CONTROL` | `adult-content`, `gambling`, `social-media`, `games-and-streaming`, … | `content-filter` | `…/filter` → `contents[]` |
| `PARENTAL_CONTROL` | `blocked-apps` | `apps` | `…/applications` |
| `PARENTAL_CONTROL` | `schedule` | `schedule` | `…/scheduled-filter` |
| `AD_BLOCKING` | `advertisement` | `ads` | `…/filter` → `contents[advertisement]` |

**Two things for product rather than engineering.** The grouping behind each category `key` is lossy — one `key` such as "violence and weapons" can map to several Whalebone content types a parent cannot separate — and some downstream types are reachable by no `key`, so they can never be switched on from the app. And **"malware / scam sites" are threat types on the Device-Safety side of `/filter`, not Parental Control content types.** Where the Figma puts them under Parental Control, a Parental Control toggle would silently write Device-Safety settings and be wiped when Device Safety is disabled. They belong under Device Safety. Both are tracked as **D-1**.

---

## 11. LLD — cross-cutting

### Caching

| What | Where | TTL | Invalidated by |
|---|---|---|---|
| App catalogue (~18 KB) | Redis, family-independent | 24 h | catalogue version change |
| Content / threat type lists | Redis | 24 h | catalogue change |
| `GET /family-overview` / `GET /member-status` ETag | Redis, per `(familyId, memberId, feature)` | 30 s | any write to that member |
| Idempotency results | Redis | 24 h | — |

`ETag` + `If-None-Match` turns the second and later opens of a screen into a `304`. No contract change was needed to support it — the two reads simply emit a strong `ETag` and honour `If-None-Match`.

### Error mapping

| Downstream | BEFE | Why |
|---|---|---|
| `404` on `GET subscription` / `GET device` (read) | **not an error** — feature `enabled: false` | Lazy provisioning: nothing exists until the first enable |
| `404` on a settings write | `404 SH-40402` | Cannot configure what is not provisioned |
| `TOO_MANY_RECORDS` | `409 SH-40902` | Family device limit — **the number is undocumented**, register item W-3 |
| Whalebone `4xx` on a write | `400 SH-40001` + target `FAILED` | Our payload was wrong; the app can act on it |
| Whalebone `5xx` / breaker open | `502 SH-50303` | Downstream fault; retry is safe |
| Whalebone timeout | `504 SH-50401` | |
| UCM may-manage = false | `403 SH-40301` | Checked **before** any Whalebone call |
| Domain already on the other list | `409 SH-40903` | A deny that is already allowed (or vice versa) |
| `/content/*` not released | `501 SH-50100` | Honest "not built yet", not an empty success |

`501` matters. The alternative — returning `counts: {content: 0, ads: 0}` — is indistinguishable from "nothing was blocked", and would ship a screen that confidently reports zero.

### Resilience

Per-endpoint circuit breakers, because the Device Management and Events APIs are different hosts with different failure modes. A bulkhead caps the member-detail fan-out so one large family cannot exhaust the connection pool. Writes never retry blind — a retry after an unknown PUT outcome could re-apply a stale merge, so the idempotency key is checked first.

### Observability

Trace every request with `X-Request-Id` through to the Whalebone call. Alert on: provisioning failure rate, `PARTIAL` write rate (a rising rate means downstream contract drift), lock-contention `409`s, breaker state, and the `source` distribution on `GET /family-overview` — the day `SUMMARY_API` appears in production is the day real feature fidelity lands, and it should be visible rather than inferred.

### Security

The Whalebone key stays in the Channel BE credential proxy. The app receives only single-use pairing tokens. MSISDNs are masked in every response and never logged in full. Allow/deny list writes are admin-only and audited with actor (`addedByMemberId`) and timestamp — a denied domain is a parenting decision with a record.

---

## 12. What blocks build

| # | Decision | Needed from | Impact if unresolved |
|---|---|---|---|
| **P-1** | Per-member websites — impossible downstream. Move to a family screen, or keep per-member with "applies to everyone" copy. | Product + Design | **Blocker.** The Websites screen cannot be built either way until this is settled. |
| **P-3** | Ad Blocking: own feature, or a sub-feature of Device Safety. | Product | Low — no contract change either way (§4). Needed for UI build. |
| **D-1** | Sign-off on the key→Whalebone-object map, including moving "malware / scam sites" to Device Safety. | Product | Blocks the content-filter screen. |
| **W-1** | `url-events-api.yaml`. | Whalebone | `sourceChannel` returns `UNKNOWN`; the scam-link detail screen ships degraded. |
| **W-2** | `/events/search` response field list. | Whalebone | Field mapping is inferred; risk of integration-week rework. |
| **W-3** | The family device-limit number. | Whalebone | `409 SH-40902` has no message a user can act on. |
| **W-4** | Create-on-conflict semantics for `POST subscription` / `POST device`. | Whalebone | Keeps the one provisioning pre-flight on the **first** enable (§4). |
| **—** | Summary API delivery date. | Whalebone | Dashboard stays at 1 call; `source` stays `DEVICE_APIS` until it lands. No contract change when it does. |
| **—** | Device Management auth scheme. | Whalebone | **Unverified** — `Wb-Access-Key`/`Wb-Secret-Key` is confirmed for Events/Content only and assumed for Device Management. `apidocs.whalebone.io` was unreachable from the build environment. |

## 13. Build order

1. **Catalogue + `GET /family-overview`** — unblocks the dashboard; the settings list reads through the catalogue.
2. **`GET /member-status`** — the per-feature read that the settings screen binds to.
3. **`POST /member-settings`** — the read-modify-write engine (the highest-risk component, used by every object), plus lazy provisioning (the write that starts billing).
4. **`GET /blocked-activity`** — threats and scam links now, content and ads behind the `501` until Whalebone releases them.
5. **`POST /device-pairing`** — needed before on-device features report anything useful.
6. **`POST /website-lists`** — last, because P-1 may move the screen it serves.

## 14. Change log

| Version | Date | Change |
|---|---|---|
| 4.0 | 2026-12-10 | Re-shaped for the app. Six descriptive `/v1/protection/{resource}` endpoints, feature as a property/enum. `family-overview`/`member-status`/`blocked-activity` unified on one `{familyId, source, members[]}` envelope (activity now per member). Member settings collapsed to a generic `settings[]` of `{key, label, group, isEnabled, options}` rendered by `group`, replacing the nested `filter/apps/schedule` tree. Settings write batched: `{familyId, members:[{memberId, features:[{featureName, enabled?, settings:[{key, isEnabled}]}]}]}`. Identifiers standardised to `familyId`/`memberId`. **Consent removed end to end** (endpoint, state machine, store table, `412`) — no Whalebone consent call exists. BEFE store shrank from five tables to three (dropped `protection_lifecycle` and `protection_consent`; `category_map` folded into `setting_catalogue`). Read responses trimmed of `provisioned`/`billable`/`friendlyName`/feature `status`/`inactivityReason`/`catalogueVersion`/`generatedAt`; `blockedCount30d` → `blockedCount`. Diagrams and error table updated to match. |
| 3.0 | 2026-12-07 | One write idiom (array of `{subject, desiredState}`); two protection writes merged into `POST /protection`; consent split into `POST /protection/consent`; scope as an explicit `membershipIds` list; `REPLACE` removed; every request object made strict. 6 operations. |
| 2.0 | 2026-12-07 | Rewrite. 12 → 6 operations. Fixed the `include` schema defect; unified the three settings writes with per-section `PARTIAL` reporting; added BEFE-owned lifecycle/consent/alert-state/copy/category-map stores; added ETag and `blockedOnly`; `501` for unreleased content endpoints. |
| 1.0 | 2026-12-04 | Initial Layer-3 — 12 operations across 8 paths. |
