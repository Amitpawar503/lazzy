# BEFE Fraud Alert — API Contract

**Spec** `befe-fraud-swagger.json` v1.0 · **Swagger UI** `befe-fraud-swagger.html` · **Host** `guardian.airtel.com` · **Base path** `/befe/fsc/v1` · **Date** 8 December 2026

Live fraud / spam call alerts for the Safety Circle. A **separate BEFE**: Layer-1 and Layer-2 are not modified to enable it. Design rationale in `BEFE-FraudAlert-HLD-LLD.md`; the FSC v2.2 delta in `FSC-v2.2-BEFE-Impact-Analysis.md`.

---

## 1. Scope

| In | Out |
|---|---|
| The circle's **live** alerts | Settled fraud history → Layer-1 `GET /history?eventType=FRAUD` |
| Responder actions on an alert | Creating an alert — the network raises them |
| Per-viewer read/badge state | Call recording, transcripts, caller identity beyond a masked MSISDN |

**Envelope** — wrapped, as in Layer-2 and Protection:

```json
{ "data": {…}, "traceId": "…", "status": "SUCCESS|FAILURE|PARTIAL",
  "message": "…", "errors": null, "statusCode": 200 }
```

Layer-1 keeps its flat envelope; this spec does not touch it.

---

## 2. Operations

One read, one write — 1:1 with the two FSC endpoints.

| § | Operation | Downstream |
|---|---|---|
| **3** | `GET /fraud-alerts` | `GET /fsc/api/v1/fraud/alert/fetch` + UCM |
| **4** | `POST /fraud-alerts` | `POST /fsc/api/v1/fraud/alert/action` |

The write carries two sections — `actions` (responder actions) and `read` (per-viewer badge state) — each an array of items that name their own alert. Read state has no FSC endpoint, and it does not get a BEFE endpoint of its own either: **a BEFE surface wider than the downstream it fronts is a surface somebody has to justify later.**

---

## 3. `GET /fraud-alerts` — the live read

| Param | In | Req | Notes |
|---|---|---|---|
| `familyId` | query | ✔ | Circle id |
| `alertId` | query | | Return just this alert, in a one-element array |
| `msisdn` | query | | Only alerts for this member |
| `status` | query | | `Active` / `Warned` / `Ended` / `Safe` |
| `X-Request-ID` | header | | Echoed as `traceId` |

**Never cached.** Served `Cache-Control: no-store`, no ETag. `callTimerSeconds` moves every second, so a validator would miss on every request and buy nothing — it would turn a cache into a thundering herd on the busiest screen in the app.

**`pollAfterSeconds` is server-sent**, so the cadence can change without an app release:

| Condition | Value |
|---|---|
| a call is active | `5` |
| alerts open, no call active | `60` |
| nothing live | `0` — stop polling |

A client polling faster gets `429 SH-42901`.

```json
{
  "data": {
    "alerts": [{
      "alertId": "SPM-88213", "familyId": "FAM1024", "membershipId": "M002",
      "memberMsisdn": "98100*****2", "memberDisplayName": "Mom",
      "callerMsisdn": "+9144*****77",
      "alertType": "OTP", "riskLevel": "HIGH", "status": "Active",
      "callActive": true, "callTimerSeconds": 184, "otpCount": 3,
      "narrative": "Mom is on a call flagged as fraud - 3 OTPs were read out",
      "capturedData": "keywords=bank,blocked,urgent; bank=HDFC",
      "availableActions": ["WARN", "NOTIFY_MEMBER", "MARK_SAFE"],
      "actionsTaken": [], "unread": true,
      "startedAt": "2026-12-08T13:39:00Z", "lastUpdatedOn": "2026-12-08T13:42:04Z"
    }],
    "activeCount": 1, "pollAfterSeconds": 5
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Fraud alerts fetched successfully", "errors": null, "statusCode": 200
}
```

### `availableActions` — why the read carries it

The server states which actions will succeed for this alert, right now, given its state, the caller's role, and what the downstream can actually do. The UI renders exactly these buttons.

That moves the "is this action valid?" question out of the request body and onto the server, where the state actually lives. The alternative is the pattern finding **F-5** flagged in `CheckinActionRequest` — a body of twelve fields where only one is required and each action ignores most of them, so an invalid combination passes schema validation and fails at runtime. Here an invalid combination is not expressible in a valid UI, and if sent anyway it returns `409` rather than succeeding quietly.

---

## 4. `POST /fraud-alerts` — the single write

```json
{
  "actions": [ { "alertId": "SPM-88213", "action": "WARN", "message": "Don't share any OTP" } ],
  "read":    [ { "alertId": "SPM-88197", "read": true } ]
}
```

Same shape as `POST /protection`: sections, each an array of items that name their own subject, so the two BEFE writes read alike. Send either section or both; `{}` is rejected by the schema itself (`minProperties: 1`), so a write that does nothing cannot be expressed.

**Every item names its own `alertId`**, unconditionally — there is no field that is required for some actions and meaningless for others. That is the defect finding **F-5** flagged in `CheckinActionRequest` (twelve fields, one required, five actions, each ignoring most of them), and it is not repeated here.

`read: true` / `false` is a state, named for what it does — the same rule as Protection's `blocked` / `listed` / `enabled`, so there is no `MARK_READ` verb that could disagree with the payload. `action` stays a verb, deliberately: sending a warning to a person is an **event**, not a state you can converge on. `WARN` and `NOTIFY_MEMBER` both leave the alert `Warned`, so a desired-state spelling could not tell them apart.

| Action | Effect | Downstream today |
|---|---|---|
| `WARN` | Member sees the responder's warning during the call | ✔ recorded and delivered |
| `NOTIFY_MEMBER` | Stock notification, no responder text | ✔ recorded and delivered |
| `MARK_SAFE` | Closes the alert as a false positive, silently | ✔ recorded |
| `END_CALL` | Would end the member's live call | ✖ **`501 SH-50101`** — open item F-1 |
| `BLOCK_NUMBER` | Would block the caller | ✖ **`501 SH-50101`** — open item F-2 |

The last two are in the contract because FSC accepts them and the product asked for them, and they are withheld from `availableActions` until something downstream acts on them. A client that sends one anyway gets an explicit `501`, not a success — the failure worth avoiding is a button that appears to work and does nothing.

**Authorisation is per section, not per endpoint.** This is the one real cost of folding two concerns into one write, so it is stated plainly:

| Section | Requires | Why |
|---|---|---|
| `actions` | responder or admin in the circle | It notifies people and acts on a member's call |
| `read` | circle membership only | It notifies nobody and changes no alert |

A body carrying only `read` therefore never trips the responder check. FSC performs no actor authorisation at all — it accepts whatever `responderMsisdn` it is sent — so the `actions` check is entirely ours; without it any member could warn, silence or block on another member's behalf. Failing it returns `403 SH-40302`.

**Not idempotent by default**, because two `WARN`s are two decisions a responder made. Send `Idempotency-Key` to make a retry safe; within 24 hours the stored result is replayed instead of warning the member twice.

**Partial application.** Nothing is rolled back — there is no transaction across FSC and the BEFE store — so one bad item does not lose the rest. An unknown or aged-out `alertId` fails *that entry* with `SH-40403`, not the whole request.

```json
{
  "data": {
    "results": [
      { "section": "actions", "alertId": "SPM-88213", "action": "WARN",
        "status": "APPLIED", "message": "Warning sent to the member",
        "errorCode": null, "alertStatus": "Warned",
        "availableActions": ["NOTIFY_MEMBER", "MARK_SAFE"], "memberNotified": true },
      { "section": "actions", "alertId": "SPM-88100", "action": "MARK_SAFE",
        "status": "FAILED", "message": "Alert not found or aged out",
        "errorCode": "SH-40403", "alertStatus": null,
        "availableActions": [], "memberNotified": false },
      { "section": "read", "alertId": "SPM-88197", "action": null,
        "status": "APPLIED", "message": "Marked read", "errorCode": null,
        "alertStatus": "Warned", "availableActions": ["MARK_SAFE"],
        "memberNotified": false }
    ],
    "unreadRemaining": 0
  },
  "traceId": "dajkkl_12374", "status": "PARTIAL",
  "message": "2 of 3 items applied - read results[]", "errors": null, "statusCode": 200
}
```

Each result repeats `availableActions`, so the screen re-renders without a second read. `unreadRemaining` lets a badge be set from the write alone.

---

## 5. The `read` section — badge state

```json
{ "read": [ { "alertId": "SPM-88213", "read": true }, { "alertId": "SPM-88197", "read": true } ] }
```

Per-viewer, so one responder reading an alert does not clear the badge for everyone else. A list, because the hub clears a screenful at once and one call per alert would be a burst of writes every time somebody opens a tab.

Entirely BEFE state — FSC has no concept of read or unread, which is exactly why it is a section rather than an endpoint. Marking an already-read alert read again comes back `SKIPPED`, so this section is idempotent on its own even though the write as a whole is not.

---

## 6. Consent and masking

A fraud alert tells the circle that a **named relative is on a call with a specific number**. That is call metadata about an adult, shown to their family, so it is gated on the member's own consent:

* No consent → `412 SH-41202`, **no downstream call is made**, and neither detail nor actions are served.
* The alert still counts toward `activeCount` and Layer-1's `activeAlertsCount`. Hiding its existence would be its own kind of dishonest; what is withheld is everything identifying.
* Consent is BEFE state — FSC has none — captured when the member joins the circle or first enables the feature. **Where it is captured is a product decision still open**, and it blocks the pilot, not the build.

`memberMsisdn` and `callerMsisdn` are masked in every response (`98100*****2`) and never logged in full. The unmasked caller number never reaches the handset at all: its only legitimate use is `BLOCK_NUMBER`, which BEFE performs server-side from the `alertId`.

---

## 7. Error codes

| HTTP | Code | Meaning |
|---|---|---|
| 400 | `SH-40001` | Validation failed |
| 401 | `SH-40101` | Missing or invalid token |
| 403 | `SH-40301` | Caller is not a member of the circle |
| 403 | `SH-40302` | Member but **not a responder** — BEFE-enforced; FSC does not check |
| 404 | `SH-40401` | Circle or member not found |
| 404 | `SH-40403` | Alert not found, or aged out of the live window |
| 409 | `SH-40904` | Action not allowed in the alert's current state |
| 412 | `SH-41202` | Member has not consented to fraud-alert visibility |
| 429 | `SH-42901` | Rate limited — respect `pollAfterSeconds` |
| 500 | `SH-50000` | Unexpected error |
| 501 | `SH-50101` | Action has no downstream capability (`END_CALL`, `BLOCK_NUMBER`) |
| 502 | `SH-50302` | Downstream (FSC / Network) failed |
| 504 | `SH-50401` | Downstream timed out |

`SH-40302`, `SH-40403`, `SH-40904`, `SH-41202` and `SH-50101` are new. The validator checks no SH code means two different things across the four BEFE specs.

> **Known inconsistency (F-8):** 502 is `SH-50302` here and in Layer-1/Layer-2, but `SH-50303` in the Protection BEFE. Pre-existing; this spec follows the FSC-fronting pair. One of the two should move.

---

## 8. Downstream wiring

| BEFE | FSC v2.2 | BEFE adds |
|---|---|---|
| `GET /fraud-alerts` | `GET /fraud/alert/fetch` → `spamAlertInfo[]` | `membershipId`, display names, `narrative`, `availableActions`, `actionsTaken`, `unread`, `pollAfterSeconds`, masking, consent gate |
| `POST /fraud-alerts` → `actions[]` | `POST /fraud/alert/action`, once per entry | responder authorisation, action log, per-item `status`, idempotency |
| `POST /fraud-alerts` → `read[]` | *no downstream call* | all of it |
| *(history)* | `GET /history/fetch?eventType=FRAUD` | served by **Layer-1**, not here |
| *(push)* | `POST /alarm/incoming`? | **undocumented — open item F-7** |

### Field mapping

| FSC `SpamAlertInfo` | BEFE `FraudAlert` | Note |
|---|---|---|
| `alertId` | `alertId` | the id Layer-1 hands over |
| `memberMsisdn` | `memberMsisdn` + `membershipId` + `memberDisplayName` | masked; id and name resolved via UCM |
| `callerMsisdn` | `callerMsisdn` | masked, never logged in full |
| `alertType`, `riskLevel`, `status` | same | passed through |
| `otpCount`, `callTimerSeconds`, `callActive` | same | the live fields |
| `capturedData` | `capturedData` | **opaque string**, not parsed — open item F-3 |
| `lastUpdatedOn` | `lastUpdatedOn` | |
| — | `narrative`, `availableActions`, `actionsTaken`, `unread`, `startedAt` | BEFE-composed |
| `additionalData` | *dropped* | undocumented and unused; add it when it means something |

---

## 9. Open items

| # | Item | Owner | Blocks |
|---|---|---|---|
| **F-7** | No push contract for fraud alerts | FSC | **Yes — the feature.** A 2-minute call against a 60-second poll means the circle finds out halfway through |
| **F-6** | `otpCount` provenance — on-device detection, no reporting API in v2.2 | App + FSC | OTP alerts |
| **F-1** | `END_CALL` recorded, nothing acts on it; also needs a network capability and a legal basis for acting on a third party's call | FSC + Network + Legal | That action |
| **F-2** | `BLOCK_NUMBER` recorded, not applied | FSC + Network | That action |
| **F-3** | `capturedData` has no published schema | FSC | Showing anything from it |
| **F-4** | FSC returns no action log, only the current `status` | FSC | No — BEFE keeps its own |
| **F-5** | `WARN` vs `NOTIFY_MEMBER` overlap — confirm the product difference or drop one | Product | No |
| **F-8** | 502 code differs between Protection and the rest | BEFE | No |
| — | Where consent is captured (circle join vs first alert) | Product | **Pilot** |

---

## 10. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 8 Dec 2026 | First cut against FSC v2.2. Wrapped envelope, consent gate, responder authorisation, `availableActions`. No change to Layer-1 or Layer-2. |
| 1.1 | 9 Dec 2026 | **Three operations → two**, 1:1 with the two FSC endpoints. `POST /fraud-alerts/{alertId}/actions` and `POST /fraud-alerts/read` are replaced by a single `POST /fraud-alerts` with `actions[]` and `read[]` sections, the same shape as `POST /protection`. Read state keeps its behaviour but stops being an endpoint with no downstream. Authorisation is now per section, documented in §4. Results are per item with partial application. |
