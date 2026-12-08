> **SUPERSEDED — Layer-3 v1.0.** Replaced by `BEFE-Protection-API-Contract-Confluence.md` and `BEFE-Protection-HLD-LLD.md` (Layer-3 **v2.0**, 6 operations). Kept for history only; do not build from this page.

# Family Safety — Device Safety & Parental Control: HLD & LLD (BEFE ↔ Whalebone)

Diagrams on this page are Mermaid. Paste each block into a Mermaid Diagram macro (or type `/mermaid`) when you create the page.

| | |
|---|---|
| **Scope** | BEFE Layer-3 — Device Safety, Parental Control, Ad Blocking |
| **Swagger** | Family Safety — BEFE Layer-3, v1.0 — *file retired; see `befe-swagger.json` v2.0* |
| **Contract page** | BEFE Device Safety & Parental Control API Contract |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 4 Dec 2026 |
| **Downstream** | Whalebone Device Management (`retail.apac-01.whalebone.io/3`) · Whalebone Events / URL events / Content (`api.apac-01.whalebone.io/whalebone/2`) · Airtel UCM |

---

# Part A — HLD

## A1. System context (block diagram)

```mermaid
flowchart TB
    subgraph CLIENT[Client tier]
      APP[Thanks App / PageSpace<br/>protection screens]
    end
    subgraph GATEWAY[BEFE / Guardian — Layer-3 gateway]
      L3[/befe/fsc/v1/protection*/]
    end
    subgraph ORCH[Channel BE — Family Safety orchestrator]
      AUTH[AuthZ: token to caller + role]
      UCMC[UCM may-manage check]
      ENS[Provisioning: ensure subscription + device]
      RMW[Read-modify-write engine]
      NORM[Enum normaliser + degrade handler]
    end
    subgraph WB[Whalebone]
      WBM[(Device Management<br/>subscriptions · devices · tags<br/>filter · applications<br/>scheduled-filter · whitelist · blacklist<br/>pair-app · unpair-app)]
      WBS[(Summary API — in dev<br/>devices/protection-status)]
      WBE[(Events · URL events · Content<br/>events/search · urlevents/search<br/>content/search · content/stats)]
    end
    UCM[(Airtel UCM<br/>names · relationship · may-manage)]
    FSC[(FSC / Network /fsc<br/>circle · check-in · SOS<br/>NOT used here)]
    APP -->|HTTPS Bearer| L3
    L3 --> AUTH --> UCMC --> ENS --> RMW --> NORM
    UCMC --> UCM
    ENS --> WBM
    RMW --> WBM
    NORM --> WBS
    NORM --> WBE
    ORCH -. not called .- FSC
```

**Boundary rule:** FSC owns circle membership, check-in and SOS. Whalebone owns device-safety, parental-control and ad-blocking. Layer-3 never calls FSC; Layer-2 never calls Whalebone. The only shared dependency is **UCM**, used by both for names and authorisation.

## A2. Layer map

| Layer | Resources | System of record | Shape |
|---|---|---|---|
| Layer-1 | `/home`, `/members/{membershipId}`, `/history` | FSC + UCM (+ **Whalebone protection status**, new) | aggregate reads |
| Layer-2 | `/checkins`, `/sos` | FSC trigger APIs | merged GET + unified action POST |
| **Layer-3** | `/protection`, `/protection/services`, `/filter`, `/apps`, `/schedule`, `/lists`, `/activity`, `/pairing` | **Whalebone** | status read + unified toggle + per-feature GET/POST |

## A3. Data sources & degrade policy

| Data | Source | On failure |
|---|---|---|
| Service on/off (tags) | Whalebone Device Mgmt | **502 `SH-50303`** — system of record, not degradable |
| Feature protection status | Whalebone Summary API | degrade to `statusSource:DERIVED_FROM_TAGS` + status `UNKNOWN` (**no 5xx**) |
| Filter / apps / schedule settings | Whalebone Device Mgmt | **502 `SH-50303`** on the dedicated endpoints; omitted from `/protection` if only `include=SERVICES` was asked |
| Member names, relationship | UCM | degrade to masked MSISDN (**no 5xx**) |
| May-manage authorisation | UCM | **fail closed → 403 `SH-40301`** (never assume allowed) |
| Blocked activity + counts | Whalebone Events / URL events / Content | `200` with `available:false` when not yet released; `502` on a real failure |

> One asymmetry worth stating explicitly: **name enrichment fails open** (show a masked number), **authorisation fails closed** (deny). A UCM outage must never widen who can disable someone else's protection.

## A4. The four behaviours BEFE hides from the app

| # | Whalebone behaviour | BEFE mitigation |
|---|---|---|
| 1 | Nothing exists at pack purchase — no family, no devices | Lazy provisioning inside the first `ENABLE` (A5) |
| 2 | Every `PUT` is a **full replacement**; omitted fields are cleared | Read-modify-write on every write (B2) |
| 3 | No actor authorisation — any device in the subscription can be changed | UCM may-manage check before any Whalebone call |
| 4 | kebab-case, open-ended enums | Normalise to `UPPER_SNAKE`; unknown → `UNKNOWN` |

## A5. Device lifecycle (state diagram)

```mermaid
stateDiagram-v2
    [*] --> NoFamily: pack not bought
    NoFamily --> FamilyOnly: POST /management/subscriptions<br/>(purchase hook OR first ENABLE)
    note right of FamilyOnly
        Family exists, NO devices, NO tags.
        Family itself is NOT billed.
    end note
    FamilyOnly --> DeviceTagged: first ENABLE<br/>POST /management/devices with service tag
    DeviceTagged --> DeviceTagged: ENABLE/DISABLE a service<br/>GET + PUT device (tags +/- )
    DeviceTagged --> DeviceNoTags: DISABLE every service<br/>PUT device with empty tags
    note right of DeviceNoTags
        STILL PROVISIONED and STILL BILLABLE.
        Settings cleared by Whalebone, not restored on re-enable.
    end note
    DeviceNoTags --> DeviceTagged: ENABLE again<br/>(settings start from scratch)
    DeviceTagged --> Removed: member removed / left Airtel<br/>DELETE /management/devices
    DeviceNoTags --> Removed: member removed<br/>DELETE /management/devices
    note right of Removed
        Billing for this device STOPS.
    end note
    FamilyOnly --> Wiped: family unsubscribes<br/>DELETE /management/subscriptions
    DeviceTagged --> Wiped
    DeviceNoTags --> Wiped
    note right of Wiped
        IRREVERSIBLE: every device, setting,
        allow/deny list and history deleted.
        Re-subscribe starts from scratch.
    end note
    Removed --> [*]
    Wiped --> [*]
```

**Billing consequence:** `DeviceNoTags` is billable. "Disable all services" and "remove member" are different operations with different billing outcomes — the UI must not conflate them.

---

# Part B — LLD

## B1. Flow 1 & 2 — toggle disable (device safety / parental / both), admin or member

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE Layer-3
    participant CBE as Channel BE
    participant UCM
    participant WBM as Whalebone Device Mgmt
    App->>BEFE: POST /protection/services<br/>{ membershipId?, services:[DEVICE_SAFETY,PARENTAL_CONTROL], action:DISABLE }
    BEFE->>CBE: forward + caller MSISDN/role from token
    alt target is another member (flow 2)
        CBE->>UCM: may caller manage membershipId?
        UCM-->>CBE: allowed / denied
        Note over CBE: denied or UCM down -> 403 SH-40301 (fail closed)
    else target is own device (flow 1)
        Note over CBE: no may-manage check needed
    end
    CBE->>CBE: membershipId -> memberMsisdn
    CBE->>WBM: GET /management/subscriptions/{familyId}
    alt 404
        CBE->>WBM: POST /management/subscriptions {subscription_id}
    end
    CBE->>WBM: GET /management/devices/{msisdn}
    alt 404 and action=DISABLE
        CBE-->>BEFE: no-op success (changed:false)
    else 404 and action=ENABLE
        CBE->>WBM: POST /management/devices {device_id, subscription_id, tags:[services]}
    else device exists
        WBM-->>CBE: { tags, name, friendly_name, billable }
        CBE->>CBE: newTags = tags MINUS services (DISABLE) / PLUS services (ENABLE)
        CBE->>WBM: PUT /management/devices/{msisdn}<br/>{ tags:newTags, name, friendly_name }  <-- ALL fields resent
        WBM-->>CBE: updated
    end
    CBE->>CBE: warnings[] (schedule deleted, settings not restored)<br/>activeServices = remaining tags
    CBE-->>BEFE: ServiceToggleData
    BEFE-->>App: 200 { data, status:SUCCESS, traceId }
```

**Why the PUT resends `name` and `friendly_name`:** the Whalebone PUT replaces the whole device object. Sending only `tags` would clear the device's name and friendly name. This is the most common way to corrupt a device record, so the read in step 10 is **mandatory**, not an optimisation.

**Disabling device safety cascades to its features.** After the toggle, `GET /protection` reports `DANGEROUS_DOMAINS` and `SCAM_LINKS` as `DISABLED` with `inactivityReason: SERVICE_DISABLED` — the features are not separately togglable.

## B2. Read-modify-write engine (the full-replacement guard)

Every Layer-3 write goes through one code path. This is the core of the LLD.

```mermaid
flowchart TB
    A[POST write request<br/>delta only] --> B[Resolve target: membershipId -> msisdn]
    B --> C[AuthZ: own device? else UCM may-manage]
    C -- denied --> E403[403 SH-40301]
    C -- ok --> D[GET current object from Whalebone]
    D -- 404 --> D4{action}
    D4 -- DISABLE / REMOVE --> NOOP[200 no-op, changed:false]
    D4 -- ENABLE --> PROV[provision: POST device with tags]
    D -- 200 --> E[Merge: apply ONLY the delta keys<br/>onto the full current object]
    E --> F[Validate merged object<br/>whole hours · appId in catalogue · enum known]
    F -- invalid --> E400[400 SH-40001 with field]
    F -- valid --> G[PUT the COMPLETE object back]
    G -- TOO_MANY_RECORDS --> E409[409 SH-40902]
    G -- 5xx / timeout --> E502[502 SH-50303 / 504 SH-50401]
    G -- 200 --> H[Normalise enums · build warnings]
    H --> I[200 data + status:SUCCESS]
```

| Write endpoint | Object read first | Merge key | Consequence if skipped |
|---|---|---|---|
| `POST /protection/services` | device (`tags`,`name`,`friendly_name`) | tag set | name/friendly_name cleared; other services switched off |
| `POST /protection/filter` | `/filter` (`threats`,`contents`) | threatType / contentType | every unlisted threat & content type unblocked — **incl. ad blocking** |
| `POST /protection/apps` | `/applications` | appId | every unlisted app unblocked |
| `POST /protection/lists` | `/whitelist` or `/blacklist` | domain | whole list replaced |
| `POST /protection/schedule` | — (full set always supplied by the screen) | contentType | n/a — the screen owns the whole schedule |

> `POST /protection/schedule` is the one write that does not need a pre-read, because the schedule screen always holds and submits the complete schedule for the member. If that UI assumption changes, it must move to read-modify-write too.

## B3. Flow 3 — family view page (with Summary API fallback)

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE Layer-3
    participant CBE as Channel BE
    participant WBS as Whalebone Summary API
    participant WBM as Whalebone Device Mgmt
    participant UCM
    App->>BEFE: GET /protection  (no membershipId = whole family)
    BEFE->>CBE: forward
    CBE->>UCM: resolve familyId + member names (parallel)
    CBE->>WBS: GET /management/subscriptions/{familyId}/devices/protection-status
    alt Summary API available
        WBS-->>CBE: devices[] -> services[] -> features[] + status + inactivity_reason
        CBE->>CBE: statusSource = SUMMARY_API
    else Summary API in development / fails
        CBE->>WBM: GET /management/subscriptions/{familyId}/devices
        WBM-->>CBE: devices + tags (= which services are ON)
        loop per member shown
            CBE->>WBM: GET /management/devices/{msisdn}/filter
            CBE->>WBM: GET /management/devices/{msisdn}/applications
            CBE->>WBM: GET /management/devices/{msisdn}/scheduled-filter
        end
        CBE->>CBE: statusSource = DERIVED_FROM_TAGS<br/>feature status = UNKNOWN (no on-device signal)
    end
    UCM-->>CBE: display names (degrade -> masked MSISDN)
    CBE->>CBE: normalise kebab -> UPPER_SNAKE
    CBE-->>BEFE: ProtectionStatusData
    BEFE-->>App: 200 { data, status:SUCCESS, traceId }
```

**Fan-out cost.** The fallback is `1 + 3n` calls for an *n*-member family. Mitigations until the Summary API ships:
- `include=SERVICES` returns on/off only → **1 call** (used by the view page's status refresh).
- Per-member feature reads are issued **in parallel**, capped by a bulkhead (B6).
- A short-TTL cache (B5) serves repeat page opens.
- The same status is folded into Layer-1 `/home`, so the view page does not pay this twice.

**App contract:** when `statusSource` is `DERIVED_FROM_TAGS`, feature `status` is `UNKNOWN` and **must render as "status unavailable", never as "off"**. Showing `UNKNOWN` as off would tell a parent their child is unprotected when they may be protected.

## B4. Flow 4 — feature detail screens (fan-out)

```mermaid
flowchart TB
    subgraph SCREEN[Feature detail screen]
      S1[Content filtering]
      S2[App blocking]
      S3[Device safety]
      S4[Ad blocking]
    end
    S1 --> F1[GET /protection/filter] --> W1[(/management/devices/MSISDN/filter)]
    S1 --> F2[GET /protection/activity?category=CONTENT] --> W2[(/content/search + /content/stats)]
    S2 --> F3[GET /protection/apps] --> W3[(/management/devices/MSISDN/applications)]
    S3 --> F4[GET /protection/activity?category=THREATS] --> W4[(/events/search)]
    S3 --> F5[GET /protection/activity?category=SCAM_LINKS] --> W5[(/urlevents/search)]
    S3 --> F1
    S4 --> F6[GET /protection/activity?category=ADS] --> W2
    S4 --> F1
```

| Screen element | BEFE call | Notes |
|---|---|---|
| Content filter switches | `GET /protection/filter` | complete content-type catalogue |
| "N items blocked" tile | `GET /protection/activity?category=CONTENT&countsOnly=true` | counts only, no event list |
| Blocked content history | `GET /protection/activity?category=CONTENT` | paged via `cursor` |
| Apps blocked list | `GET /protection/apps` | whole catalogue + blocked flag |
| Threats blocked | `GET /protection/activity?category=THREATS` | Events API, `scroll=true` paging |
| Scam links blocked | `GET /protection/activity?category=SCAM_LINKS` | URL events API, ≤90 days, `device_id` repeats up to 50 members |
| Ads blocked count | `GET /protection/activity?category=ADS&countsOnly=true` | Content API with `content_types=advertisement` |

**Counting rule to carry into the UI:** a record counts once in `total` and once under **each** of its content types and apps, so per-type counts can sum to more than `total`. Do not compute "other" as `total − Σ(types)`.

**Availability:** `CONTENT` and `ADS` return `200` with `available:false` / `unavailableReason: CONTENT_API_NOT_RELEASED` until **18 Dec 2026**. `THREATS` and `SCAM_LINKS` work now. Retention is 90 days everywhere; a wider `fromDate` is clamped and reported via `RETENTION_EXCEEDED`.

## B5. Flow 5 — content filter schedule

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE Layer-3
    participant CBE as Channel BE
    participant WBM as Whalebone Device Mgmt
    App->>BEFE: GET /protection/schedule?membershipId=MEM002
    BEFE->>CBE: forward
    CBE->>WBM: GET /management/devices/{msisdn}/scheduled-filter
    WBM-->>CBE: contents[] { content_type, blocking_schedule{mon:[{start,end}]} }
    CBE->>CBE: map to schedules[] { contentType, blockingSchedule[{day,slots}] }
    CBE-->>BEFE: ScheduleData
    BEFE-->>App: 200 schedule
    App->>BEFE: POST /protection/schedule { membershipId, schedules[] }
    BEFE->>CBE: forward
    CBE->>CBE: validate WHOLE HOURS (HH:00) -> else 400 SH-40001
    CBE->>WBM: GET /management/devices/{msisdn}/filter
    WBM-->>CBE: current content types
    CBE->>CBE: any scheduled contentType NOT blocked in /filter -> warnings[] (not an error)
    CBE->>WBM: PUT /management/devices/{msisdn}/scheduled-filter<br/>{contents:[{content_type, blocking_schedule{mon:[...]}}]}
    WBM-->>CBE: saved
    CBE-->>BEFE: ScheduleData + warnings
    BEFE-->>App: 200 { data, status:SUCCESS }
```

| LLD rule | Implementation |
|---|---|
| Whole hours only | regex `^([01][0-9]\|2[0-3]):00$` on `startTime`/`endTime`; reject `400 SH-40001` with `field` |
| Schedule needs the content type ON | pre-read `/filter`; mismatch → `warnings[]`, save still proceeds (the parent may switch the type on next) |
| Day mapping | `blockingSchedule[{day:MON, slots:[…]}]` ⇄ `blocking_schedule.mon` (array ⇄ keyed object, `start`/`end`) |
| Parental control off deletes schedules | surfaced as a `warnings[]` entry on the **toggle** response, before the data is lost |

## B6. Flow 6 — allow / deny list (family level, admin only)

```mermaid
sequenceDiagram
    autonumber
    participant App
    participant BEFE as BEFE Layer-3
    participant CBE as Channel BE
    participant WBM as Whalebone Device Mgmt
    App->>BEFE: GET /protection/lists
    BEFE->>CBE: forward
    CBE->>CBE: caller is ADMIN? else 403 SH-40301
    Note over CBE: membershipId present -> 400 SH-40002<br/>(per-device lists do not exist at Whalebone)
    par merged read
        CBE->>WBM: GET /management/subscriptions/{familyId}/whitelist
    and
        CBE->>WBM: GET /management/subscriptions/{familyId}/blacklist
    end
    WBM-->>CBE: allow + deny domains
    CBE-->>BEFE: ListsData { allowList[], denyList[] }
    BEFE-->>App: 200
    App->>BEFE: POST /protection/lists { listType:DENY, action:ADD, domains[] }
    BEFE->>CBE: forward
    CBE->>WBM: GET .../blacklist  (read-modify-write)
    WBM-->>CBE: current list
    CBE->>CBE: ADD -> union (already present -> skippedDomains)<br/>REMOVE -> difference<br/>REPLACE -> overwrite
    CBE->>WBM: PUT .../blacklist  (complete list)
    WBM-->>CBE: saved
    CBE-->>BEFE: ListsActionData { appliedDomains, skippedDomains, listSize, appliesTo:ALL_FAMILY_DEVICES }
    BEFE-->>App: 200
```

**Design answer to the "separate API for subscriptionId" ask:** `/protection/lists` takes **no `membershipId`** at all. It is family-scoped by construction, admin-gated, and returns `appliesTo: ALL_FAMILY_DEVICES` so the UI can state plainly that the list covers every device. A `membershipId` is a `400 SH-40002` rather than being silently ignored — an ignored parameter would let the UI imply per-device lists that do not exist.

## B7. Cross-cutting LLD

### Caching

| Data | TTL | Key | Invalidate on |
|---|---|---|---|
| Protection status (`/protection`) | 30 s | `familyId` (+`membershipId`) | any `POST /protection/*` for that family |
| Filter / apps catalogue | 60 s | `msisdn` + resource | the matching `POST` |
| App + threat catalogues (static lists) | 15 min | global | deploy / manual flush |
| UCM names | 5 min | `familyId` | membership change |
| Activity pages | **not cached** | — | cursor is ~60 s downstream |
| Allow/deny lists | 60 s | `familyId` | `POST /protection/lists` |

Every write **evicts** the affected read keys before returning, so the screen that triggered the write re-reads fresh state.

### Idempotency & concurrency

| Concern | Handling |
|---|---|
| Repeat toggle (double tap) | Target state is absolute (`ENABLE`/`DISABLE`, not "flip"), so a repeat is a no-op returning `changed:false` |
| Two admins editing the same device | Whalebone has no ETag/If-Match, so last-write-wins. BEFE narrows the window by reading immediately before the PUT and serialising writes **per `msisdn`** (short lock / single-flight) |
| Retry after a timeout | Writes are naturally idempotent (absolute target state), so a retry is safe — `PUT` of the same merged object yields the same result |
| Partial multi-service toggle | `results[]` reports each service separately; a failure after the first PUT returns `502` with the services already applied listed in `results[]` |

### Resilience (same pattern as the FSC adapter)

| Setting | Value | Note |
|---|---|---|
| Circuit breaker | per Whalebone host (Device Mgmt vs Events/Content separately) | an Events outage must not block toggles |
| `@Retry` | 2 attempts, exponential backoff, **GET only** | writes are retried only on connect/timeout, never on a 4xx |
| Timeout | 3 s connect / 5 s read | `504 SH-50401` on breach |
| Bulkhead | caps parallel per-member fan-out in `/protection` fallback | protects against a large family stampeding Whalebone |
| `CallNotPermittedException` | → `502 SH-50303` with `CIRCUIT_IN_OPEN_STATE` in the log, not a 500 | matches the Layer-1/2 handler |

### Observability

| Signal | Why |
|---|---|
| `traceId` on every downstream call | one id App → BEFE → Channel BE → Whalebone |
| `protection_status_source{source=SUMMARY_API\|DERIVED_FROM_TAGS}` | tells us when the Summary API is actually live, and how often the page shows `UNKNOWN` |
| `protection_degrade_total{dependency=ucm_name\|summary_api}` | the silent soft-fail counter — a degrade must never be invisible |
| `protection_provision_total{step=subscription\|device}` | how often lazy provisioning fires = how often the purchase hook was missed |
| `protection_rmw_conflict_total` | per-msisdn write serialisation contention |
| `whalebone_call_duration{endpoint,outcome}` | per-endpoint latency/errors |

### Security

| Rule | Implementation |
|---|---|
| Whalebone API key never reaches the handset | all Whalebone calls are server-side; `/protection/pairing` returns only a single-use token |
| Pairing tokens are single use | a second `PAIR` issues a new token and invalidates the previous one |
| `familyId` is never app-supplied | resolved from the token via UCM; prevents cross-family access by parameter tampering |
| AuthZ fails closed | UCM unavailable → `403`, never "assume allowed" |
| Destructive calls are not exposed | `DELETE subscription` / `DELETE device` are not Layer-3 endpoints; they sit behind membership/billing flows with explicit confirmation |

## B8. Error mapping (Whalebone → BEFE)

| Whalebone | BEFE | Note |
|---|---|---|
| `404` on subscription | auto-create, then continue | not surfaced to the app |
| `404` on device, `ENABLE` | auto-create with tags, then continue | not surfaced |
| `404` on device, `DISABLE` | `200` no-op, `changed:false` | nothing to turn off is not an error |
| `404` on device, feature GET/POST | `404 SH-40402` "device not provisioned — enable the service first" | distinct from member-not-found |
| `TOO_MANY_RECORDS` | `409 SH-40902` | family device limit; exact limit is an open item |
| `401`/`403` from Whalebone | `502 SH-50303` | our credential problem, **not** the caller's — never pass through as 401/403 |
| unknown enum value | pass through as `UNKNOWN` | never a parse failure |
| `5xx` / connection error | `502 SH-50303` | |
| timeout | `504 SH-50401` | |
| Content API not released | `200` + `available:false` | not an error state |

> Mapping Whalebone's `401`/`403` to `502` rather than passing them through matters: those mean *our* integration credentials are wrong. Returning `401` to the app would make the user re-login, which cannot fix it.

## B9. Build order

| # | Step | Depends on | Notes |
|---|---|---|---|
| 1 | Whalebone adapter: client, auth, circuit breaker, enum normaliser | — | two hosts, two credential sets |
| 2 | Provisioning (ensure subscription / device) + `POST /protection/services` | 1 | unblocks every toggle screen (flows 1 & 2) |
| 3 | `GET /protection` in `DERIVED_FROM_TAGS` mode | 1,2 | view page works before the Summary API ships (flow 3) |
| 4 | `GET·POST /protection/filter` and `/apps` | 1, read-modify-write engine | feature detail + settings (flow 4) |
| 5 | `GET·POST /protection/schedule` | 4 (needs `/filter` pre-read) | flow 5 |
| 6 | `GET·POST /protection/lists` | 1 | flow 6 — gate on the open product decision |
| 7 | `GET /protection/activity` — `THREATS`, `SCAM_LINKS` | 1 | available now |
| 8 | `GET /protection/activity` — `CONTENT`, `ADS` | 7 | ship behind `available:false` until 18 Dec 2026 |
| 9 | Switch `GET /protection` to `SUMMARY_API` | 3 + Whalebone delivery | one-line source swap; the contract does not change |
| 10 | Fold protection status into Layer-1 `/home` + `/members/{id}` | 3 or 9 | keeps the view page on one call |
| 11 | `POST /protection/pairing` | 1 | needed before on-device DNS protection can report status |

## B10. Open items

Carried from the contract page §17 — the ones that change the LLD:

| # | Item | LLD effect |
|---|---|---|
| 1 | Summary API in development | steps 3 → 9; `UNKNOWN` status on the view page until it ships |
| 2 | Tag-driven feature switching in development | removing a tag may not yet stop the blocking; do not promise it in UI copy |
| 3 | Content API from 18 Dec 2026 | `available:false` path must be built, not stubbed |
| 4 | Allow/deny list usage undecided | step 6 is gated |
| 5 | Family device limit unknown | `409 SH-40902` message copy |
| 6 | Threat type catalogue not supplied | `threatType` stays an open string |
| 7 | Pack-purchase hook reliability | lazy provisioning already covers it; affects the `protection_provision_total` reading only |

---

## Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 4 Dec 2026 | First version. HLD (context, layer map, degrade policy, device lifecycle) + LLD (per-flow sequences for all six flows, read-modify-write engine, caching, idempotency, resilience, observability, security, error mapping, build order). |
