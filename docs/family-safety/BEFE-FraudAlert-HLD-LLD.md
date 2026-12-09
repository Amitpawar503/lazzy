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
    STORE[("BEFE store<br/>consent · read state<br/>action log · copy")]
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

| BEFE state | Why it cannot live downstream |
|---|---|
| **Consent** | FSC has no notion of it. A fraud alert tells the circle a named relative is on a call with a specific number — call metadata about an adult, shown to their family |
| **Read state** | Per-viewer, not per-alert. One responder reading an alert must not clear the badge for the rest of the circle |
| **Action log** | `SpamAlertInfo` carries only the current `status`. Without our own log the UI cannot say "you warned Mom at 1:42 pm" (open item F-4) |
| **Narrative copy** | FSC sends no user-facing text. Three places would otherwise invent it — app, push, history — and word it differently |
| **Responder authority** | FSC accepts any `responderMsisdn` sent to it. The check that the caller may act has to be ours |
| **Risk → copy map** | `HIGH / MEDIUM / LOW` to colour and wording, versioned so copy changes don't need an app release |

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
  B->>U: names, relations, responder list
  U-->>B: "Mom" / M002 · responders
  B->>S: read state + action log
  S-->>B: unread=true, actions=[]
  B->>B: mask MSISDNs · compose narrative · derive availableActions
  B-->>A: 200 no-store · pollAfterSeconds=5

  loop while callActive
    A->>B: GET /fraud-alerts (every 5s)
    B-->>A: callTimerSeconds advancing, otpCount=3
  end

  A->>B: POST /fraud-alerts  actions:[{alertId SPM-88213, action WARN, message}]
  B->>S: caller is a responder?
  S-->>B: yes (ADMIN)
  B->>N: POST /fraud/alert/action {alertId, responderMsisdn, WARN, message}
  N-->>B: responseCode 0
  B->>S: append to action log
  B-->>A: 200 · results[0].alertStatus=Warned · availableActions=[NOTIFY_MEMBER, MARK_SAFE]

  N->>N: call ends
  A->>B: GET /fraud-alerts
  B-->>A: callActive=false · pollAfterSeconds=60 · END_CALL no longer offered
```

Steps 15–20 are the point of `availableActions`: the client never computes whether an action applies, so it can neither offer an impossible button nor send an invalid body.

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
    availableActions:
    WARN, NOTIFY_MEMBER, MARK_SAFE
    (END_CALL omitted: F-1)
  end note

  note right of Ended
    callActive=false
    availableActions: MARK_SAFE
  end note
```

Once an alert ages out of the live window `GET /fraud-alerts` returns `404 SH-40403`. It is not gone — it is in Layer-1 `GET /history?eventType=FRAUD`, which is the boundary this design keeps: **live state here, settled history there.**

---

## 6. LLD

### 6.1 Tables

| Table | Key | Holds | Retention |
|---|---|---|---|
| `fraud_consent` | `(membership_id)` | `state` (GRANTED/REFUSED/PENDING), `decided_at`, `source` | life of membership |
| `fraud_alert_read` | `(alert_id, viewer_membership_id)` | `read_at` | 30 days after alert closes |
| `fraud_action_log` | `(alert_id, seq)` | `action`, `by_membership_id`, `at`, `message`, `outcome`, `downstream_code` | 90 days (audit) |
| `fraud_alert_cache` | `(alert_id)` | last FSC snapshot + `fetched_at` | 15 min after close |
| `fraud_copy` | `(alert_type, risk_level, locale, version)` | narrative template | versioned |

`fraud_alert_cache` is **not** a response cache — the response is `no-store`. It exists so that marking an alert read, or rendering history copy, does not require a downstream call, and so an FSC blip does not blank a sheet the user is looking at.

### 6.2 Deriving `availableActions`

```
base = [WARN, NOTIFY_MEMBER, MARK_SAFE, END_CALL, BLOCK_NUMBER]

drop END_CALL        unless callActive                     (nothing to end)
drop END_CALL        always                                (F-1: no downstream)
drop BLOCK_NUMBER    always                                (F-2: no downstream)
drop WARN, NOTIFY_MEMBER  if status in (Safe,)             (already judged benign)
drop everything      if caller is not a responder/admin    (the actions section
                                                           is refused anyway; the
                                                           read section is not)
drop MARK_SAFE       if status == Safe                     (no-op)
```

The two `always` lines are the honest part: both actions are in the contract because FSC accepts them and the product asked for them, and both are withheld from `availableActions` until something downstream acts on them. A client that sends one anyway gets `501 SH-50101` rather than silent success — the failure mode that would otherwise be "the button worked and nothing happened".

### 6.3 Poll cadence

| Condition | `pollAfterSeconds` |
|---|---|
| any alert with `callActive = true` | 5 |
| alerts open, no call active | 60 |
| nothing live | 0 — stop polling |

Server-sent rather than client-chosen, because the alternative is every handset picking its own interval and the number only moving with an app release. `429 SH-42901` is returned to a client polling faster than the hint.

### 6.4 Masking

`memberMsisdn` and `callerMsisdn` are masked in every response (`98100*****2`) and never logged in full. The action log stores `by_membership_id`, not an MSISDN. The unmasked caller number is never returned to the app at all: the only legitimate use is `BLOCK_NUMBER`, which BEFE performs server-side from the `alertId` — so the number has no reason to reach the handset.

### 6.5 Error mapping

| FSC / internal | BEFE | Note |
|---|---|---|
| `responseCode = 0` | `200` | |
| alert id unknown / aged out | `404 SH-40403` | |
| caller not in circle (UCM) | `403 SH-40301` | |
| caller in circle, not a responder | `403 SH-40302` | BEFE-enforced; FSC does not check |
| action invalid for state | `409 SH-40904` | `availableActions` prevents it |
| `END_CALL` / `BLOCK_NUMBER` | `501 SH-50101` | Honest "not wired yet" |
| consent not granted | `412 SH-41202` | No downstream call made |
| FSC 5xx / unparseable | `502 SH-50302` | Matches Layer-1/2; Protection uses `SH-50303` (F-8) |
| FSC timeout (> 3 s) | `504 SH-50401` | |

### 6.6 Resilience

| Failure | Behaviour |
|---|---|
| FSC fetch times out | serve `fraud_alert_cache` with its `fetched_at`; never a blank sheet mid-call |
| UCM unavailable | serve with `memberDisplayName = null`; a nameless alert beats no alert |
| store unavailable | serve FSC data with `unread = null`, `actionsTaken = []`; reads degrade, **the `actions` section is refused** — an unlogged responder action is worse than a failed one. The `read` section is store-only, so it fails too, reported per item rather than failing the whole write |
| FSC action returns 5xx | `502`, nothing appended to the log, no optimistic UI state |

### 6.7 Observability

Per request: `traceId`, `familyId`, `alertId`, caller role, action, `outcome`, FSC latency, cache-served flag. Alerts worth paging on: `501` rate > 0 (a client is offering a button it should not), `412` rate climbing (consent capture is broken), fetch p99 > 3 s during active calls, and any `403 SH-40302` burst (someone is trying actions they may not take).

### 6.8 Build order

1. `GET /fraud-alerts` against FSC + UCM, masking, narrative, `pollAfterSeconds` — read-only, shippable alone
2. `fraud_consent` + the `412` gate — **before** any pilot, not after
3. the `read` section of `POST /fraud-alerts` + badge state
4. the `actions` section for `WARN` / `NOTIFY_MEMBER` / `MARK_SAFE`, with the per-section responder check and the action log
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
