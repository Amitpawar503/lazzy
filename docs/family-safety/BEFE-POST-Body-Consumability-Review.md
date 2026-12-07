# BEFE POST bodies — consumability review

> **Status: 7 of 10 findings implemented as protection v3.0.** See *Resolution* below. One rejection in
> this review was **reversed** — merging the two protection writes — and the reasoning is recorded
> there rather than quietly dropped. F-5, F-9 and F-10 remain open and are Layer-2.

| | |
|---|---|
| **Scope** | Every write body in the BEFE layer — 4 in `befe-swagger.json` v2.0 (protection), 2 in `befe-layer2-swagger.json` v1.4 (check-in, SOS). Layer-1 is read-only. |
| **Question** | Can the POST bodies be simplified and made easier to consume? |
| **Answer** | **Yes — ten findings, all verified against the specs rather than asserted.** One is a defect that will produce wrong behaviour in production; three are undefined or unenforceable states; the rest are consistency costs the app team pays on every integration. |
| **Verdict** | 9 of 10 worth fixing. The single most valuable change is **not** in a body at all — it is the identifier the bodies accept (**F-1**). |

---

## Findings

| # | Finding | Severity | Breaking | Resolution |
|---|---|---|---|---|
| **F-1** | **Three different identifiers for one person across the layer** — a read gives you an id neither write layer accepts | **High** | Yes | **Fixed for protection** in v3.0 (`membershipIds`, same id the read returns). Layer-2 open |
| **F-2** | `schedule` replaces while `filter` and `apps` merge — **in the same body**, with the difference stated only in prose | **High** | No (additive) | **Fixed** — the replace semantics are now in the field description in the schema, not prose. Asymmetry kept; see §Resolution |
| **F-3** | `{block:[x], unblock:[x]}` has **no defined outcome** | **High** | Yes (narrow) | **Fixed** — `AppToggle {appId, blocked}`; the state cannot be expressed |
| **F-4** | `membershipId` optional on `/protection/services`, where omitting it means **the whole family** | **High** | Yes (narrow) | **Fixed** — `membershipIds` required, `minItems: 1` |
| **F-5** | `CheckinActionRequest` — 12 fields, 1 required, 5 actions; `DISMISS` uses 2 and must ignore 10 | Medium | Yes | Open — Layer-2 |
| **F-6** | Two idioms for "set a flag" in one body: `[{id, blocked}]` and `block[]`/`unblock[]` | Medium | Yes (narrow) | **Fixed** — one idiom, `{subject, desiredState}`, everywhere |
| **F-7** | `requestConsent` is a boolean that changes what `ENABLE` does | Medium | Yes (narrow) | **Fixed** — consent is now its own operation, `POST /protection/consent` |
| **F-8** | Moving a domain between allow and deny is **not expressible** in one call | Medium | No (additive) | **Fixed** — one call: `{allow:[{d,listed:false}], deny:[{d,listed:true}]}` |
| **F-9** | SOS location is a **string** `"19.0760,72.8777"` while the rest of the product uses typed lat/long | Medium | Yes | Open — Layer-2 |
| **F-10** | Two idempotency mechanisms — header in Layer-3, in-body client id in Layer-2 | Low | No | Open — Layer-2 in-body client id unchanged |

---

## F-1 — Three identifiers for one person (the headline)

Counted across the three specs:

| Spec | `memberId` | `membershipId` | `msisdn` |
|---|---|---|---|
| Layer-1 (reads) | **5** | 8 | 25 |
| Layer-2 (check-in, SOS) | 0 | **0** | 30 |
| Layer-3 (protection) | 0 | **35** | 23 |

So the app's actual flow is:

1. `GET /home` → members list → each carries **`memberId`**
2. Write a check-in → `POST /checkins` wants **`targetMsisdns`**
3. Write a protection toggle → `POST /protection/services` wants **`membershipId`**

**The identifier returned by the read is accepted by neither write.** The client has to hold a three-way mapping to use the API it just read from. And Layer-1 is inconsistent with itself: the path is `/members/{membershipId}` while the `Member` object it returns exposes `memberId`.

This is worse than any single body's shape. No amount of tidying the bodies helps while a developer cannot carry an id from a response into a request.

**Fix.** One identifier, `membershipId`, as the primary key for a person in every BEFE request and response. `msisdn` stays in responses as display data — masked — and stops being an input.

```json
// POST /checkins  — before
{ "action": "CREATE", "targetMsisdns": ["919812300002"], "message": "Reached home yet?" }

// after
{ "action": "CREATE", "create": { "targets": ["MEM-0002"], "message": "Reached home yet?" } }
```

Beyond consumability: `msisdn` as an input means a phone number in every check-in request body and in every log line that captures one. `membershipId` is not PII.

**Cost.** Layer-1 renames `memberId` → `membershipId` (it already uses that name in its own path). Layer-2 switches from MSISDN to membershipId and resolves to MSISDN server-side, which it already does for every other downstream call.

---

## F-2 — One body, two mutation semantics

`POST /protection/settings` takes three sections. Verified from the spec:

| Section | Schema | Documented semantics |
|---|---|---|
| `filter` | `FilterDelta` | *"Only what changed."* → **merge** |
| `apps` | `AppsDelta` | *"Only what changed."* → **merge** |
| `schedule` | `ScheduleSection` | *"Full set of entries for the categories named; an empty `entries` clears them"* → **replace** |

Two sections merge, one replaces, and the difference lives in a property description. A developer who has internalised "send the delta" — which the endpoint's own summary says, twice — will send one schedule entry and silently delete the others.

That is the same class of bug as Whalebone's full-replacement PUTs, which this entire layer exists to absorb. We reproduced it one level up.

**Fix.** Make the semantics explicit and uniform: every section takes `mode: MERGE | REPLACE`, default `MERGE`.

```json
{ "membershipId": "MEM-0002",
  "filter":   { "mode": "MERGE", "categories": [ { "category": "SOCIAL_MEDIA", "blocked": true } ] },
  "schedule": { "mode": "REPLACE",
                "entries": [ { "category": "GAMES_AND_STREAMING",
                               "days": ["MON","TUE","WED","THU","FRI"],
                               "startTime": "20:00", "endTime": "23:00" } ] } }
```

One rule for all three sections, visible at the call site. Wiping a schedule becomes something you typed, not something you inherited.

---

## F-3 — An undefined state the schema permits

```json
{ "membershipId": "MEM-0002", "apps": { "block": ["tiktok"], "unblock": ["tiktok"] } }
```

This is valid against the schema. Nothing in `befe-swagger.json`, the API contract or the HLD defines the outcome — I checked all three. Whatever the implementation does becomes the contract by accident, and it will differ from whatever the next implementation does.

**Fix** — see F-6: the uniform shape makes it unrepresentable, which is better than defining a precedence rule nobody will remember.

---

## F-4 — A missing field means "apply to everyone"

```json
{ "services": ["PARENTAL_CONTROL"], "action": "DISABLE" }   // valid — disables for the WHOLE FAMILY
```

`membershipId` is optional, and omitting it fans the write out across every member. A client bug that drops the field — an unset variable, a serialiser that omits nulls, a mis-keyed map — turns "disable for Riya" into "disable for the family". It validates, it returns `200`, and `results[]` reports every member as a success.

Verified contrast within the same spec: `/protection/settings` and `/protection/pairing` both make `membershipId` **required**; `/protection/lists` omits it entirely. So the one write where the field is optional is the one where omitting it is most damaging.

**Fix.** Make the scope explicit and non-defaultable.

```json
{ "scope": "MEMBER", "membershipIds": ["MEM-0002"], "services": ["PARENTAL_CONTROL"], "action": "DISABLE" }
{ "scope": "FAMILY",                                "services": ["PARENTAL_CONTROL"], "action": "DISABLE" }
```

A dropped field is now a `400`, not a family-wide disable. `membershipIds` as an array also lets "enable for Riya and Aarav" be one call, matching the existing multi-service design.

---

## F-5 — `CheckinActionRequest` is a union type with the tags filed off

Measured from the spec: **12 properties, 1 required (`action`), 5 actions.**

| `action` | Fields that apply | Fields that must be left unset |
|---|---|---|
| `CREATE` | 8 | 3 |
| `RESPONSE` | 4 | 7 |
| `DISMISS` | 1 | 10 |
| `PAUSE` | 1 | 10 |
| `RESUME` | 1 | 10 |

Which fields apply is encoded in `[CREATE]` / `[RESPONSE]` brackets **inside description strings**. Consequences that are not stylistic:

- **Codegen produces one class with 12 nullable fields.** The compiler cannot tell a developer that `scheduleDays` is meaningless on a `DISMISS`.
- **The schema validates nonsense.** `{action:"DISMISS", scheduleDays:["WEEKDAYS"], responseAction:"OKAY"}` is a valid request.
- **`required` carries almost no information.** One of 12 fields is required, so every real precondition — `checkinId` on `RESPONSE`, `targetMsisdns` on `CREATE` — is unenforced prose.

Swagger 2.0 cannot express "if `action=CREATE` then `targets` is required" (`oneOf`/`discriminator` need OpenAPI 3.0). But nesting the action-specific payload gets most of the benefit **within Swagger 2.0**:

```json
{ "action": "CREATE",
  "create": { "targets": ["MEM-0002"], "message": "Reached home yet?",
              "schedule": { "type": "PERIODIC", "time": "09:00",
                            "days": ["WEEKDAYS"], "startDate": "2026-12-01" } } }

{ "action": "RESPONSE", "checkinId": "chk-91",
  "response": { "status": "OKAY", "text": "at home" } }

{ "action": "DISMISS", "checkinId": "chk-91" }
```

Each sub-object becomes its own definition, so codegen emits `CheckinCreate` and `CheckinResponse` with their **own** `required` lists that Swagger *can* enforce. The invalid-state space shrinks from "any of 11 fields in any combination" to "possibly the wrong one of two sub-objects". The five flat schedule fields collapse into one `schedule` object, which is one concept and was always one concept.

**I would not apply this to SOS.** `SosActionRequest` is 5 properties with at most 3 relevant per action — small enough that nesting costs more clarity than it buys. The fixes SOS needs are F-1 and F-9, not restructuring. Applying one pattern uniformly because it helped elsewhere is how APIs get bloated.

---

## F-6 — Two ways to say the same thing, in one body

```json
"filter": { "categories": [ { "category": "SOCIAL_MEDIA", "blocked": true } ] }   // item + state
"apps":   { "block": ["tiktok"], "unblock": ["instagram"] }                        // parallel arrays
```

Both express "set a boolean on an item". Two idioms, one body — so a developer learns the shape twice and cannot reuse a helper across sections.

**Fix.** One idiom everywhere — the item-and-state form, because it is the one that cannot contradict itself (F-3).

```json
"apps": { "mode": "MERGE", "apps": [ { "appId": "tiktok",    "blocked": true },
                                     { "appId": "instagram", "blocked": false } ] }
```

Every section of every protection write then reads as *a list of things with a desired state*, plus a `mode`. That is one concept to learn for the whole surface.

---

## F-7 — A boolean that changes the verb

`requestConsent: true` on `ENABLE` means *"do not enable; send a consent request instead and make no Whalebone call at all."* That is a different operation sharing an endpoint, selected by a flag that sits beside the `action` enum whose job is to select the operation.

It also admits a meaningless combination: `{action: "DISABLE", requestConsent: true}` validates.

**Fix.** Fold it into the enum it belongs in:

```json
{ "scope": "MEMBER", "membershipIds": ["MEM-0003"],
  "services": ["DEVICE_SAFETY"], "action": "REQUEST_CONSENT" }
```

`action` becomes `ENABLE | DISABLE | REQUEST_CONSENT` — one switch, three values, no invalid pairs.

**Resolved differently in v3.0.** The `action` enum itself is gone — the desired state *is* the request — so there was no enum to fold the flag into. Requesting consent touches no settings, makes no Whalebone call and starts no billing, so it is a different operation and got its own endpoint: **`POST /protection/consent`**, taking `{membershipIds, services}`. The write returns `412 SH-41201` to point at it.

Worth recording that the first cut of v3.0 dropped `requestConsent` and added nothing in its place, leaving a `412` that told you consent was needed with no way to request it. The regression was caught by re-reading this finding.

---

## F-8 — Moving a domain between lists takes two calls

`{action, list, domains}` addresses one list per call. Moving `x.co` from deny to allow is therefore two requests, and between them the domain is on both lists or neither. The spec already carries `409 SH-40903 — "Domain is already on the other list"`, which exists only because the body cannot express the move.

**Fix.** Model what is actually true: each domain has one state.

```json
{ "mode": "MERGE",
  "domains": [ { "domain": "khanacademy.org", "list": "ALLOW" },
               { "domain": "teenpatti-gold.co", "list": "DENY" },
               { "domain": "old-site.com",      "list": "NONE" } ] }
```

A domain appears once, so being on both lists is unrepresentable and `SH-40903` can be deleted rather than documented. `list: NONE` removes. `mode: REPLACE` replaces the pair wholesale. Same `mode` and same item-and-state shape as the settings body — nothing new to learn.

---

## F-9 — A coordinate pair as a string

```json
"location": "19.0760,72.8777"    // Layer-2 SOS, type: string
```

Meanwhile FSC v2.1's `DeviceLocation`, the same product, uses typed fields: `latitude` *number*, `longitude` *number*, `accuracyMeters`, `address`, `source`, `capturedAt`.

The string form has no range validation, no precision contract, and leaves parsing and locale handling to every client — a decimal comma produces `"19,0760,72,8777"`, which still validates as a string.

**Fix.** Reuse the shape the product already has:

```json
{ "action": "LOCATION", "sosId": "sos-12",
  "location": { "latitude": 19.0760, "longitude": 72.8777,
                "accuracyMeters": 25, "capturedAt": "2026-12-07T11:30:00+05:30" } }
```

This also removes the need for `capturedAt` as a sibling of `location` — it was a property of the fix all along.

---

## F-10 — Two idempotency mechanisms

Layer-3 writes take an `X-Idempotency-Key` **header**. Layer-2 instead uses an in-body `checkinId` / `sosId` described as *"[CREATE] client id or omit"*. Same problem, two mechanisms, and the Layer-2 one overloads a field that means something else on the other four actions.

**Fix.** `X-Idempotency-Key` on every BEFE write. `checkinId` and `sosId` become server-assigned and required only where they identify an existing record. Low severity, near-zero cost while the bodies are being revised anyway.

---

## Proposed bodies — before and after

### `POST /protection/services`
```json
// before                                          // after
{ "membershipId": "MEM-0002",                      { "scope": "MEMBER",
  "services": ["DEVICE_SAFETY","AD_BLOCKING"],       "membershipIds": ["MEM-0002"],
  "action": "ENABLE",                                "services": ["DEVICE_SAFETY","AD_BLOCKING"],
  "requestConsent": false }                          "action": "ENABLE" }
```

### `POST /protection/settings`
```json
// after
{ "membershipId": "MEM-0002",
  "filter":   { "mode": "MERGE",   "categories": [ { "category": "SOCIAL_MEDIA", "blocked": true } ] },
  "apps":     { "mode": "MERGE",   "apps":       [ { "appId": "tiktok", "blocked": true } ] },
  "schedule": { "mode": "REPLACE", "entries":    [ { "category": "GAMES_AND_STREAMING",
                                                     "days": ["MON","TUE","WED","THU","FRI"],
                                                     "startTime": "20:00", "endTime": "23:00" } ] } }
```

### `POST /protection/lists`
```json
// after
{ "mode": "MERGE",
  "domains": [ { "domain": "teenpatti-gold.co", "list": "DENY" },
               { "domain": "khanacademy.org",   "list": "ALLOW" } ] }
```

### `POST /protection/pairing` — **no change**
```json
{ "membershipId": "MEM-0002", "action": "PAIR" }
```
Two fields, both required, no conditional validity, no overloading. It is already the shape the others should aim at, and saying so is more useful than finding something to change.

### `POST /checkins`
```json
// after — CREATE
{ "action": "CREATE",
  "create": { "targets": ["MEM-0002"], "message": "Reached home yet?",
              "schedule": { "type": "PERIODIC", "time": "09:00",
                            "days": ["WEEKDAYS"], "startDate": "2026-12-01" } } }
// after — DISMISS
{ "action": "DISMISS", "checkinId": "chk-91" }
```

### `POST /sos`
```json
// after — structure unchanged, identifier and location types fixed
{ "action": "CREATE",
  "location": { "latitude": 19.0760, "longitude": 72.8777 },
  "note": "felt unsafe near station" }
```

### What a client has to understand, before and after

| Call | Fields the generated model exposes | After |
|---|---|---|
| Dismiss a check-in | 12 | 3 (`action`, `checkinId`, + one ignorable sub-object) |
| Block one app | 2 arrays, overlap undefined | 1 list, overlap unrepresentable |
| Block one website | 3 | 2 |
| Disable one service | 4, one of which fans out family-wide if dropped | 4, explicit scope |
| Set a schedule | semantics in a description | `mode` at the call site |

Three concepts cover every protection write afterwards: **`scope`/`membershipId`**, **`mode: MERGE\|REPLACE`**, and **a list of items with a desired state**.

---

## Considered and rejected

**~~Merge `/protection/services` into `/protection/settings`.~~ — REVERSED, and done in v3.0.**

The original rejection was right about the cost and wrong about it being unavoidable. It read: *"`services` legitimately accepts `scope: FAMILY` and the settings sections cannot: merging them creates a body where one section is valid family-wide and three are not."* True — **if scope is an enum.** The merge was attempted with `target: {scope, membershipId}` and immediately reproduced exactly that defect: `{"scope":"FAMILY"}` plus `filter` passed the schema and was rejected at runtime with a `400`.

Replacing the enum with an explicit `membershipIds` list dissolves it. Applying one filter change to three members is perfectly well defined, so **every section is valid for every request** — there is no combination that passes the schema and then fails. "Turn everything off for the whole family" becomes that list with every member in it, which the app already holds from the read.

That also made F-4 moot in a stronger way than the original fix: not only is the field required, there is no longer a form of the request that means "everyone" without naming them. A member added between the read and the write is never silently swept in.

**What the merge buys** is what the original note already conceded: first-run setup was two calls with a window where billing had started and nothing was configured, and the second call returned `404 SH-40402` if the app got the order wrong. One call now provisions and applies in one pass.

**`oneOf` + `discriminator` for the action bodies.** The correct expression of F-5, and unavailable: these are Swagger 2.0 specs. Worth revisiting only as part of a move to OpenAPI 3.0, which is a separate decision with its own toolchain cost.

**A shared `target` object on every write.** Still rejected, and v3.0 follows it: there is no `target` wrapper. The protection write takes `membershipIds` (one or many), pairing takes a single `membershipId` because there is no multi-member pairing, and the lists take neither because the path already says family and Whalebone has no per-device list. Each body carries exactly the scope information it needs — the asymmetry is real, so the schemas show it.

**`dryRun` on destructive writes.** The `results[]` response already reports per-item outcomes, and a preview that cannot bind the subsequent write is a second source of truth. Not worth it.

**Flattening `filter`/`apps`/`schedule` to the top level of the settings body.** Fewer levels, but it would put ~6 sibling collections in one object with no grouping — and reintroduce the question of which fields go together that F-5 is about.

---

## Recommendation

**F-1 first, and separately.** It is the largest win, the one that most affects day-to-day integration, and it touches all three specs — so it should not ride along inside a protection-only change. One identifier, `membershipId`, everywhere; `msisdn` becomes display-only.

**Then F-2, F-3, F-4, F-6, F-7, F-8 as protection v2.1.** They are confined to `befe-swagger.json`, share one set of concepts (`scope`, `mode`, item-and-state), and are cheapest to absorb as a single revision. Two are latent defects, not polish: F-2 will delete schedules someone meant to keep, and F-4 will disable a service for a family when one member was intended.

**F-5, F-9, F-10 as Layer-2 v1.5**, whenever Layer-2 is next opened.

**Breaking-change assessment.** F-2 and F-8 are additive — `mode` defaults to the current behaviour and the new `domains` shape can be accepted alongside the old one. F-3, F-4, F-6, F-7 are breaking but narrow: each removes a form that is either undefined, dangerous, or redundant, and all four can be served by accepting both shapes for one release with the old form logged as deprecated. F-1, F-5 and F-9 are genuinely breaking and need a client release.

Before any of it: **confirm whether Layer-2 is live against shipped app builds.** Layer-1 is, which is why its envelope was left alone in the unified spec. If Layer-2 is too, F-5 and F-9 move behind a version boundary and the recommendation above reorders.

## Resolution — implemented as protection v3.0

Seven of the ten findings are fixed in `befe-swagger.json` **v3.0** (`BEFE-Protection-API-Contract-Confluence.md`). The three that remain — **F-5**, **F-9**, **F-10** — are all Layer-2 and wait for Layer-2 to be opened.

| | v2.0 | v3.0 |
|---|---|---|
| Protection operations | 6 | **6** (2 writes merged, consent split out) |
| Write body idioms | 4 | **1** |
| Request objects declaring `required` | 4 of 9 | **13 of 13** |
| Request objects rejecting unknown fields | 0 | **12 of 13** |
| Enum fields with no description | 6 | **0** |
| Whole-hour rule enforced by schema | no | **yes** (`pattern`) |
| Calls to enable a service *and* configure it | 2, ordered, racy | **1** |
| Calls to move a domain between lists | 2 | **1** |
| Field combinations valid in schema, rejected at runtime | 1 (`include` on the read) | **1** (`include` on the read; none on any write) |

Two things v3.0 changed that this review had not asked for:

- **The verbs are gone.** `ENABLE`/`DISABLE`/`ADD`/`REMOVE` no longer exist; the desired state is the request. Besides removing a value that can disagree with its payload, this made mixing on and off in one call possible — v2.0 had a single `action` for the whole `services` array, so turning Ad Blocking on while turning Parental Control off took two round-trips.
- **`REPLACE` on the lists was removed rather than kept behind a `mode`.** On a list shared by the whole family, replace is a lost update waiting to happen: the admin reads, another change lands, the replace silently deletes it. F-2's `mode` proposal was for the *settings* body; for the lists the delta form is both simpler and safer.

`ScheduleEntry` is the one object without `additionalProperties: false`, because it is shared by the read and the write, and strictness on a response object breaks a client the first time BEFE adds a field.

## 14. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-12-07 | Initial review. 10 findings across 6 write bodies, each verified against the specs. |
