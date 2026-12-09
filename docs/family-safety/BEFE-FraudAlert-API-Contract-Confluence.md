# BEFE Fraud Alert — API Contract

**Spec** `befe-fraud-swagger.json` v2.0 · **Swagger UI** `befe-fraud-swagger.html` · **Host** `guardian.airtel.com` · **Base path** `/befe/fsc/v1` · **Date** 9 December 2026

Live fraud / spam call alerts for the Safety Circle. A **separate BEFE**: Layer-1 and Layer-2 are not modified to enable it. Design rationale in `BEFE-FraudAlert-HLD-LLD.md`; the FSC v2.2 delta in `FSC-v2.2-BEFE-Impact-Analysis.md`.

---

## 1. Scope

| In | Out |
|---|---|
| The circle's **live** alerts | Settled fraud history → Layer-1 `GET /history?eventType=FRAUD` |
| Responder actions on an alert | Creating an alert — the network raises them |
| The responder log FSC does not keep | Per-viewer read/badge state — no downstream, no BEFE field; app storage |
| | Call recording, transcripts, caller identity beyond what FSC captured |

**Envelope** — wrapped, as in Layer-2 and Protection:

```json
{ "data": {…}, "traceId": "…", "status": "SUCCESS|FAILURE",
  "message": "…", "errors": null, "statusCode": 200 }
```

There is no `PARTIAL`: every write carries one action on one alert, so it either happened or it did not. Layer-1 keeps its flat envelope; this spec does not touch it.

---

## 2. Operations

One read, one write — 1:1 with the two FSC endpoints, **and field-for-field with them**.

| § | Operation | Downstream | Payload |
|---|---|---|---|
| **3** | `GET /fraud-alerts` | `GET /fsc/api/v1/fraud/alert/fetch` | `SpamAlertInfo` + `actionsTaken[]` |
| **4** | `POST /fraud-alerts` | `POST /fsc/api/v1/fraud/alert/action` | `RequestSpamAlertActionPojo`, as-is |

The read returns exactly the thirteen fields of FSC's `SpamAlertInfo`, in the order FSC declares them, with no renames and nothing composed on top — plus `actionsTaken[]`, because FSC keeps no record of who acted and when (**F-4**). The write body is exactly FSC's `RequestSpamAlertActionPojo`. **BEFE forwards; it does not translate.**

Both are enforced, not just documented: `tools/build-befe-fraud-swagger.py` and `tools/validate-befe-specs.py` both assert the field lists against `fsc-swagger-v2.2.json` and fail the build if either drifts.

### What this costs, and who pays it

This is narrower than the v1.x contract it replaces. v1.x added `membershipId`, display names, a `narrative` line, `availableActions` and `unread`, and shaped the write as two sections of arrays. All of that is gone, and three jobs move to the client:

| Was | Now |
|---|---|
| `availableActions` told the UI which buttons to offer | The app derives them from `status` and `callActive`. `409 SH-40904` / `501 SH-50101` are the only guard, and they arrive **after** the user has pressed — see **F-11** |
| `membershipId` + `memberDisplayName` named the member | The app matches `memberMsisdn` against the circle it already holds from Layer-1 `/home`. This is why `memberMsisdn` is now returned **unmasked** — see §6 |
| `unread` drove a cross-device badge | Per-device, in app storage. Read state never had an FSC endpoint and no longer has a BEFE field |
| `narrative` gave one wording to app, push and history | Each surface composes its own copy |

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
      "alertId": "SPM-88213", "familyId": "FAM1024",
      "memberMsisdn": "9810000002", "callerMsisdn": "+914412345677",
      "alertType": "OTP", "riskLevel": "HIGH", "otpCount": 3,
      "callTimerSeconds": 184, "callActive": true, "status": "Active",
      "capturedData": "keywords=bank,blocked,urgent; bank=HDFC",
      "additionalData": null,
      "lastUpdatedOn": "2026-12-08T13:42:04Z",
      "actionsTaken": []
    }],
    "pollAfterSeconds": 5
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Fraud alerts fetched successfully", "errors": null, "statusCode": 200
}
```

Thirteen fields from FSC, then `actionsTaken[]`. `pollAfterSeconds` sits beside `alerts[]`, not inside an alert; it is kept because it is **not derivable** from the payload and the alternative is every handset picking its own interval. `activeCount` was dropped for the opposite reason — the client can count `status == "Active"` itself.

### `actionsTaken[]` — the one field FSC does not return

```json
"actionsTaken": [
  { "action": "WARN", "byMsisdn": "9810000001", "at": "2026-12-08T11:02:10Z",
    "message": "Don't share any OTP", "outcome": "APPLIED" }
]
```

The five fields of the action request, read back. `SpamAlertInfo` carries only the alert's current `status`, so there is no way to show "you warned Mom at 1:42 pm" from FSC alone, and a responder hub without that line is a hub where two people warn the same member twice. BEFE keeps the log; **F-4** asks FSC to return it so BEFE would not have to.

`outcome` is `APPLIED`, `RECORDED_ONLY` (FSC stored it, nothing acts on it — `END_CALL`, `BLOCK_NUMBER`) or `FAILED`.

### Deriving the buttons, now that the server does not

| Condition | Offer |
|---|---|
| `status` is `Active` or `Warned` | `WARN`, `NOTIFY_MEMBER`, `MARK_SAFE` |
| `status` is `Ended` or `Safe` | `MARK_SAFE` only when `status` is `Ended` — nothing on `Safe` |
| `callActive` is `false` | never `END_CALL` |
| always, until F-1 / F-2 close | treat `END_CALL` and `BLOCK_NUMBER` as unavailable |

That table is the client's copy of what `availableActions` used to carry. It is duplicated per platform, and it can go stale against the server's own rules — the accepted cost, recorded as **F-11**.

---

## 4. `POST /fraud-alerts` — one action on one alert

```json
{
  "alertId": "SPM-88213",
  "responderMsisdn": "9810000001",
  "action": "WARN",
  "actionTimestamp": "2026-12-09T04:45:40.626Z",
  "message": "Don't share any OTP",
  "additionalData": null
}
```

**This is FSC's `RequestSpamAlertActionPojo`, field for field** — same names, same types, the same three required fields (`alertId`, `responderMsisdn`, `action`). BEFE forwards it rather than translating it, so a field added downstream is one change here, not two. There is no batch and no sections: the v1.1 cut had arrays of items and a `read` section, and neither had a downstream to talk to.

`additionalProperties: false`, so an unknown field is rejected rather than silently dropped — including the v1.1 `actions[]` / `read[]` shape, which no longer validates.

| Action | Effect | Downstream today |
|---|---|---|
| `WARN` | Member sees the responder's warning during the call | ✔ recorded and delivered |
| `NOTIFY_MEMBER` | Stock notification, no responder text | ✔ recorded and delivered |
| `MARK_SAFE` | Closes the alert as a false positive, silently | ✔ recorded |
| `END_CALL` | Would end the member's live call | ✖ `RECORDED_ONLY`, or **`501 SH-50101`** — open item F-1 |
| `BLOCK_NUMBER` | Would block the caller | ✖ `RECORDED_ONLY`, or **`501 SH-50101`** — open item F-2 |

The last two are in the contract because FSC accepts them and the product asked for them. With `availableActions` gone there is nothing to withhold them from, so the client must know not to offer them — and if it does, the explicit `501` is what stops a button that appears to work and does nothing.

`BLOCK_NUMBER` sends no caller number. The `alertId` carries it, and BEFE blocks server-side — so the unmasked caller MSISDN is never something the handset has to hold or hand back.

### `responderMsisdn` is client-asserted — and that is a security boundary

FSC performs **no actor authorisation of any kind**: it records whatever `responderMsisdn` it is sent. The field is in the body because that is where FSC takes it, which means the caller is now asserting who they are. BEFE must therefore do two checks before forwarding, and `403 SH-40302` covers both:

| Check | Without it |
|---|---|
| `responderMsisdn` **is** the authenticated caller's own number | Any member can act as any other, and `actionsTaken[]` names the wrong person |
| the caller is a **responder or admin** in the circle | Any member can warn, silence or block on another member's behalf |

This is the one place where the field-for-field body costs something real. In v1.x the responder was resolved from the token and never appeared in the request, so impersonation was unrepresentable; now it is representable and refused. **The check is not optional, and a deployment that skips it ships an impersonation primitive.**

`actionTimestamp` is optional — server receipt time is used when it is absent — and a timestamp more than 5 minutes from server time is rejected with `400 SH-40001` rather than trusted into the log.

**Not idempotent by default**, because two `WARN`s are two decisions a responder made. Send `Idempotency-Key` to make a retry safe; within 24 hours the stored result is replayed instead of warning the member twice. An action that would not change the alert's state comes back `SKIPPED` with no downstream call.

```json
{
  "data": {
    "alert": { "alertId": "SPM-88213", "…": "…", "status": "Warned",
               "actionsTaken": [ { "action": "WARN", "byMsisdn": "9810000001",
                                   "at": "2026-12-08T13:42:40Z",
                                   "message": "Don't share any OTP - hang up",
                                   "outcome": "APPLIED" } ] },
    "outcome": "APPLIED", "memberNotified": true
  },
  "traceId": "dajkkl_12374", "status": "SUCCESS",
  "message": "Warning sent to the member", "errors": null, "statusCode": 200
}
```

The response carries **the same `FraudAlert` the read returns**, as it stands after the action, so the screen re-renders without a second request. FSC's action response is a bare `{responseCode, responseMessage, transactionId}`, so BEFE re-reads the alert to build this — one extra downstream `GET` per action, cheaper than the round trip it saves the handset.

`memberNotified` is `false` for `MARK_SAFE`, which is a responder-side judgement and deliberately silent.

---

## 5. Read state — why there is no field for it

v1.1 carried `unread` on the alert and a `read[]` section on the write. Both are gone, and nothing replaced them.

FSC has no concept of read or unread, so every part of it was BEFE-invented: a field on a read that mirrors nothing downstream, and a write section that made no downstream call. Pinning the contract to the downstream removed the place it could live.

The badge is therefore **per-device, in app storage**. What is lost is cross-device sync: reading an alert on the phone does not clear the dot on the tablet. What is gained is that the only write in this BEFE is one that something downstream actually performs.

If cross-device badges turn out to matter, the honest fix is an FSC field or a BEFE endpoint that is argued for on its own merits — not a section smuggled into a write that otherwise mirrors the downstream exactly.

---

## 6. Consent and masking

A fraud alert tells the circle that a **named relative is on a call with a specific number**. That is call metadata about an adult, shown to their family, so it is gated on the member's own consent:

* No consent → `412 SH-41202`, **no downstream call is made**, and neither detail nor actions are served.
* The alert still counts toward Layer-1's `activeAlertsCount`. Hiding its existence would be its own kind of dishonest; what is withheld is everything identifying.
* Consent is BEFE state — FSC has none — captured when the member joins the circle or first enables the feature. **Where it is captured is a product decision still open**, and it blocks the pilot, not the build.

### Masking changed in v2.0, and it was forced

v1.x masked `memberMsisdn` and `callerMsisdn` in every response. With `membershipId` and `memberDisplayName` removed, `memberMsisdn` is the **only** way the app can tell which relative an alert is about — masking it would leave the feature unable to name the person it is warning you about. So both MSISDNs are now passed through as FSC sends them.

| | v1.x | v2.0 |
|---|---|---|
| `memberMsisdn` | masked | **unmasked** — the app's only key into its own circle |
| `callerMsisdn` | masked | passed through as captured |
| in logs | never in full | **unchanged: never in full** |
| sent back by the client | — | never; `BLOCK_NUMBER` acts from the `alertId` |

The member's own number is one the app already holds from Layer-1 `/home`, so masking it bought nothing once the id was gone. Masking is now a **logging and UI policy** rather than a contract feature: full MSISDNs still never reach a log, and the UI can mask on screen if the product wants it. If the product would rather keep the caller number masked on the wire, that is a one-line change to the FSC client — it does not need a field.

---

## 7. Error codes

| HTTP | Code | Meaning |
|---|---|---|
| 400 | `SH-40001` | Validation failed |
| 401 | `SH-40101` | Missing or invalid token |
| 403 | `SH-40301` | Caller is not a member of the circle |
| 403 | `SH-40302` | `responderMsisdn` is not the authenticated caller, **or** the caller is not a responder — BEFE-enforced; FSC does not check either |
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
| `GET /fraud-alerts` | `GET /fraud/alert/fetch` → `spamAlertInfo[]` | `actionsTaken[]`, `pollAfterSeconds`, consent gate — nothing else |
| `POST /fraud-alerts` | `POST /fraud/alert/action`, then a re-read for the response | responder + impersonation checks, action log, idempotency |
| *(history)* | `GET /history/fetch?eventType=FRAUD` | served by **Layer-1**, not here |
| *(push)* | `POST /alarm/incoming`? | **undocumented — open item F-7** |

### Field mapping

Thirteen fields, thirteen fields, no renames. The table is short because the contract is the downstream contract.

| FSC `SpamAlertInfo` | BEFE `FraudAlert` | Note |
|---|---|---|
| `alertId` | `alertId` | the id Layer-1 hands over in `activeAlert.alertId` |
| `familyId` | `familyId` | |
| `memberMsisdn` | `memberMsisdn` | **unmasked** — the app's only key into its circle; never logged in full |
| `callerMsisdn` | `callerMsisdn` | passed through; never logged in full |
| `alertType`, `riskLevel`, `status` | same | passed through |
| `otpCount`, `callTimerSeconds`, `callActive` | same | the live fields |
| `capturedData` | `capturedData` | **opaque string**, not parsed — open item F-3 |
| `additionalData` | `additionalData` | opaque, same as `capturedData`. Re-added in v2.0 |
| `lastUpdatedOn` | `lastUpdatedOn` | |
| — | `actionsTaken[]` | the only addition. FSC keeps no action log — F-4 |

Removed in v2.0: `membershipId`, `memberDisplayName`, `narrative`, `availableActions`, `unread`, `startedAt`, `activeCount`.

| FSC `RequestSpamAlertActionPojo` | BEFE `FraudActionRequest` |
|---|---|
| `alertId`, `responderMsisdn`, `action` (required) | identical |
| `actionTimestamp`, `message`, `additionalData` | identical |
| — | nothing added; `additionalProperties: false` |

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
| **F-11** | No `availableActions`: a user can press a button that then fails `409` / `501`. Accepted consequence of the field-for-field read | App + Product | No — measure the 409 rate in pilot |
| — | Where consent is captured (circle join vs first alert) | Product | **Pilot** |

---

## 10. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 8 Dec 2026 | First cut against FSC v2.2. Wrapped envelope, consent gate, responder authorisation, `availableActions`. No change to Layer-1 or Layer-2. |
| 2.0 | 9 Dec 2026 | **Field-for-field with the downstream.** The read returns exactly FSC's `SpamAlertInfo` (13 fields, FSC's own order and names) plus `actionsTaken[]`; the write body is exactly `RequestSpamAlertActionPojo`, one action on one alert. Removed from the read: `membershipId`, `memberDisplayName`, `narrative`, `availableActions`, `unread`, `startedAt`, `activeCount`. Re-added: `additionalData`. The write loses `actions[]` / `read[]` and gains `responderMsisdn`, `actionTimestamp`, `additionalData`; `responderMsisdn` is client-asserted and **must** be checked against the authenticated caller (§4). Read state has no field at all (§5). `memberMsisdn` is now unmasked, because nothing else identifies the member (§6). No `PARTIAL`. **Breaking.** |
| 1.1 | 9 Dec 2026 | **Three operations → two**, 1:1 with the two FSC endpoints. `POST /fraud-alerts/{alertId}/actions` and `POST /fraud-alerts/read` are replaced by a single `POST /fraud-alerts` with `actions[]` and `read[]` sections, the same shape as `POST /protection`. Read state keeps its behaviour but stops being an endpoint with no downstream. Authorisation is now per section, documented in §4. Results are per item with partial application. |
