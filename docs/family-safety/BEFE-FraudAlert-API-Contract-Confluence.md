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
| **3** | `GET /fraud-alerts` | `GET /fsc/api/v1/fraud/alert/fetch` | `SpamAlertInfo`, as-is |
| **4** | `POST /fraud-alerts` | `POST /fsc/api/v1/fraud/alert/action` | in: `RequestSpamAlertActionPojo` · out: `ResponseGenericPojo` |

Three schemas, one-to-one with FSC's, and nothing beside them:

| Here | FSC v2.2 | Fields |
|---|---|---|
| each alert on the read | `SpamAlertInfo` | 13 |
| the write body | `RequestSpamAlertActionPojo` | 6, three required |
| `data` on the write's response | `ResponseGenericPojo` | 3 |

No renames, no additions, nothing composed on top. **BEFE forwards; it does not translate.**

All three are enforced, not just documented: `tools/build-befe-fraud-swagger.py` and `tools/validate-befe-specs.py` both assert the field lists against `fsc-swagger-v2.2.json` and fail the build if any of them drifts.

### What this costs, and who pays it

This is narrower than the v1.x contract it replaces. v1.x added `membershipId`, display names, a `narrative` line, `availableActions`, `unread` and an `actionsTaken[]` log, shaped the write as two sections of arrays, and answered that write with the updated alert. All of that is gone, and four jobs move to the client:

| Was | Now |
|---|---|
| `availableActions` told the UI which buttons to offer | The app derives them from `status` and `callActive`. `409 SH-40904` / `501 SH-50101` are the only guard, and they arrive **after** the user has pressed — see **F-11** |
| `membershipId` + `memberDisplayName` named the member | The app matches `memberMsisdn` against the circle it already holds from Layer-1 `/home`. This is why `memberMsisdn` is now returned **unmasked** — see §6 |
| `unread` drove a cross-device badge | Per-device, in app storage. Read state never had an FSC endpoint and no longer has a BEFE field |
| `actionsTaken[]` showed who acted and when | Nothing shows it. FSC returns no log and BEFE no longer adds one — see §3 |
| the write returned the updated alert | The write returns FSC's three fields. A client that needs the new state calls `GET` afterwards |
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
      "lastUpdatedOn": "2026-12-08T13:42:04Z"
    }],
    "pollAfterSeconds": 5
  },
  "traceId": "dajkkl_12373", "status": "SUCCESS",
  "message": "Fraud alerts fetched successfully", "errors": null, "statusCode": 200
}
```

Thirteen fields from FSC and nothing else. `pollAfterSeconds` sits beside `alerts[]`, not inside an alert; it is kept because it is **not derivable** from the payload and the alternative is every handset picking its own interval. `activeCount` was dropped for the opposite reason — the client can count `status == "Active"` itself.

### There is no action log

v1.x returned `actionsTaken[]` — who warned, when, with what text — built from a BEFE-side log, because `SpamAlertInfo` carries only the alert's current `status`. v2.0 removed it, so the payload now says what state the alert is in and nothing about how it got there.

Two things follow, and they are worth deciding on before build rather than after:

* The UI cannot say *"you warned Mom at 1:42 pm."* It can only say *Warned*.
* Two responders can warn the same member within seconds of each other, and neither screen will show that the other already did.

BEFE still writes `fraud_action_log` for audit — the record exists, it is simply not on the wire. **F-4** asks FSC to return the log on `SpamAlertInfo`; if it does, this becomes a field that costs nothing, because it would then be part of the downstream contract rather than something BEFE composes.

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
| `END_CALL` | Would end the member's live call | ✖ recorded only; **`501 SH-50101`** where switched off — F-1 |
| `BLOCK_NUMBER` | Would block the caller | ✖ recorded only; **`501 SH-50101`** where switched off — F-2 |

The last two are in the contract because FSC accepts them and the product asked for them. With `availableActions` gone there is nothing to withhold them from, so the client must know not to offer them.

> **Worth being blunt about.** With the `outcome` field gone too, a deployment that does *not* return `501` answers `END_CALL` with an ordinary `200` — FSC recorded it, nothing ended the call, and **the response is indistinguishable from success.** Until F-1 and F-2 close, either keep the `501` switched on or do not offer these two buttons at all.

`BLOCK_NUMBER` sends no caller number. The `alertId` carries it, and BEFE blocks server-side — so the unmasked caller MSISDN is never something the handset has to hold or hand back.

### `responderMsisdn` is client-asserted — and that is a security boundary

FSC performs **no actor authorisation of any kind**: it records whatever `responderMsisdn` it is sent. The field is in the body because that is where FSC takes it, which means the caller is now asserting who they are. BEFE must therefore do two checks before forwarding, and `403 SH-40302` covers both:

| Check | Without it |
|---|---|
| `responderMsisdn` **is** the authenticated caller's own number | Any member can act as any other, and the audit log names the wrong person |
| the caller is a **responder or admin** in the circle | Any member can warn, silence or block on another member's behalf |

This is the one place where the field-for-field body costs something real. In v1.x the responder was resolved from the token and never appeared in the request, so impersonation was unrepresentable; now it is representable and refused. **The check is not optional, and a deployment that skips it ships an impersonation primitive.**

`actionTimestamp` is optional — server receipt time is used when it is absent — and a timestamp more than 5 minutes from server time is rejected with `400 SH-40001` rather than trusted into the log.

**Not idempotent by default**, because two `WARN`s are two decisions a responder made. Send `Idempotency-Key` to make a retry safe; within 24 hours the stored result is replayed instead of warning the member twice. An action that would not change the alert's state comes back `SKIPPED` with no downstream call.

```json
{
  "data": {
    "responseCode": "0",
    "responseMessage": "SUCCESS",
    "transactionId": "TXN-99812"
  },
  "traceId": "dajkkl_12374", "status": "SUCCESS",
  "message": "Action recorded", "errors": null, "statusCode": 200
}
```

**`data` is FSC's `ResponseGenericPojo`, passed through.** The downstream action API answers with three fields, so this does too. No alert comes back and BEFE performs no re-read to build one.

`transactionId` is not `traceId`. `traceId` is the BEFE request trace; `transactionId` is FSC's own handle for the action, and it is the one a support query about a missing warning needs.

The alert's new state is therefore **not** in this response. A client that needs to re-render calls `GET /fraud-alerts?alertId=…` afterwards — which, during a live call, it is polling every 5 seconds anyway, so in the case that matters the extra call is one the client was about to make.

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
| `GET /fraud-alerts` | `GET /fraud/alert/fetch` → `spamAlertInfo[]` | `pollAfterSeconds`, consent gate — nothing else |
| `POST /fraud-alerts` | `POST /fraud/alert/action` → `ResponseGenericPojo` | responder + impersonation checks, audit log, idempotency |
| *(history)* | `GET /history/fetch?eventType=FRAUD` | served by **Layer-1**, not here |
| *(push)* | `POST /alarm/incoming`? | **undocumented — open item F-7** |

### Field mapping

Thirteen fields, thirteen fields, no renames and no additions. The table is short because the contract is the downstream contract.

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

Nothing is added. Removed in v2.0: `membershipId`, `memberDisplayName`, `narrative`, `availableActions`, `unread`, `startedAt`, `actionsTaken`, and `activeCount` on the container.

| FSC `RequestSpamAlertActionPojo` | BEFE `FraudActionRequest` |
|---|---|
| `alertId`, `responderMsisdn`, `action` (required) | identical |
| `actionTimestamp`, `message`, `additionalData` | identical |
| — | nothing added; `additionalProperties: false` |

| FSC `ResponseGenericPojo` | BEFE `data` on the write |
|---|---|
| `responseCode`, `responseMessage`, `transactionId` | identical, passed through |

---

## 9. Open items

| # | Item | Owner | Blocks |
|---|---|---|---|
| **F-7** | No push contract for fraud alerts | FSC | **Yes — the feature.** A 2-minute call against a 60-second poll means the circle finds out halfway through |
| **F-6** | `otpCount` provenance — on-device detection, no reporting API in v2.2 | App + FSC | OTP alerts |
| **F-1** | `END_CALL` recorded, nothing acts on it; also needs a network capability and a legal basis for acting on a third party's call | FSC + Network + Legal | That action |
| **F-2** | `BLOCK_NUMBER` recorded, not applied | FSC + Network | That action |
| **F-3** | `capturedData` has no published schema | FSC | Showing anything from it |
| **F-4** | FSC returns no action log, only the current `status` — and since v2.0 BEFE does not return one either, so no screen can show who acted and when | FSC | No, but it is a visible product gap |
| **F-5** | `WARN` vs `NOTIFY_MEMBER` overlap — confirm the product difference or drop one | Product | No |
| **F-8** | 502 code differs between Protection and the rest | BEFE | No |
| **F-11** | No `availableActions`: a user can press a button that then fails `409` / `501`. Accepted consequence of the field-for-field read | App + Product | No — measure the 409 rate in pilot |
| — | Where consent is captured (circle join vs first alert) | Product | **Pilot** |

---

## 10. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 8 Dec 2026 | First cut against FSC v2.2. Wrapped envelope, consent gate, responder authorisation, `availableActions`. No change to Layer-1 or Layer-2. |
| 2.0 | 9 Dec 2026 | **Field-for-field with the downstream, in three schemas and nothing beside them.** The read returns exactly FSC's `SpamAlertInfo` — 13 fields, FSC's own order and names, **nothing added**. The write body is exactly `RequestSpamAlertActionPojo`, one action on one alert; its response `data` is exactly `ResponseGenericPojo` (`responseCode`, `responseMessage`, `transactionId`), **not** the updated alert, and BEFE performs no re-read to build one.<br><br>Removed from the read: `membershipId`, `memberDisplayName`, `narrative`, `availableActions`, `unread`, `startedAt`, `actionsTaken[]`, and `activeCount` on the container. Re-added: `additionalData`. The write loses `actions[]` / `read[]` and gains `responderMsisdn`, `actionTimestamp`, `additionalData`.<br><br>Consequences, all documented in the sections named: `responderMsisdn` is client-asserted and **must** be checked against the authenticated caller (§4); no screen can show who acted and when (§3, F-4); read state has no field at all (§5); `memberMsisdn` is unmasked, because nothing else identifies the member (§6); `END_CALL` / `BLOCK_NUMBER` without the `501` are indistinguishable from success (§4). No `PARTIAL`. **Breaking.** |
| 1.1 | 9 Dec 2026 | **Three operations → two**, 1:1 with the two FSC endpoints. `POST /fraud-alerts/{alertId}/actions` and `POST /fraud-alerts/read` are replaced by a single `POST /fraud-alerts` with `actions[]` and `read[]` sections, the same shape as `POST /protection`. Read state keeps its behaviour but stops being an endpoint with no downstream. Authorisation is now per section, documented in §4. Results are per item with partial application. |
