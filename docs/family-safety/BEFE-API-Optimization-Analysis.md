# Family Safety — BEFE API Optimization Analysis

| | |
|---|---|
| **Scope** | All three BEFE layers: Layer-1 (aggregate reads), Layer-2 (Check-in & SOS), Layer-3 (Device Safety & Parental) |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 4 Dec 2026 |
| **Status** | Analysis — items 1–4 need an app-team decision before the contract changes |

---

## 1. Current surface (measured, not estimated)

| Layer | Paths | Operations | Definitions |
|---|---|---|---|
| Layer-1 — `/home`, `/members/{id}`, `/history` | 3 | 3 | 15 |
| Layer-2 — `/checkins`, `/sos` | 2 | 4 | 17 |
| **Layer-3 — `/protection*`** | **8** | **12** | **39** |
| **Total** | **13** | **19** | **71** |

Layer-1 and Layer-2 are already tight: one aggregate read per screen, and Layer-2 was deliberately collapsed (13 paths → 5 → 2) with merged GETs and unified action POSTs. **Layer-3 carries 63% of the operations for one domain** and is where all the headroom is.

---

## 2. A defect that must be fixed either way

`GET /protection` advertises `include=SERVICES|FILTER|APPS|SCHEDULE`, but the response schema cannot carry three of those four:

```
include enum            : [SERVICES, FILTER, APPS, SCHEDULE]
ProtectionStatusData    : familyId, statusSource, statusAsOf, members[]
MemberProtectionStatus  : membershipId, memberMsisdn, memberDisplayName,
                          role, deviceProvisioned, billable, services[]
fields for FILTER/APPS/SCHEDULE : NONE
```

So `include=FILTER` is a parameter the server can accept and then silently ignore. There are only two honest resolutions, and they point in opposite directions:

| Option | Effect on surface |
|---|---|
| **(a)** Drop `FILTER`/`APPS`/`SCHEDULE` from `include`, keep the three dedicated GETs | `include` degenerates to a single value → drop it entirely. Surface stays at 12 ops. |
| **(b)** Add `filter`/`apps`/`schedule` to `MemberProtectionStatus`, drop the three dedicated GETs | **Surface 12 → 9 ops, and the member settings screen goes from 4 round-trips to 1.** |

**(b) is strictly better** and is the basis of everything below. This is my own duplication from the Layer-3 build — the dedicated GETs and the `include` param were two designs for the same job that both shipped.

---

## 3. Per-screen round-trips, today vs. target

### 3.1 Member settings screen (device safety + parental detail) — the worst case

| | Calls |
|---|---|
| **Today** | `GET /protection?membershipId` + `GET /protection/filter` + `GET /protection/apps` + `GET /protection/schedule` = **4 BEFE round-trips** |
| **Target** | `GET /protection?membershipId&include=SERVICES,FILTER,APPS,SCHEDULE` = **1 BEFE round-trip** |

**4 → 1 (−75%).** Downstream stays 4 Whalebone calls, but they run in parallel inside one request instead of 4 serial app round-trips over mobile latency. On a 150 ms RTT that is ~600 ms → ~200 ms.

### 3.2 Saving content filter and app blocking together

| | Calls |
|---|---|
| **Today** | `POST /protection/filter` (GET+PUT) + `POST /protection/apps` (GET+PUT) = **2 BEFE round-trips**, 4 Whalebone |
| **Target** | `POST /protection/settings {filter, apps}` = **1 BEFE round-trip**, 4 Whalebone (pre-reads parallel) |

**2 → 1 (−50%).** Also removes a partial-failure state: today filter can save and apps fail, leaving the screen half-applied with no transaction boundary. One endpoint gives one `results[]` and one place to report partial application.

### 3.3 Family view page (n = 5 members)

| Mode | Whalebone calls |
|---|---|
| Summary API live | **1** |
| Fallback (tags + per-member reads) | **1 + 3n = 16** |

**A 16× downstream reduction, already designed** — `GET /protection` switches source with no contract change. This is the single biggest optimization available and it is **gated on Whalebone delivering the Summary API**, not on anything we build. Worth tracking as a dependency, not as work.

### 3.4 Allow/deny list

`GET /protection/lists` folds into `GET /protection?include=LISTS` (family-scoped, same 2 downstream calls). Removes one operation at zero cost.

---

## 4. Target surface

| Operation | Replaces |
|---|---|
| `GET /protection` (`include=SERVICES\|FILTER\|APPS\|SCHEDULE\|LISTS`) | `GET /protection`, `/filter`, `/apps`, `/schedule`, `/lists` — **5 → 1** |
| `POST /protection/services` | unchanged (already unified: multi-service, ENABLE/DISABLE) |
| `POST /protection/settings` | `POST /protection/filter`, `/apps`, `/schedule` — **3 → 1** |
| `POST /protection/lists` | unchanged (family-scoped, admin-only) |
| `GET /protection/activity` | unchanged (already unified across 4 categories) |
| `POST /protection/pairing` | unchanged |

| Layer | Today | Target |
|---|---|---|
| Layer-1 | 3 | 3 |
| Layer-2 | 4 | 4 |
| **Layer-3** | **12** | **6** |
| **Total** | **19** | **13** |

**Layer-3 halves (−50%); the whole BEFE surface drops 31%** — with every one of the six user flows still covered.

### Guard that comes with it

`include` values beyond `SERVICES`/`LISTS` **require `membershipId`**. Asking for `FILTER` family-wide is a `400`, because that is exactly the `3n` fan-out. The expensive request becomes *unrepresentable* rather than merely discouraged — better than a rate limit or a code review catching it later.

---

## 5. Payload optimization (independent of the surface work)

The app and content catalogues are **global and semi-static**; only the per-member `blocked` flags change. Today every settings-screen open re-downloads the whole catalogue.

| Payload | Size (approx.) | Volatility |
|---|---|---|
| App catalogue (~300 apps × ~60 B) | **~18 KB** | changes on Whalebone catalogue updates |
| Content types (20 × ~40 B) | ~0.8 KB | rarely |
| Threat types (~15) | ~0.6 KB | rarely |
| Per-member blocked flags | < 1 KB | every edit |

**Options**
- **ETag / `If-None-Match`** on `GET /protection` responses containing catalogue data → `304` after first load. No surface change, ~18 KB saved per settings open. **Recommended.**
- **`blockedOnly=true`** for refresh-after-save (flags only, no catalogue). No surface change.
- Split catalogue into its own cacheable resource — rejected: adds an operation to save bytes ETag already saves.

Also already in place and worth keeping: `countsOnly` on `/protection/activity`, and the `properties` subset filter added to FSC `device/status/fetch`.

---

## 6. What I would NOT optimize, and why

Reducing the count further is possible but would cost more than it saves.

| Tempting | Why not |
|---|---|
| **One mega `GET /dashboard`** across L1+L2+L3 | Couples three failure domains and three cache TTLs into one response. SOS must be read live; protection status is cacheable 30 s; history is cacheable minutes. One slow dependency would stall the whole screen, and any write would invalidate everything. The layer split *is* the optimization. |
| **Merge Layer-2 and Layer-3** | Different systems of record (FSC vs Whalebone), different degrade rules (FSC failure = 502; Summary API failure = `UNKNOWN`), different auth (SOS is time-critical, protection needs UCM may-manage). Merging would force the strictest rule on everything. |
| **Drop the GET-before-PUT** | That read **is** the full-replacement guard. Removing it to save a call silently clears tags, names, threat types and app lists. The one place a call must not be saved. |
| **Fold `/protection/pairing` into `/services`** | It returns a single-use secret and has its own lifecycle. Mixing token issuance into a toggle invites logging a credential. |
| **Drop `Member.protectionSummary` from Layer-1** as duplicated by `/protection` | Different screens: home needs a badge, the protection page needs full features. Both are projections of one Summary API call that is already cached — the roll-up is free. |
| **Batch `/filter` and `/apps` across members** | Whalebone exposes no bulk endpoint. The `3n` is a downstream constraint; the fix is the Summary API (§3.3), not a BEFE loop. |
| **Collapse `GET /protection/activity`'s 4 categories into separate endpoints** | It is already the unified form — 4 downstream APIs behind one operation. Splitting would be the opposite of this exercise. |

---

## 7. Recommendation

| # | Item | Surface | Effort | Needs app-team sign-off |
|---|---|---|---|---|
| 1 | Fix the `include` defect via option **(b)** — merge the 3 GETs into `GET /protection` | 12 → 9 | S | **Yes** (removes 3 endpoints) |
| 2 | Unify the 3 write endpoints into `POST /protection/settings` | 9 → 7 | S | **Yes** |
| 3 | Fold `GET /protection/lists` into `include=LISTS` | 7 → 6 | XS | **Yes** |
| 4 | `membershipId` guard on member-scoped `include` values | — | XS | No (new validation) |
| 5 | ETag / `If-None-Match` for catalogue payloads | — | S | No (additive) |
| 6 | Track the Summary API as a delivery dependency (16× win) | — | — | No |

Items 1–3 are one coordinated contract change. Doing them separately would churn the app team three times, so they should ship together as **Layer-3 v2.0** — and the right moment is **now**, before anyone builds against v1.0.

**Net: 19 → 13 operations (−31%), Layer-3 12 → 6 (−50%), member settings screen 4 → 1 round-trips (−75%), ~18 KB saved per settings open — with all six flows still covered and no loss of the safety guards.**

---

## 8. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 4 Dec 2026 | First analysis. Measured surface across all three layers; found and documented the `include` schema defect; per-screen round-trip comparison; target surface; explicit list of rejected optimizations. |
