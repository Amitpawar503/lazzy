# BEFE Fraud Alert — HLD & LLD

**Spec** `befe-fraud-swagger.json` v1.0 · **Downstream** FSC v2.2 `/api/v1/fraud/alert/*` · **Date** 8 December 2026

A separate BEFE for live fraud/spam call alerts. Layer-1 and Layer-2 are untouched — see §1 for why, and `FSC-v2.2-BEFE-Impact-Analysis.md` §5 for the full argument.

---

## 1. Where it sits

```mermaid
flowchart LR
  subgraph APP["Safety Circle app"]
    HOME["Home<br/>alert badge"]
    FRAUD["Fraud alert sheet<br/>live timer + actions"]
    HIST["History tab"]
  end

  subgraph BEFE["Channel BE / Guardian"]
    L1["Layer-1<br/>/home /members /history<br/>FLAT envelope · ETagged"]
    FB["Fraud BEFE<br/>/fraud-alerts<br/>WRAPPED · no-store"]
    STORE[("BEFE store<br/>consent · audit log<br/>idempotency · copy")]
  end

  subgraph DOWN["Downstream"]
    FSC["FSC v2.2<br/>/fraud/alert/fetch<br/>/fraud/alert/action<br/>/history/fetch"]
    UCM["UCM<br/>names · relations · roles"]
    PUSH["Alarm / push<br/>/alarm/incoming"]
  end

  HOME -->|"activeAlert.alertId"| FRAUD
  HOME --> L1
  HIST --> L1
  FRAUD --> FB
  L1 --> FSC
  L1 --> UCM
  FB --> FSC
  FB --> UCM
  FB <--> STORE
  PUSH -.->|"alert raised"| APP
  FSC -.-> PUSH

  style FB fill:#ffe6e6,stroke:#c00,stroke-width:2px
  style STORE fill:#fff4e6,stroke:#e68a00
  style L1 fill:#e6f3ff,stroke:#06c
  style PUSH stroke-dasharray: 5 5
```

**Two operations, 1:1 with FSC.** `GET /fraud-alerts` fronts `/fraud/alert/fetch`; `POST /fraud-alerts` fronts `/fraud/alert/action` and also carries per-viewer read state as a second section. Read state has no downstream, and it deliberately does not get an endpoint of its own: a BEFE surface wider than the downstream it fronts is a surface somebody has to justify later. The cost is that authorisation is evaluated **per section** — `actions` needs a responder, `read` needs only circle membership — rather than per endpoint.

The dashed push path is **open item F-7** — undocumented in FSC v2.2. Until it exists the app learns about an alert by polling, which is not good enough for a safety feature: a fraud call lasts two minutes and a 60-second poll finds out halfway through.

Layer-1 (blue) and the Fraud BEFE (red) touch at exactly one point: the `alertId` the Home screen already carries.

---

## 2. What BEFE owns that FSC does not have

v2.0 pinned the payloads to the downstream field for field, which shortened this
list to the things that are genuinely BEFE's job rather than the things BEFE
found convenient to compose.

| BEFE state | Why it cannot live downstream |
|---|---|
| **Consent** | FSC has no notion of it. A fraud alert tells the circle a named relative is on a call with a specific number — call metadata about an adult, shown to their family |
| **Audit log** | `SpamAlertInfo` carries only the current `status`, so there is no downstream record of who acted and when. BEFE keeps one for **audit only** — since v2.0 it is not returned on any response, so no screen can show it (open item F-4) |
| **Responder authority** | FSC accepts any `responderMsisdn` sent to it, and v2.0 puts that field in the request body — so BEFE must check it both ways: that it is the caller's own number, and that the caller may act at all |
| **Poll cadence** | `pollAfterSeconds` is not derivable from the alerts, and the alternative is every handset choosing its own interval |
| **Idempotency replay** | `Idempotency-Key` for 24 hours, so a retried `WARN` does not warn twice |

Dropped in v2.0, with where the job went:

| Was BEFE's | Now |
|---|---|
| **Read state** | Nowhere. Per-device, in app storage. It had no FSC endpoint and no longer has a BEFE field — see §5 of the API contract |
| **Narrative copy** | Each surface composes its own. The `fraud_copy` table stays for push and history copy, which are BEFE's own output, not a response field |
| **Risk → copy map** | Same: still used to render push text, no longer returned on the read |
| **Name / id resolution** | The app matches `memberMsisdn` against the circle it holds from Layer-1 `/home`. UCM is still called, but only for the responder check |

That is what makes this a service with persistence rather than a pass-through adapter.

---

## 3. Sequence: a fraud call, start to finish

```mermaid
sequenceDiagram
  autonumber
  participant N as Network / FSC
  participant P as Push
  participant A as App (responder)
  participant B as Fraud BEFE
  participant S as BEFE store
  participant U as UCM

  N->>N: spam call detected on Mom's line
  N->>P: alert raised (F-7: contract undocumented)
  P-->>A: "Mom is on a flagged call"

  A->>B: GET /fraud-alerts?familyId=FAM1024
  B->>S: consent for member?
  S-->>B: granted
  B->>N: GET /fraud/alert/fetch?familyId
  N-->>B: spamAlertInfo[] (MSISDNs, otpCount, callTimerSeconds, status)
  B-->>A: 200 no-store · spamAlertInfo passed through · pollAfterSeconds=5
  A->>A: match memberMsisdn to Mom from the Layer-1 circle

  loop while callActive
    A->>B: GET /fraud-alerts (every 5s)
    B-->>A: callTimerSeconds advancing, otpCount=3
  end

  A->>B: POST /fraud-alerts {alertId, responderMsisdn, WARN, message}
  B->>B: responderMsisdn == authenticated caller?
  B->>U: is that caller a responder in the circle?
  U-->>B: yes (ADMIN)
  B->>N: POST /fraud/alert/action (body forwarded unchanged)
  N-->>B: responseCode 0
  B->>S: append to audit log
  B-->>A: 200 · responseCode · responseMessage · transactionId

  N->>N: call ends
  A->>B: GET /fraud-alerts
  B-->>A: callActive=false · pollAfterSeconds=60
  A->>A: stop offering END_CALL
```

Four steps carry the weight of v2.0, and two of them are steps the app takes on its own.

**Step 10** is the app naming the member. v1.x returned `membershipId` and `memberDisplayName`; v2.0 returns neither, so the app matches `memberMsisdn` against the circle it already holds from Layer-1 `/home`. That match is also why `memberMsisdn` is no longer masked — see §6.4.

**Step 14** is the impersonation check. `responderMsisdn` arrives in the request body now, so BEFE compares it with the authenticated caller before anything is forwarded; step 15 then checks that caller may act at all. Skip step 14 and the audit log names whoever the caller claimed to be.

**Step 20** is FSC's three fields, passed through. The write does not return the alert and BEFE does not re-read it, so the screen's new state comes from the next poll — which during a live call is 5 seconds away.

**Step 24** is the cost of dropping `availableActions`, stated plainly: nothing tells the app that `END_CALL` has stopped being valid except `callActive` going false at step 23, and the app has to notice by itself. Miss it and the user presses a button that returns `409`.

---

## 4. Sequence: consent refused

```mermaid
sequenceDiagram
  autonumber
  participant A as App (responder)
  participant B as Fraud BEFE
  participant S as BEFE store
  participant N as FSC

  A->>B: GET /fraud-alerts?familyId&alertId=SPM-88213
  B->>S: consent for the member on this alert?
  S-->>B: NOT granted
  B--xN: no downstream call made
  B-->>A: 412 SH-41202 — counted, not detailed
  Note over A,B: the circle sees "1 alert" but no number,<br/>no timer and no actions
```

The alert still counts toward `activeAlertsCount` — hiding its existence would be its own kind of dishonest — but nothing identifying is served and no action is accepted.

---

## 5. Alert state machine

```mermaid
stateDiagram-v2
  [*] --> Active: network raises alert
  Active --> Warned: WARN / NOTIFY_MEMBER
  Active --> Safe: MARK_SAFE
  Active --> Ended: call ends
  Warned --> Safe: MARK_SAFE
  Warned --> Ended: call ends
  Ended --> Safe: MARK_SAFE
  Safe --> [*]: ages out of live window
  Ended --> [*]: ages out of live window

  note right of Active
    callActive=true
    client offers WARN, NOTIFY_MEMBER, MARK_SAFE
    END_CALL has no downstream (F-1)
  end note

  note right of Ended
    callActive=false
    client offers MARK_SAFE only
  end note
```

The notes say *client offers*, not *availableActions*. v2.0 removed that field, so this state machine is the contract the app has to implement against — which is why it is here and not only in the swagger.

Once an alert ages out of the live window `GET /fraud-alerts` returns `404 SH-40403`. It is not gone — it is in Layer-1 `GET /history?eventType=FRAUD`, which is the boundary this design keeps: **live state here, settled history there.**

---

## 6. LLD

### 6.1 Tables

| Table | Key | Holds | Retention |
|---|---|---|---|
| `fraud_consent` | `(membership_id)` | `state` (GRANTED/REFUSED/PENDING), `decided_at`, `source` | life of membership |
| `fraud_action_log` | `(alert_id, seq)` | `action`, `by_membership_id`, `by_msisdn`, `at`, `message`, `downstream_code`, `transaction_id` | 90 days (**audit only — never returned**) |
| `fraud_alert_cache` | `(alert_id)` | last FSC snapshot + `fetched_at` | 15 min after close |
| `fraud_copy` | `(alert_type, risk_level, locale, version)` | push / history copy template | versioned |
| `fraud_idempotency` | `(key)` | stored write result | 24 h |

`fraud_alert_read` is gone in v2.0: read state has no field on either operation, so there is nothing to persist. `fraud_copy` stays, but it now feeds push notifications and history copy — BEFE's own output — rather than a `narrative` field on the read.

`fraud_action_log` is now **audit only**. v2.0 removed `actionsTaken[]` from the read, so nothing in the API surfaces it; it exists so that a dispute about who warned whom can be answered, and so `Idempotency-Key` replay has something to replay. It keeps `by_msisdn` alongside `by_membership_id` because the membership id is no longer on the wire anywhere, and `transaction_id` because that is the handle FSC support will ask for. Never written to an application log in full.

**This is a product gap, not a technical one.** No screen can show "you warned Mom at 1:42 pm", and two responders can warn the same member seconds apart without either seeing the other. **F-4** asks FSC to return the log on `SpamAlertInfo`; if it does, the field comes back for free, because it would then be part of the downstream contract rather than something BEFE composes.

`fraud_alert_cache` is **not** a response cache — the response is `no-store`. It exists so that marking an alert read, or rendering history copy, does not require a downstream call, and so an FSC blip does not blank a sheet the user is looking at.

### 6.2 Which actions are valid — and who decides now

v1.x derived `availableActions` server-side and returned it. v2.0 does not return
it, so the same rules have to live in each client. They are written here because
they are still **the server's rules** — they are what `409` and `501` enforce —
and a client table that disagrees with them is the bug this section exists to
prevent.

```
base = [WARN, NOTIFY_MEMBER, MARK_SAFE, END_CALL, BLOCK_NUMBER]

drop END_CALL        unless callActive                     (nothing to end)
drop END_CALL        always                                (F-1: no downstream)
drop BLOCK_NUMBER    always                                (F-2: no downstream)
drop WARN, NOTIFY_MEMBER  if status == Safe                (already judged benign)
drop MARK_SAFE       if status == Safe                     (no-op)
drop everything      if caller is not a responder/admin    (403 SH-40302)
```

The client can evaluate every line except the last from `status` and `callActive`,
which are both on the read. It **cannot** evaluate the responder check — that
needs the circle's roles — so a non-responder's buttons are only refused at the
write, with `403 SH-40302`. An app that knows the caller's own role from Layer-1
should hide the buttons too, but the server is what enforces it.

The two `always` lines are the honest part: both actions are in the contract
because FSC accepts them and the product asked for them, and neither does
anything yet. With no `availableActions` to withhold them from, `501 SH-50101` is
the only thing preventing "the button worked and nothing happened" — recorded as
**F-11**, to be measured in pilot by the `409` and `501` rates.

### 6.3 Poll cadence

| Condition | `pollAfterSeconds` |
|---|---|
| any alert with `callActive = true` | 5 |
| alerts open, no call active | 60 |
| nothing live | 0 — stop polling |

Server-sent rather than client-chosen, because the alternative is every handset picking its own interval and the number only moving with an app release. `429 SH-42901` is returned to a client polling faster than the hint.

### 6.4 MSISDNs and logging

**This changed in v2.0, and it was forced by the field trim.** With
`membershipId` and `memberDisplayName` removed from the read, `memberMsisdn` is
the only thing that tells the app which relative an alert is about. Masking it
would have left the feature unable to name the person it is warning you about, so
both MSISDNs are now passed through as FSC sends them.

| | v1.x | v2.0 |
|---|---|---|
| `memberMsisdn` on the wire | masked | **unmasked** — the app's only key into its own circle |
| `callerMsisdn` on the wire | masked | passed through as captured |
| in application logs | never in full | **unchanged: never in full**, masked at the log appender |
| in `fraud_action_log` | membership id only | membership id **and** MSISDN, as audit data, 90 days, never returned |
| sent back by the client | — | never: `BLOCK_NUMBER` acts from the `alertId` |

The member's own number is one the app already holds from Layer-1 `/home`, so
masking it on this read bought nothing once the id was gone. Masking is now a
**logging and UI policy**, not a contract feature: the log appender still masks,
and the UI can mask on screen if the product prefers it. If the caller number
should stay masked on the wire, that is a one-line change in the FSC client — it
needs no field and no contract change.

### 6.5 Error mapping

| FSC / internal | BEFE | Note |
|---|---|---|
| `responseCode = 0` | `200` | |
| alert id unknown / aged out | `404 SH-40403` | |
| caller not in circle (UCM) | `403 SH-40301` | |
| `responderMsisdn` != authenticated caller | `403 SH-40302` | **BEFE-enforced; FSC does not check.** Without it the body is an impersonation primitive |
| caller in circle, not a responder | `403 SH-40302` | BEFE-enforced; FSC does not check |
| action invalid for state | `409 SH-40904` | Nothing prevents it now — the client's rule table is all that keeps the rate low (F-11) |
| `actionTimestamp` more than 5 min from server time | `400 SH-40001` | Client-supplied since v2.0; not trusted into the log |
| `END_CALL` / `BLOCK_NUMBER` | `501 SH-50101` | Honest "not wired yet" |
| consent not granted | `412 SH-41202` | No downstream call made |
| FSC 5xx / unparseable | `502 SH-50302` | Matches Layer-1/2; Protection uses `SH-50303` (F-8) |
| FSC timeout (> 3 s) | `504 SH-50401` | |

### 6.6 Resilience

| Failure | Behaviour |
|---|---|
| FSC fetch times out | serve `fraud_alert_cache` with its `fetched_at`; never a blank sheet mid-call |
| UCM unavailable | **reads are unaffected** — v2.0 resolves no names. Writes are refused `403`: the responder check cannot be made, and failing closed is the only safe direction |
| store unavailable | **the read is unaffected** — v2.0 serves FSC's payload straight through and needs no store. **The write is refused**: an unlogged responder action is worse than a failed one |
| FSC action returns 5xx | `502`, nothing appended to the log, no optimistic UI state |

### 6.7 Observability

Per request: `traceId`, `familyId`, `alertId`, caller role, action, FSC `responseCode` and `transactionId`, FSC latency, cache-served flag. Alerts worth paging on: `501` rate > 0 and `409 SH-40904` rate climbing (a client's action rules have drifted from the server's — **F-11**, and the metric that decides whether a derived field has to come back), `412` rate climbing (consent capture is broken), fetch p99 > 3 s during active calls, and any `403 SH-40302` burst — which since v2.0 means either a non-responder trying actions or **somebody sending another member's `responderMsisdn`**, and the two must be counted separately.

### 6.8 Build order

1. `GET /fraud-alerts` as a pass-through of `spamAlertInfo[]`, plus `pollAfterSeconds` — read-only, no UCM, shippable alone
2. `fraud_consent` + the `412` gate — **before** any pilot, not after
3. `POST /fraud-alerts` for `WARN` / `NOTIFY_MEMBER` / `MARK_SAFE`: the impersonation check, the responder check, and the audit log. The response is FSC's three fields passed through — there is no refresh read to build. **The two checks ship with the endpoint, not after it**
5. Push integration — needs F-7 resolved
6. `END_CALL` / `BLOCK_NUMBER` — needs F-1 / F-2, plus a legal basis for acting on a third party's call

### 6.9 What blocks build

| Blocker | Effect if unresolved |
|---|---|
| **F-7 no push contract** | Alerts arrive by polling only. A two-minute call and a 60-second poll means the circle finds out when it is half over. This is the one that decides whether the feature works |
| **F-6 `otpCount` provenance** | The headline signal — "3 OTPs were read out" — has no documented reporting path |
| **F-3 `capturedData` schema** | Stays an opaque string; nothing can be shown from it |
| **F-1 / F-2** | Two of five actions ship disabled |
| **Consent capture** | Needs a product decision on where consent is asked (circle join vs first alert) before step 2 |
| **F-11 no `availableActions`** | Does not block build. Each client carries the §6.2 rule table, and a drift between a client's copy and the server's shows up as a `409` rate rather than a wrong answer |
