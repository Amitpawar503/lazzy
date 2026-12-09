# FSC Swagger v2.2 → BEFE Impact Analysis

**Date** 9 December 2026 · **Downstream** `fsc-swagger-v2.2.json` (was v2.1) · **Specs touched** `befe-layer1-swagger.json` v1.3 → **v1.4**, `befe-layer2-swagger.json` v1.4 → **v1.5**, **new** `befe-fraud-swagger.json` **v2.0**

FSC v2.2 says it added fraud APIs, added per-member services, "corrected few variable names", and regrouped device-status signals. Three of those four are small. One of them — the variable names — breaks every downstream parser BEFE has.

---

## 1. What actually changed

| # | Change | Blast radius |
|---|---|---|
| 1 | **Every array field de-pluralised** | Every FSC response BEFE reads |
| 2 | **Device status regrouped** into `deviceBattery` / `deviceRinger` / `deviceNetwork`, each with its own `capturedAt`; `permissions` and the two location fields became typed objects | Layer-1 `DeviceStatus`, Layer-2 `SosInfo` |
| 3 | **`services[]` added to members** | Layer-1 `ServiceStatus` — the source it had been waiting for since v1.0 |
| 4 | **`properties` param** on `GET /device/status/fetch` | Efficiency, no contract change |
| 5 | **Fraud alert APIs added** | New separate BEFE — see §5 |

### 1.1 The rename

| FSC v2.1 | FSC v2.2 | Where BEFE reads it |
|---|---|---|
| `familyMemberPojos` | `familyMembers` | Layer-1 `/home` |
| `memberPojos` | `members` | Layer-1 `/home`, `/members/{id}` |
| `deviceStatusInfos` | `deviceStatusInfo` | Layer-1 both reads, Layer-2 SOS signals |
| `historyInfos` | `historyInfo` | Layer-1 `/history` |
| `responseCheckinDatas` | `responseCheckinData` | Layer-2 `/checkins` |
| `responseCheckinInfos` | `responseCheckinInfo` | Layer-2 `/checkins` |
| `responseSosDatas` | `responseSosData` | Layer-2 `/sos` |
| `sosAcknowledgementDatas` | `sosAcknowledgementData` | Layer-2 `/sos` |

Eight renames, and **a JSON parser does not fail on a renamed field — it returns null.** So the failure mode is not a 500 on deploy; it is a Home screen with no members, a history tab with no events, and an SOS with no acknowledgements, all returning HTTP 200. That is worse than a crash, because nothing pages anyone.

**No BEFE field was renamed in response.** Layer-1 still returns `historyInfos`; the rename is absorbed in the FSC client. Renaming an app-facing field to match a downstream field would break shipped builds to gain nothing — absorbing downstream churn is the entire reason a BEFE exists. The cross-spec validator (`tools/validate-befe-specs.py`) now fails the build if any BEFE spec still names a pre-v2.2 plural as its source.

### 1.2 The trap in the regrouping

`batteryStatus` exists on both sides and means different things in each:

| | Field | Type | Meaning |
|---|---|---|---|
| FSC v2.1 | `batteryStatus` | string | the percentage |
| **FSC v2.2** | `batteryStatus` | **enum** | `CRITICAL … FULL / CHARGING / UNKNOWN` |
| FSC v2.2 | `deviceBattery.batteryPercent` | integer | the percentage |
| BEFE Layer-1 | `batteryStatus` | string | the percentage, e.g. `"82"` |

A pass-through puts `"LOW"` where the app parses a number. Both sides are strings, so **no type error anywhere** — the battery pill just renders wrong, or the app's `parseInt` silently yields `NaN`. Layer-1 v1.4 reads `deviceBattery.batteryPercent` into `batteryStatus` and exposes FSC's enum separately as the new `batteryLevel`.

---

## 2. Enum mismatches, and what each one costs

These are not cosmetic. Each row loses information or has no source at all.

### 2.1 `networkStrength` — six buckets into four

| FSC v2.2 | → Layer-1 / Layer-2 |
|---|---|
| `NO_SIGNAL` | `NONE` |
| `POOR` | `WEAK` |
| `MODERATE` | `MODERATE` |
| `GOOD` | `STRONG` |
| `EXCELLENT` | `STRONG` |
| `UNKNOWN` | `UNKNOWN` *(new in v1.4/v1.5)* |

`GOOD` and `EXCELLENT` collapse. Accepted: the app draws four bars, so a fifth value has nowhere to go. Better collapsed once here than guessed differently by each screen.

### 2.2 `unreachability` — no shared vocabulary at all

| FSC v2.2 | → Layer-1 |
|---|---|
| `REACHABLE` | `null` |
| `UNREACHABLE_SWITCHED_OFF` | `SWITCHED_OFF` |
| `UNREACHABLE_NO_NETWORK` | `NO_COVERAGE` |
| `UNREACHABLE_AIRPLANE_MODE` | `SWITCHED_OFF_OR_FLIGHT` |
| `UNREACHABLE_UNKNOWN`, `UNKNOWN` | `UNKNOWN` *(new)* |
| — | `BATTERY_DEAD` ← **no source** |
| — | `INACTIVE_NUMBER` ← **no source** |

FSC v2.2 can now distinguish *switched off* from *airplane mode*, which Layer-1 merges into one value — so Layer-1 is now **less** precise than its own downstream. Worth revisiting with the app team, but splitting it would change a string the app switches on, so it is not done unilaterally.

`BATTERY_DEAD` and `INACTIVE_NUMBER` came from the Network reachability API, not FSC, and have no binding in v2.2. They are declared but never returned → **open item N-1**.

### 2.3 `ringerStatus` gains `DND`

FSC now returns `DND`. Layer-1 v1.3 had `NORMAL | VIBRATE | SILENT` only, so **`DND` would have been dropped on the floor**. That matters more than it looks: a phone on DND does not ring for a check-in and does not ring for an SOS. Reporting it as `NORMAL` tells a worried parent the phone is fine. Added to Layer-1 `ringerStatus` and Layer-2 `SosInfo.ringerMode`.

### 2.4 `locationSource` renamed under us

Layer-2 had `GPS | LBS | NONE`. FSC v2.2 has `GPS | NETWORK_LBS | WIFI | CELL | UNKNOWN`. `LBS` → `NETWORK_LBS`, and `WIFI` / `CELL` are new. Layer-2 v1.5 widens to FSC's vocabulary and keeps `NONE` for "no fix at all", which FSC expresses by omitting the object.

### 2.5 `services` — the mapping that unblocked `ServiceStatus`

| FSC v2.2 `service` | → Layer-1 `ServiceStatus.service` |
|---|---|
| `Check_ins` | `CHECKIN` |
| `SOS` | `SOS` |
| `Fraud_Alert` | `FRAUD_SPAM` |
| `Device_Signal` | `REACHABILITY` |
| *(Whalebone)* | `DEVICE_SAFETY`, `PARENTAL_CONTROLS` |
| — | `SAFE_TRIP` ← **no source** → open item N-2 |

FSC sends `available` and `working` but no `status` and no `missingPermission`. Layer-1 derives both:

```
available == false                      → NOT_AVAILABLE
available && working                    → WORKING
available && !working && a DENIED perm  → MISSING_PERMISSION (+ missingPermission)
available && !working otherwise         → NOT_WORKING
NOT_SUBSCRIBED                          → pack state; not derivable from FSC v2.2
```

---

## 3. What Layer-1 v1.4 gained

| Field | Why it is worth a contract change |
|---|---|
| `batteryLevel` | Colour the battery pill without parsing a number, and the only battery signal present when the percentage is absent |
| `charging` | "Charging" and "how full" are two questions; one enum answers one at a time |
| `networkType` | FSC always had it, Layer-1 never exposed it; it is what explains a weak signal |
| `permissionDetail[]` | Turns "SOS is not working" into "SOS needs location permission" |
| `batteryCapturedAt`, `ringerCapturedAt`, `networkCapturedAt`, `locationCapturedAt` | Each signal now carries its own age instead of sharing one timestamp. A 2-minute-old battery reading and a 40-minute-old network reading were indistinguishable before |
| `services[]` on `Member` | FSC `family/get` now returns it, so the Home cards get service health with no second call |

**`location` stays availability-only** (`"Available"` / `null`) even though FSC now returns coordinates. Home shows presence, not position; broadcasting every member's coordinates to a family-wide screen is an exposure nobody asked for. The live fix is served per-SOS by Layer-2 `GET /sos`, where there is a reason to know.

**`properties` is now used.** `/home` asks FSC for battery, ringer and network only; the member page asks for everything. The hot path stops carrying permissions and two location objects per member it never reads.

---

## 4. What Layer-2 v1.5 gained

`SosInfo.locationFix` (typed `LocationFix`: lat, long, `accuracyMeters`, `address`, `source`, `capturedAt`), accepted on writes too. The old `location` string is **deprecated but still returned**, so shipped builds keep working.

This closes open finding **F-9** from the POST-body consumability review, which argued the string was wrong. FSC v2.2 settles it: the downstream now returns a typed object, so `"19.0760,72.8777"` is BEFE *discarding* accuracy and capture time. On an SOS that is the worst place to lose them — a fix with an 18 m radius and one with a 2 km radius look identical in that string, and so does a fix from 40 minutes ago. Adding the object alongside the string fixes it additively, with no answer needed to the still-open question of whether Layer-2 is live against shipped builds.

Also: FSC's `scheduleTime` regex is now enforced at the edge; `GET /checkins` accepts `fromDate` / `toDate`.

**Still unsourced in Layer-2:** the SOS `LOCATION` action (FSC's `triggerSosAction` is `CREATE | ACKNOWLEDGE | RESOLVE` — no location-update endpoint exists, **open item N-3**), `SosResponder.status = Responding`, and `escalatedToCircle`.

---

## 5. Fraud alerts: can they live in Layer-1 or Layer-2?

**No. Separate BEFE — `befe-fraud-swagger.json` v2.0.** Four reasons, in order of how much they'd hurt:

**1. It is live call state, and Layer-1 is a cache.** `callTimerSeconds` and `otpCount` change every second while a call is up. Layer-1 `/home` is an aggregate served with an ETag. Putting a per-second field inside an ETagged response means the validator misses on every single request — the cache stops being a cache and the busiest screen in the app starts polling hardest. The fraud read is `Cache-Control: no-store` with a server-sent `pollAfterSeconds`. **Opposite cache headers cannot share an endpoint.**

**2. The write is responder-only and acts on someone else's phone.** `END_CALL` ends another member's live call; `BLOCK_NUMBER` blocks a number for them. Layer-1 is read-only. Layer-2's writes are a member acting on their own check-in or their own SOS. Neither carries that authority, and folding fraud in would widen the authorisation surface of two live specs at once — and FSC performs **no actor authorisation at all**, so the responder check has to be ours.

**3. Layer-1 ships on handsets.** It is live with a flat envelope against shipped builds. A new resource there means editing a handset contract to ship a new feature. A separate spec uses the wrapped envelope every BEFE written since uses, and ships without touching Layer-1 — which is exactly what "must not impact the current flow" is asking for.

**4. Different lifecycle.** An alert is raised by the network during a call, not created by a user; it expires on its own; its actors are responders. It shares no state machine with a check-in schedule or an SOS escalation.

### What that cost in integration surface: one field, already there

```
Layer-1 GET /home
  └── member.activeAlert { alertType: "FRAUD_SPAM", alertId: "SPM-88213" }
        └──> Fraud BEFE  GET /fraud-alerts?alertId=SPM-88213     (detail)
             Fraud BEFE  POST /fraud-alerts                       (warn / notify / mark safe)

Layer-1 GET /history?eventType=FRAUD        settled fraud events (unchanged)
```

`AlertSummary.alertType` already had `FRAUD_SPAM`; `activeAlertsCount` already counted it; FSC history already returns `eventType: FRAUD`. **Zero new fields in Layer-1, zero in Layer-2.** The boundary is easy to state: live state in the Fraud BEFE, settled history in Layer-1.

The validator enforces both halves — it fails if the handoff field disappears, and it fails if `callTimerSeconds`, `callActive` or `otpCount` ever leak into Layer-1.

### Two operations, 1:1 with the downstream — and field-for-field with it

| Operation | Downstream | Payload |
|---|---|---|
| `GET /fraud-alerts` | `GET /fraud/alert/fetch` | `SpamAlertInfo` — 13 fields, unchanged, nothing added |
| `POST /fraud-alerts` | `POST /fraud/alert/action` | in: `RequestSpamAlertActionPojo` · out: `ResponseGenericPojo` |

Three schemas, one-to-one with FSC's, and nothing beside them: the read's alert
is `SpamAlertInfo`, the write's body is `RequestSpamAlertActionPojo`, and the
write's `data` is `ResponseGenericPojo`. Same names, same order, same types, no
additions. The write body:

```json
{ "alertId": "SPM-88213", "responderMsisdn": "9810000001", "action": "WARN",
  "actionTimestamp": "2026-12-09T04:45:40.626Z", "message": "Don't share any OTP",
  "additionalData": null }
```

and the write answers with FSC's `{responseCode, responseMessage, transactionId}` —
not the updated alert, and with no re-read performed to build one.

**All three are build-enforced, not just documented.** `tools/build-befe-fraud-swagger.py`
asserts the field lists, the required list and the `action` enum against
`fsc-swagger-v2.2.json` and refuses to emit the spec if any of them drift;
`tools/validate-befe-specs.py` repeats the check against the committed JSON, so a
hand-edit is caught too. That is the same technique the de-pluralisation renames
got in §3: make the drift fail the build rather than return a null at runtime.

#### What an earlier cut had, and why it went

| v1.0 → v1.1 | v1.1 → v2.0 |
|---|---|
| Three operations (`GET`, `POST /{alertId}/actions`, `POST /read`) collapsed to two, because `POST /read` had no downstream at all | Two operations kept, but both payloads pinned to the downstream |
| Read state became a `read[]` section of the single write | Read state removed entirely: it had no FSC field and no longer has a BEFE one. The badge is per-device, in app storage |
| `actions[]` stayed a batch | One action, one alert, one downstream call. The batch shape no longer validates |
| `actionsTaken[]` still showed who acted and when | Removed. FSC returns no log, so BEFE returns none either; it keeps one for audit, off the wire |
| the write returned the updated alert | The write returns FSC's three fields. No alert, no re-read |

Seven composed fields went with it — `membershipId`, `memberDisplayName`,
`narrative`, `availableActions`, `unread`, `startedAt`, `actionsTaken[]`, plus
`activeCount` on the container — and `additionalData` came back, because FSC
returns it.

**Four jobs moved to the client**, and they are the real content of this change:

| Job | Consequence |
|---|---|
| Deciding which buttons apply (was `availableActions`) | The app derives them from `status` and `callActive`. `409 SH-40904` / `501 SH-50101` are now the only guard, and they arrive after the user has pressed — **F-11**. The rule table lives in `BEFE-FraudAlert-HLD-LLD.md` §6.2 so each client implements the server's rules rather than its own |
| Naming the member (was `membershipId` + `memberDisplayName`) | The app matches `memberMsisdn` against the circle it already holds from Layer-1 `/home`. **This forced `memberMsisdn` to be returned unmasked** — masking it while removing the id would leave the app unable to say which relative the alert is about. Full MSISDNs still never reach a log |
| The unread badge (was `unread`) | Per-device, in app storage. No cross-device sync |
| Re-reading after a write (was the alert in the write's response) | A `GET` after the `POST`. During a live call the client is polling every 5 s anyway, so in the case that matters it is a call it was about to make |

#### Two things the trim costs outright

**No action log anywhere on the wire.** FSC returns none and BEFE no longer adds
one, so a responder hub shows *Warned* and nothing about how it got there: no
"you warned Mom at 1:42 pm", and two responders can warn the same member seconds
apart without either seeing the other. The record still exists in
`fraud_action_log` for audit. **F-4** asks FSC to return it on `SpamAlertInfo`,
and if it does the field comes back at no cost, because it would then be part of
the downstream contract rather than something BEFE composes.

**`END_CALL` and `BLOCK_NUMBER` can no longer report themselves as inert.** v1.x
returned `outcome: RECORDED_ONLY`, which said in the payload that FSC had stored
the action and nothing had acted on it. With the `outcome` field gone, a
deployment that does not return `501 SH-50101` answers those two actions with an
ordinary `200` — indistinguishable from success. Until F-1 and F-2 close, either
the `501` stays switched on or those two buttons are not offered.

#### And one that got riskier, not just smaller

`responderMsisdn` is now in the request body, because that is where FSC takes it.
In v1.x the responder was resolved from the token and never appeared in the
request, so acting as somebody else was **unrepresentable**. It is now
representable, and FSC performs no actor authorisation of any kind — it records
whatever `responderMsisdn` it is sent. So BEFE must check two things before
forwarding, both returning `403 SH-40302`:

1. `responderMsisdn` is the authenticated caller's own number.
2. that caller is a responder or admin in the circle.

Check 1 is new in v2.0 and is not optional: without it the body is an
impersonation primitive, and the audit log would name whoever the caller
claimed to be — which, with `actionsTaken[]` also gone, nobody would see until
the dispute reached the audit trail. The two conditions are counted separately in observability
(`BEFE-FraudAlert-HLD-LLD.md` §6.7) precisely because one of them means
"a member tried an action they may not take" and the other means
"somebody sent another member's number".

---

## 6. Open items

| # | Item | Owner | Blocking? |
|---|---|---|---|
| **N-1** | `BATTERY_DEAD` / `INACTIVE_NUMBER` have no source in FSC v2.2 — confirm the Network reachability binding or drop them | Network + FSC | No — declared, never returned |
| **N-2** | `SAFE_TRIP` has no source in any downstream | Product | No |
| **N-3** | SOS `LOCATION` action has no FSC endpoint; pings are held in BEFE and never persisted | FSC | **Yes for SOS live tracking** |
| **N-4** | Should Layer-1 split `SWITCHED_OFF_OR_FLIGHT` now that FSC distinguishes them? Changes a string the app switches on | App + Product | No |
| **F-1** | `END_CALL` recorded by FSC, nothing acts on it; also needs a network capability and a consent basis | FSC + Network + Legal | **Yes for that button** |
| **F-2** | `BLOCK_NUMBER` recorded, not applied; needs a DND/blocklist integration | FSC + Network | **Yes for that button** |
| **F-3** | `capturedData` is free text with no published schema; passed through opaque | FSC | No |
| **F-4** | FSC returns no action log — only the current `status`. Since v2.0 BEFE does not return one either, so no screen can show who acted and when; the record is audit-only | FSC | No, but it is a visible product gap |
| **F-5** | `WARN` vs `NOTIFY_MEMBER` overlap; confirm the product difference or drop one | Product | No |
| **F-6** | `otpCount` provenance — on-device detection, no reporting API in v2.2 | App + FSC | **Yes for OTP alerts** |
| **F-7** | No push contract for fraud; `/alarm/incoming` looks intended but no fraud `alarmType` is documented | FSC | **Yes — polling alone is not a safety feature** |
| **F-11** | No `availableActions` on the fraud read: a user can press a button that then fails `409` / `501`. Accepted consequence of the field-for-field payload; the rule table in the HLD §6.2 is each client's copy of the server's rules | App + Product | No — measure the `409`/`501` rate in pilot |
| **F-8** | 502 is `SH-50302` in Layer-1/2 and the Fraud BEFE but `SH-50303` in Protection. Pre-existing; one should move | BEFE | No |
| **P-1** | Per-member website lists impossible in Whalebone *(carried, unchanged)* | Whalebone | **Yes for that screen** |

**Consent, which is not an open item but a decision recorded here:** a fraud alert tells the circle that a named relative is on a call with a specific number. That is call metadata about an adult shown to their family, so the Fraud BEFE gates detail and actions on the member's own consent (`412 SH-41202`) and masks both MSISDNs. FSC has no notion of consent, so this is BEFE state, captured when the member joins the circle or first enables the feature.

---

## 7. Files

| File | Change |
|---|---|
| `fsc-swagger-v2.2.json` / `.html` | **New** — downstream contract of record |
| `befe-layer1-swagger.json` / `.html` | v1.3 → **v1.4** |
| `befe-layer2-swagger.json` / `.html` | v1.4 → **v1.5** |
| `befe-fraud-swagger.json` / `.html` | **New** — v2.0, field-for-field with FSC's `SpamAlertInfo`, `RequestSpamAlertActionPojo` and `ResponseGenericPojo` |
| `tools/apply-fsc-v22.py` | **New** — idempotent patcher; the enum maps live in it as reviewable code |
| `tools/build-befe-fraud-swagger.py` | **New** — generator; the JSON is derived, and the build fails if the payloads drift from `fsc-swagger-v2.2.json` |
| `tools/validate-befe-specs.py` | **New** — all four specs + the cross-spec invariants |
| `tools/swagger_html.py` | **New** — one Swagger-UI wrapper for every spec |

Also fixed in passing: **Layer-1 and Layer-2 had the same nullability defect the Protection spec had.** Every error example sends `data: null` and every success sends `errors: null`, which violated their declared types — a strictly generated client would have rejected every error response from both specs since v1.0. The derived `x-nullable` pass now runs over both (5 fields in Layer-1, 14 in Layer-2). All 157 response examples across the four specs validate.
