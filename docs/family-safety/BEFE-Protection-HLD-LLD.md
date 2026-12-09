# BEFE Protection — HLD & LLD (Device Safety · Parental Control · Ad Blocking)

| | |
|---|---|
| **Scope** | BEFE Layer-3 — the app-facing APIs for Device Safety, Parental Control and Ad Blocking, and their wiring to Whalebone |
| **Swagger** | `befe-swagger.json` — **v3.0**, 6 operations |
| **Body review** | `BEFE-POST-Body-Consumability-Review.md` — 10 findings, 7 fixed in v3.0 |
| **Wiring cross-check** | `BEFE-Whalebone-Wiring-CrossCheck.md` — all 19 downstream calls verified |
| **Downstream** | Whalebone Device Management `https://retail.apac-01.whalebone.io/3` · Whalebone Events/Content `https://api.apac-01.whalebone.io/whalebone/2` · Airtel UCM |
| **Postman** | `whalebone-collection/` — 31 requests, every one annotated with the BEFE operation that makes it |
| **Supersedes** | `BEFE-DeviceSafety-Parental-API-Contract-Confluence.md` and `BEFE-DeviceSafety-Parental-HLD-LLD.md` (Layer-3 v1.0) |
| **Status** | Ready for review. Two open decisions block build — **P-1** and **P-3**, §12 |

---

## 1. What changed from v1.0, and why it mattered

v1.0 had 12 operations. v2.0 has 6. The count is the symptom; these three were the disease.

| # | v1.0 defect | Consequence | v2.0 fix |
|---|---|---|---|
| **1** | `GET /protection` advertised `include=SERVICES\|FILTER\|APPS\|SCHEDULE`, but `ProtectionStatusData` had **no fields** to carry filter, apps or schedule. Three of four enum values were accepted and silently ignored. | The member settings screen could not be served by the endpoint built for it. The app had to call `/protection` + `/filter` + `/apps` + `/schedule` — **4 round-trips**, ~600 ms on a 150 ms RTT. | `MemberProtection` carries real `filter`, `apps`, `schedule` sections. **1 round-trip, ~200 ms.** |
| **2** | Filter, apps and schedule were three separate POSTs. | The settings screen saves them together. Filter could apply while apps failed — a half-saved screen with no transaction boundary and nothing to report it. | One write with a per-subject `results[]` and `status: PARTIAL` — `POST /protection` as of v3.0. |
| **3** | Whalebone was treated as the system of record. | It stores **no Airtel lifecycle**. "Since 13 Oct", "Turned on by Vaibhav" and the whole consent flow were **unrenderable** — the Device Safety screen could not be built as designed even with every Whalebone API working perfectly. | `ServiceState` carries `enabledAt`, `enabledBy`, `consent`, served from a **BEFE-owned store** (§6). |

Defect 1 was found by checking the published swagger against its own response schema, not reported from the field. It would have surfaced as "include doesn't work" in integration week.

---

## 2. Block diagram

```mermaid
flowchart TB
    subgraph CLIENT["Airtel Thanks app"]
        UI["Protection screens<br/>view page · member detail<br/>settings · activity"]
    end

    subgraph BEFE["BEFE — Guardian · Layer-3 Protection module"]
        direction TB
        CTRL["ProtectionController<br/>6 operations"]
        subgraph HANDLERS["Handlers"]
            H1["ReadHandler<br/>GET /protection"]
            H2["WriteHandler<br/>POST /protection"]
            H2b["ConsentHandler<br/>POST /protection/consent"]
            H3["ListsHandler<br/>POST /protection/lists"]
            H4["ActivityHandler<br/>GET /protection/activity"]
            H5["PairingHandler<br/>POST /protection/pairing"]
        end
        subgraph CORE["Core services"]
            RMW["Read-Modify-Write engine<br/>the full-replacement guard"]
            PROV["Provisioner<br/>ensure-subscription · ensure-device"]
            AUTHZ["Authorisation<br/>may-manage check"]
            NORM["Enum normaliser<br/>kebab-case to UPPER_SNAKE"]
            MAP["CategoryMap<br/>7 UI categories to 20 content types"]
        end
        subgraph STORE["BEFE-owned persistence — NEW in v2.0"]
            LIFE[("protection_lifecycle<br/>enabledAt · enabledBy")]
            CONS[("protection_consent<br/>state machine")]
            SEEN[("alert_read_state")]
            COPY[("threat_copy<br/>narrative templates")]
            CAT[("category_map<br/>versioned")]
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

    classDef new fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    classDef ext fill:#fff3e0,stroke:#ef6c00
    class STORE,LIFE,CONS,SEEN,COPY,CAT new
    class WB,DM,EV,UCM,CBE,PROXY ext
```

**Two things to read off this diagram.**

The **BEFE-owned store** (green) does not exist today. It is not an optimisation; without it three of the Figma screens cannot render. It is small — five tables, no business logic — but it changes Layer-3 from a stateless adapter into a service with persistence, which affects deployment, backup and the migration plan.

The **credential proxy** sits in Channel BE, not in BEFE and never in the app. The Whalebone key is a family-wide credential: on a handset it would let any rooted device read and change every family's settings. `POST /protection/pairing` exists precisely so the app can be given a single-use token instead.

---

## 3. Sequence — family view page (the one-call screen)

```mermaid
sequenceDiagram
    autonumber
    participant APP as App
    participant BEFE as BEFE Layer-3
    participant ST as BEFE store
    participant UCM
    participant WB as Whalebone DM

    APP->>BEFE: GET /protection<br/>If-None-Match: "v3-a91f"
    BEFE->>BEFE: ETag still valid?
    alt unchanged
        BEFE-->>APP: 304 Not Modified
    else changed
        BEFE->>UCM: circle members + names
        UCM-->>BEFE: members
        alt Summary API live
            BEFE->>WB: GET /management/subscriptions/{familyId}/devices/protection-status
            WB-->>BEFE: per-member services + feature status
            Note over BEFE: source = SUMMARY_API — 1 downstream call
        else Summary API not live yet
            BEFE->>WB: GET /management/subscriptions/{familyId}/devices
            WB-->>BEFE: devices + tags
            Note over BEFE: source = DEVICE_APIS — 1 call, tags only<br/>feature status = UNKNOWN (no on-device signal)
        end
        BEFE->>ST: enabledAt · enabledBy · consent per member/service
        ST-->>BEFE: lifecycle rows
        BEFE->>BEFE: normalise enums · derive FeatureState · merge lifecycle
        BEFE-->>APP: 200 ProtectionApiResponse<br/>ETag: "v3-b02c"
    end
```

Both branches cost **one** downstream call for the view page. The Summary API's value here is not fewer calls — it is **real feature status**: in fallback, tags tell you a service is on but nothing tells you whether the feature is actually ACTIVE, BLOCKED or NOT_CONFIGURED, so status is `UNKNOWN`. The Summary API returns the true status in that same one call. It **is not ours to build** — it is gated on Whalebone shipping the endpoint — and the contract is identical on both paths, only `source` and the resolved status change, so the app ships once and the fidelity lands server-side with no client release.

**Why the view page does not fan out per member.** An earlier cut fetched `/filter`, `/applications` and `/scheduled-filter` for every member on the view page — `1 + 3n` calls — to derive a partial status. It was dropped: those reads still cannot produce the real ACTIVE/BLOCKED signal (only the Summary API can), so paying `3n` to turn some `UNKNOWN`s into `NOT_CONFIGURED` on a screen that is about to be replaced by the Summary API is poor value. The per-member reads belong to the member settings screen (§5) and are paid only when a member is opened. The trade is explicit: the fallback view shows services on/off with status `UNKNOWN`, rendered "status unavailable", for one call instead of `1 + 3n`.

A member that returns `404` from `GET /management/devices/{msisdn}` is **not an error** — it has simply never had a service enabled. It renders as `provisioned: false`, "Not turned on".

---

## 4. Sequence — first ENABLE (lazy provisioning + consent + billing)

```mermaid
sequenceDiagram
    autonumber
    participant APP as App · admin
    participant BEFE as BEFE Layer-3
    participant UCM
    participant ST as BEFE store
    participant WB as Whalebone DM
    participant MEM as Member's phone

    APP->>BEFE: POST /protection<br/>{membershipIds:[MEM-0002],<br/> services:[{DEVICE_SAFETY, enabled:true},<br/> {AD_BLOCKING, enabled:true}]}
    BEFE->>UCM: may caller manage this member?
    alt not allowed
        UCM-->>BEFE: no
        BEFE-->>APP: 403 SH-40301
    else allowed
        UCM-->>BEFE: yes
        BEFE->>ST: consent status for member/service
        alt consent required and not ACCEPTED
            BEFE->>ST: consent = PENDING
            BEFE->>MEM: push — "Vaibhav wants to turn on Device Safety"
            BEFE-->>APP: 200 status PENDING_CONSENT<br/>no Whalebone call made
            MEM->>BEFE: accept
            BEFE->>ST: consent = ACCEPTED
        end
        Note over BEFE,WB: ensure-subscription
        BEFE->>WB: GET /management/subscriptions/{familyId}
        WB-->>BEFE: 404
        BEFE->>WB: POST /management/subscriptions {subscription_id}
        Note over BEFE,WB: ensure-device
        BEFE->>WB: GET /management/devices/{msisdn}
        WB-->>BEFE: 404
        BEFE->>WB: POST /management/devices<br/>{device_id, subscription_id, tags:[device-safety, ad-blocking]}
        alt family device limit reached
            WB-->>BEFE: TOO_MANY_RECORDS
            BEFE-->>APP: 409 SH-40902
        else created
            WB-->>BEFE: 201 — BILLING STARTS HERE
            BEFE->>ST: enabledAt = now · enabledBy = caller
            BEFE-->>APP: 200 results[] — provisionedNow true · billableNow true
        end
    end
```

Three things this flow settles.

**Billing is a side effect of a toggle.** The device becomes billable at step 16, not at pack purchase and not at some later confirmation. `billableNow` is in the response so the app can say so, and so that nobody later has to reverse-engineer when charging began.

**Consent gates Whalebone, not the other way round.** The write returns `412 SH-41201` and makes **no** Whalebone call; the app then calls `POST /protection/consent`, which sends the push and still touches no downstream state. Whalebone has no concept of consent, so if BEFE enabled first and asked after, protection would already be live on a member's phone before they agreed. Consent is its own operation rather than a flag on the write precisely because it changes nothing and bills nothing.

**Two services, one write.** `[DEVICE_SAFETY, AD_BLOCKING]` is one read-modify-write on the tag array. This is what makes open decision **P-3** — whether Ad Blocking is its own toggle or part of Device Safety — a UI choice with **no contract change**.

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
    APP->>BEFE: GET /protection?membershipId=MEM-0002<br/>&include=SERVICES,FILTER,APPS,SCHEDULE
    par
        BEFE->>WB: GET /management/devices/{msisdn}/filter
    and
        BEFE->>WB: GET /management/devices/{msisdn}/applications
    and
        BEFE->>WB: GET /management/devices/{msisdn}/scheduled-filter
    end
    BEFE->>BEFE: map 20 content types to 7 UI categories
    BEFE-->>APP: 200 — services + filter + apps + schedule<br/>ETag · catalogueVersion
    end

    rect rgb(255,243,224)
    Note over APP,WB: WRITE — delta only, read-modify-write per section
    APP->>BEFE: POST /protection<br/>{membershipIds, filter:{categories:[{SOCIAL_MEDIA, blocked:true}]},<br/> apps:[{tiktok, blocked:true}, {instagram, blocked:false}]}
    par filter
        BEFE->>WB: GET .../filter
        WB-->>BEFE: complete current object
        BEFE->>BEFE: expand SOCIAL_MEDIA to social-networks + chat<br/>merge onto current
        BEFE->>WB: PUT .../filter — COMPLETE object
    and apps
        BEFE->>WB: GET .../applications
        WB-->>BEFE: complete current list
        BEFE->>BEFE: merge block[] / unblock[]
        BEFE->>WB: PUT .../applications — COMPLETE list
    end
    BEFE-->>APP: 200 results[] per section<br/>status SUCCESS or PARTIAL
    end
```

**One `GET`, one `PUT` — and no pre-flight `GET device`.** The write makes exactly the calls it needs to change state: `GET …/filter` then `PUT …/filter`, and the same for `applications`. There is no `GET device` first to check whether the member is provisioned — `GET …/filter` returns the same `404` (→ `SH-40402`) if they are not, so a pre-flight would spend a round-trip to learn what the read is about to tell it. **The pre-*read* is not the same thing and is not optional.** Every Whalebone PUT here replaces the whole object. A pass-through of `{"categories":[{"SOCIAL_MEDIA":true}]}` would send a `contents` array of two entries and Whalebone would treat the other eighteen as **not blocked** — silently switching off adult-content filtering, the device-safety threat types, and `advertisement`, which *is* ad blocking. One toggle would disable three services. That is the single highest-severity trap in this integration, and the read-modify-write engine exists to make it unreachable from the app.

**Why one write endpoint.** As two endpoints, the save above could leave filter applied and apps failed with no way to express it. Here `status: PARTIAL` and `results[]` name exactly which section failed and why. Nothing is rolled back — Whalebone has no transaction — so reporting precisely is the honest alternative to pretending.

---

## 5a. Downstream call budget

Every count is BEFE-to-Whalebone; the app always makes one call. The governing rule is **never make a downstream call whose only job is to predict the next call's `404`**. `GET device`, `GET …/filter`, `GET …/applications` and `GET …/scheduled-filter` all `404` identically on an unprovisioned member, so the provisioning check lives inside the resource call, not in a pre-flight before it.

| Flow | Downstream calls | Count |
|---|---|---|
| Read one feature (`include=FILTER`/`APPS`/`SCHEDULE`) | `GET …/filter` | **1** |
| Member settings screen (all sections) | `/filter` + `/applications` + `/scheduled-filter`, parallel | **3** |
| Change content filter / threats / ads | `GET …/filter` + `PUT …/filter` | **2** |
| Change apps | `GET …/applications` + `PUT …/applications` | **2** |
| Save schedule | `PUT …/scheduled-filter` (full replace; `GET` only to merge a partial) | **1–2** |
| Service on/off, device exists | `GET device` + `PUT device` | **2** |
| Service on, first time | `POST device` (+ lazy `POST subscription`) | **1–3, once** |
| Family view page | Summary API, else `GET /subscriptions/{familyId}/devices` | **1** |

Two structural facts hold the counts down. **One `/filter` object** carries Device Safety (`threats[]`), Parental content filtering (`contents[]`) and Ad Blocking (`advertisement`), so a write changing all three is one `GET` + one `PUT` = 2, not 2×3 — the read-modify-write engine merges the three sections onto the single object it already read. **Four independent objects** (device tags, `/filter`, `/applications`, `/scheduled-filter`) mean a four-section `POST /protection` fans out in parallel to at most four `GET`+`PUT` pairs and the app waits on the slowest, not the sum.

The only residual pre-flight is on the **first** ENABLE (§4): `GET subscription` / `GET device` before the `POST`s, kept because Whalebone's create-on-conflict semantics are undocumented (register item **W-4**). It costs one extra call once per device lifetime and touches none of the read or settings-write counts above. The full binding, including the lazy-create version that removes it, is in `BEFE-Protection-Flow-and-API-Binding.md`.

---

## 6. Sequence — DISABLE, and the schedule side effect

```mermaid
sequenceDiagram
    autonumber
    participant APP as App
    participant BEFE as BEFE Layer-3
    participant ST as BEFE store
    participant WB as Whalebone DM

    APP->>BEFE: POST /protection<br/>{membershipIds, services:[{PARENTAL_CONTROL, enabled:false}]}
    BEFE->>WB: GET /management/devices/{msisdn}
    WB-->>BEFE: tags:[device-safety, parental-control], name, friendly_name
    BEFE->>BEFE: remove parental-control<br/>KEEP name + friendly_name
    BEFE->>WB: PUT /management/devices/{msisdn}<br/>{tags:[device-safety], name, friendly_name}
    WB-->>BEFE: 200
    Note over WB: Whalebone DELETES the schedule.<br/>It is NOT restored on re-enable.
    BEFE->>ST: clear enabledAt/enabledBy for PARENTAL_CONTROL
    BEFE-->>APP: 200 — status APPLIED · billableNow STILL TRUE<br/>message "schedule cleared downstream"
```

**`billableNow` stays `true` and that is correct.** A device with `tags: []` remains provisioned and remains billable. Only `DELETE /management/devices/{msisdn}` stops billing, and that is driven by **removing the member from the circle** — a Layer-1 operation, deliberately not reachable from a protection toggle. "Turn everything off" and "remove this person" must not be the same button.

**The schedule loss is irreversible and must be said out loud.** Whalebone deletes the blocking schedule when `parental-control` is removed and does not restore it. BEFE surfaces this as `message: "schedule cleared downstream"` so the UI can warn *before* the toggle, not apologise after. BEFE deliberately does **not** cache and replay the schedule: silently resurrecting a parental restriction the parent may have abandoned months ago is worse than making them set it again.

---

## 7. Sequence — allow / deny list, and why it is family-scoped

```mermaid
sequenceDiagram
    autonumber
    participant APP as App · admin
    participant BEFE as BEFE Layer-3
    participant UCM
    participant WB as Whalebone DM

    APP->>BEFE: POST /protection/lists<br/>{action:ADD, list:DENY, domains:[teenpatti-gold.co]}
    BEFE->>UCM: is caller the family admin?
    alt not admin
        UCM-->>BEFE: no
        BEFE-->>APP: 403 SH-40301
    else admin
        BEFE->>WB: GET /management/subscriptions/{familyId}/blacklist
        WB-->>BEFE: complete current list
        BEFE->>BEFE: merge — ADD is a delta, the PUT is not
        BEFE->>WB: PUT /management/subscriptions/{familyId}/blacklist<br/>COMPLETE list
        BEFE-->>APP: 200 ListsSection<br/>appliesTo "EVERY member of the family"
    end
```

**This is open decision P-1, the one hard blocker.** Whalebone's `/whitelist` and `/blacklist` hang off the *subscription* and take **no `device_id`**. There is one list per family.

The Figma shows "Blocked websites (3)" and "Always allowed — khanacademy.org" **on Riya's member screen**. BEFE cannot deliver that, and — unlike every other gap in this integration — it cannot fake it either: there is no per-device dimension downstream to simulate against. Filtering a family list by member in BEFE would show Riya a list that silently also applies to her parents.

So the contract returns `appliesTo` in every response, as payload rather than documentation, to make it hard for a screen to imply otherwise. Resolution is product's: move Websites to a family-level screen (recommended), or keep it per-member with explicit "applies to everyone" copy.

---

## 8. Device lifecycle and consent — state machines

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NoFamily
    NoFamily --> FamilyOnly: pack purchased<br/>nothing created at Whalebone
    FamilyOnly --> DeviceTagged: first ENABLE<br/>POST device + tags<br/>BILLING STARTS
    DeviceTagged --> DeviceTagged: ENABLE / DISABLE another service<br/>PUT tags
    DeviceTagged --> DeviceNoTags: last service off<br/>tags [] — STILL BILLABLE
    DeviceNoTags --> DeviceTagged: re-enable<br/>settings NOT restored
    DeviceNoTags --> Removed: member removed<br/>DELETE device — BILLING STOPS
    DeviceTagged --> Removed: member removed<br/>DELETE device — BILLING STOPS
    Removed --> FamilyOnly: re-add member
    FamilyOnly --> Wiped: pack cancelled<br/>DELETE subscription — IRREVERSIBLE
    Wiped --> [*]
```

`DeviceNoTags` is the state that costs money for nothing, and the one an implementer will get wrong. It is why `billable` is on `MemberProtection` and `billableNow` is on every service result.

`Wiped` deletes the family, every device, all settings, both lists and the whole blocking history. It is driven by pack cancellation in billing — never by a user action in the app — and is not reachable from any Layer-3 operation. The curl script gates it behind a typed confirmation for exactly this reason.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NOT_REQUIRED: admin's own device
    [*] --> NOT_REQUESTED: another member
    NOT_REQUESTED --> PENDING: admin taps enable<br/>push sent · NO Whalebone call
    PENDING --> ACCEPTED: member accepts on their phone
    PENDING --> DECLINED: member declines
    PENDING --> EXPIRED: 7 days
    ACCEPTED --> NOT_REQUESTED: member revokes
    DECLINED --> PENDING: admin asks again
    EXPIRED --> PENDING: admin asks again
    NOT_REQUIRED --> [*]
    ACCEPTED --> [*]
```

This machine lives entirely in BEFE. Whalebone has no consent concept, so if it were omitted, tapping enable would start filtering a family member's traffic before they ever agreed.

---

## 9. LLD — the read-modify-write engine

Every Whalebone write in this integration is a full replacement. One component handles all of them.

```mermaid
flowchart TD
    A["Write request with a DELTA"] --> B{"Idempotency key seen?"}
    B -->|yes| B1["Return the stored result<br/>do not re-apply"]
    B -->|no| C["Acquire per-device lock<br/>Redis, 5s TTL"]
    C --> D{"Lock acquired?"}
    D -->|no| D1["409 SH-40901<br/>another write in flight"]
    D -->|yes| E["GET the current complete object"]
    E --> F{"404?"}
    F -->|"yes, and action is ENABLE"| G["Provision: POST subscription then device"]
    F -->|"yes, and action is DISABLE or a settings write"| H["404 SH-40402<br/>nothing to change"]
    F -->|no| I["Merge delta onto the complete object"]
    G --> I
    I --> J["Validate: whole hours · known categories<br/>schedule only on a blocked category"]
    J --> K{"Valid?"}
    K -->|no| K1["400 SH-40001 — before any write"]
    K -->|yes| L["PUT the COMPLETE object<br/>never a fragment"]
    L --> M{"2xx?"}
    M -->|no| N["Map to SH-50303<br/>section status FAILED"]
    M -->|yes| O["Write BEFE lifecycle rows"]
    O --> P["Release lock · store idempotency result · invalidate ETag"]
    N --> P
    P --> Q["Return results[] per section"]

    classDef danger fill:#ffebee,stroke:#c62828
    class L danger
```

**The per-device lock is not optional.** Two concurrent writes to the same device — a parent on the settings screen while a scheduled job re-applies a policy — both pre-read the same state, both merge their own delta, and the second PUT silently discards the first's change. A 5-second Redis lock keyed on `msisdn` makes the lost update impossible; the loser gets `409` and retries against fresh state.

---

## 10. LLD — BEFE-owned data model

Five tables. No business logic lives here; they exist because Whalebone stores no Airtel lifecycle.

| Table | Key | Columns | Written by | Drives |
|---|---|---|---|---|
| `protection_lifecycle` | `(membership_id, service)` | `enabled_at`, `enabled_by_membership_id`, `disabled_at`, `updated_at` | every ENABLE / DISABLE | "Mom · Since 13 Oct" · "Turned on by Vaibhav" |
| `protection_consent` | `(membership_id, service)` | `status`, `requested_at`, `requested_by`, `responded_at`, `expires_at` | consent flow | "Riya · Not turned on · Send request" |
| `alert_read_state` | `(membership_id, event_id)` | `seen_at` | activity screen open | unread badges |
| `threat_copy` | `(threat_type, content_category, locale)` | `template`, `version` | content management | "What it tried: Charge her card for a fake parcel fee" |
| `category_map` | `(version, category)` | `content_types[]`, `label`, `active` | config release | the 7 content toggles |

**Retention.** `alert_read_state` prunes at 90 days, matching Whalebone's event horizon — there is no point holding read state for events that no longer exist. The other four are retained for the life of the membership and deleted on circle deletion, with `protection_lifecycle` kept for the billing-dispute window because it is the only record of when charging began.

**The category map is versioned, not constant.** Changing which content types sit behind "Social media" changes what is filtered on every device in the estate. A version lets a change be rolled out, observed and reverted, and lets `catalogueVersion` tell an app its copy is stale.

### Category map — the current proposal (needs sign-off, register item D-1)

| UI category | Whalebone content types |
|---|---|
| Adult content | `porn`, `child-abuse` |
| Gambling | `gambling` |
| Violence and weapons | `violence`, `terrorism`, `racism`, `weapons` |
| Drugs and alcohol | `drugs` |
| Social media | `social-networks`, `chat` |
| Games and streaming | `games`, `audio-video` |
| Malware and scam sites | *(threat types, not content types — see below)* |

**Two problems in that table, both for product rather than engineering.**

*The grouping is lossy.* Seven categories over twenty types means a parent who wants to block `terrorism` but allow `racism`-classified news commentary cannot: both sit behind one toggle. Five types — `tracking`, `fakenews`, `coinminer`, `p2p`, `doh`, `vpn-proxies`, `freemail` — are reachable by **no** category, so they can never be switched on from the app.

*"Malware and scam sites" is in the wrong place.* It appears under Parental Control in the Figma, but downstream these are **threat types** on the device-safety side of `/filter`, not content types. Leaving it where the design puts it means a Parental Control toggle silently writing device-safety settings — and being wiped when Device Safety is disabled. It belongs under Device Safety.

---

## 11. LLD — cross-cutting

### Caching

| What | Where | TTL | Invalidated by |
|---|---|---|---|
| App catalogue (~18 KB) | Redis, family-independent | 24 h | `catalogueVersion` change |
| Content / threat type lists | Redis | 24 h | catalogue change |
| `GET /protection` response ETag | Redis, per `(familyId, membershipId, include)` | 30 s | any write to that member |
| Idempotency results | Redis | 24 h | — |

The ~18 KB app catalogue is re-downloaded on every settings-screen open in v1.0. `ETag` + `If-None-Match` turns the second and later opens into `304`, and `blockedOnly=true` serves the post-save refresh without catalogues at all. No contract change was needed for either.

### Error mapping

| Downstream | BEFE | Why |
|---|---|---|
| `404` on `GET subscription` / `GET device` | **not an error** — `provisioned: false` | Lazy provisioning: nothing exists until the first enable |
| `404` on a settings write | `404 SH-40402` | Cannot configure what is not provisioned |
| `TOO_MANY_RECORDS` | `409 SH-40902` | Family device limit — **the number is undocumented**, register item W-3 |
| Whalebone `4xx` on a write | `400 SH-40001` + section `FAILED` | Our payload was wrong; the app can act on it |
| Whalebone `5xx` / breaker open | `502 SH-50303` | Downstream fault; retry is safe |
| Whalebone timeout | `504 SH-50401` | |
| UCM may-manage = false | `403 SH-40301` | Checked **before** any Whalebone call |
| `include=FILTER` without `membershipId` | `400 SH-40002` | Makes the 3n fan-out unrepresentable |
| `/content/*` not released | `501 SH-50100` | Honest "not built yet", not an empty success |

`501` matters. The alternative — returning `counts: {content: 0, ads: 0}` — is indistinguishable from "nothing was blocked", and would ship a screen that confidently reports zero.

### Resilience

Per-endpoint circuit breakers, because the Device Management and Events APIs are different hosts with different failure modes. A bulkhead caps the view-page fan-out so one large family cannot exhaust the connection pool. Reads degrade: if the per-member calls fail, the view page still renders from tags with `FeatureState.status: UNKNOWN` rather than failing the screen. Writes never retry blind — a retry after an unknown PUT outcome could re-apply a stale merge, so the idempotency key is checked first.

### Observability

Trace every request with `X-Request-Id` through to the Whalebone call. Alert on: provisioning failure rate, `PARTIAL` write rate (a rising rate means a downstream contract drift), lock-contention `409`s, breaker state, and `source` distribution on `GET /protection` — the day `SUMMARY_API` appears in production is the day the 16× reduction lands, and it should be visible rather than inferred.

### Security

The Whalebone key stays in the Channel BE credential proxy. The app receives only single-use pairing tokens. MSISDNs are masked in every response and never logged in full. Allow/deny list writes are admin-only and audited with actor and timestamp — a denied domain is a parenting decision with a record.

---

## 12. What blocks build

| # | Decision | Needed from | Impact if unresolved |
|---|---|---|---|
| **P-1** | Per-member websites — impossible downstream. Move to family screen, or keep per-member with "applies to everyone" copy. | Product + Design | **Blocker.** The Websites screen cannot be built either way until this is settled. |
| **P-3** | Ad Blocking: own toggle, or sub-feature of Device Safety. | Product | Low — no contract change either way (§4). Needed for UI build. |
| **D-1** | Category map sign-off, including moving "Malware and scam sites" to Device Safety. | Product | Blocks the content-filter screen. |
| **W-1** | `url-events-api.yaml`. | Whalebone | `sourceChannel` returns `UNKNOWN`; the scam-link detail screen ships degraded. |
| **W-2** | `/events/search` response field list. | Whalebone | Field mapping is inferred; risk of integration-week rework. |
| **W-3** | The family device limit number. | Whalebone | `409 SH-40902` has no message a user can act on. |
| **—** | Summary API delivery date. | Whalebone | View page stays at 1 call but feature status stays `UNKNOWN` until it lands. No contract change when it does. |
| **—** | Device Management auth scheme. | Whalebone | **Unverified** — `Wb-Access-Key`/`Wb-Secret-Key` is confirmed for Events/Content only and assumed for Device Management. `apidocs.whalebone.io` was unreachable from the build environment. |

## 13. Build order

1. **BEFE store + `GET /protection`** — unblocks the view page and the member screen; everything else reads through it.
2. **`POST /protection`** + **`POST /protection/consent`** — one write handler built in two steps: first `services` with provisioning (the write that starts billing) alongside the consent endpoint that gates it, then `filter`/`apps`/`schedule` on the read-modify-write engine (the highest-risk component, used by every section).
3. **`GET /protection/activity`** — threats and scam links now, content and ads behind the `501` until Whalebone releases them.
4. **`POST /protection/pairing`** — needed before on-device features report anything but `APP_NOT_PAIRED`.
5. **`POST /protection/lists`** — last, because P-1 may move the screen it serves.

## 14. Change log

| Version | Date | Change |
|---|---|---|
| 3.0 | 2026-12-07 | Write bodies rewritten to one idiom (array of `{subject, desiredState}`); the two protection writes merged into `POST /protection`, mirroring the read; `ENABLE`/`DISABLE`/`ADD`/`REMOVE` verbs removed; scope is an explicit `membershipIds` list rather than a `scope` enum, so no write has a field combination that passes the schema and then fails; consent split out into `POST /protection/consent`; `REPLACE` removed from the lists; every request object made strict. Still 6 operations. Implements 7 of the 10 findings in `BEFE-POST-Body-Consumability-Review.md`. |
| 2.0 | 2026-12-07 | Rewrite. 12 operations to 6. Fixed the `include` schema defect; unified the three settings writes with per-section `PARTIAL` reporting; added the BEFE-owned lifecycle, consent, alert-state, copy and category-map stores; added ETag and `blockedOnly`; added the `include`-requires-`membershipId` guard and `501` for unreleased content endpoints. Postman collection annotated with the BEFE operation behind every Whalebone call. |
| 1.0 | 2026-12-04 | Initial Layer-3 — 12 operations across 8 paths. |
