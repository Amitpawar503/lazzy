# BEFE Layer-1 — Binding & Gap Analysis v2 (+ Enhancement Roadmap)

**Date:** 29 Nov 2026 · **Code:** `MYAIR-123570-Safety-Circle-APIs-amit @ cf8a318` (working tree)
**Inputs:** `befe-layer1-swagger(4)` (App→Channel-BE contract), `swagger-api-docs-FSC_v2.0` (downstream FSC), `befe-layer1-api-contract-confluence`, and the controller code at this commit.
Supersedes `BEFE-Layer1-Binding-Gap-Analysis.md` (which was `c129520`).

---

## 0. What changed since the last review (c129520 → cf8a318)

Three things are now **fixed** in code:

| Area | Before | Now (cf8a318) |
|---|---|---|
| **Envelope drift** | 3 shapes; History leaked `transactionId`; error body `{errors,traceId}` | Unified flat: success `{…,responseCode:"0",responseMessage:"SUCCESS",traceId}`; error `{responseCode,responseMessage,statusCode,traceId,errors[{code,message,field}]}` |
| **Error status/codes** | everything 400/502; `NET-/UCM-` codes | `AppErrorCode` carries `SH-xxxxx`+HTTP status+type+message; 403/404/504 reachable; audit logs the `SH` code + category |
| **Alerts on `/home`** | `activeAlertsCount`/`activeAlert` always null (history not called) | `HomeService` now calls `history/fetch`, `HomeMapper` computes `activeAlertsCount` + **per-member `activeAlert`** (latest active by MSISDN), and **soft-fails** to empty if history is down |

Good moves beyond the brief: the Home history fetch **degrades, not fails** (catches `AdapterException` → empty), and `MemberMapper` already accepts an `activeAlert` param (plumbing ready for the member page).

---

## 1. Endpoint binding matrix

| Layer-1 endpoint | Controller | Bound? | Note |
|---|---|---|---|
| `GET /home` | `fetchHome → HomeService` | ✅ **Bound** | UCM profile + FSC family/get + device/status/fetch + **history/fetch (alerts)** |
| `GET /members/{membershipId}` | `fetchMember → MemberService` | ⚠️ **Bound, different URI** | code is `GET /member?familyId&memberId` (query, singular) vs the contract path param |
| `GET /history` | `fetchHistory → HistoryService` | ✅ **Bound** | FSC history/fetch; **still no caller auth / role scoping** (see §4, E-A) |
| `POST /profile` | `fetchSafetyCircleProfile` | ➕ **Extra** | not in the Layer-1 contract |

---

## 2. Downstream FSC v2.0 coverage

| FSC v2.0 op | Wired? | Used by |
|---|---|---|
| `family/get` | ✅ | /home |
| `member/get` | ✅ | /member |
| `device/status/fetch` | ✅ | /home, /member |
| `history/fetch` | ✅ | /history **and now /home** |
| `trigger/checkin/status/check` | ❌ **not wired** | needed by /member (`latestCheckIn`,`checkInHistory`) |
| `trigger/sos/*`, `alarm/*`, `family/save`, `member/save|delete|role/update`, `trigger/checkin/` (writes) | ❌ | not Layer-1 reads (stub controllers / future) |
| UCM `fetchSafetyCircleProfile` | ✅ | /home, /member |
| UCM titles/`displayName` batch | ❌ **not wired** | contract shows `displayName` on every card + history row |

---

## 3. Field-level source status

### `/home` — much improved
| Field | Status | Note |
|---|---|---|
| `familyId/familyName/circleStatus` | ✅ | |
| `me`→`currentMember`, `members[]` | ✅ (renamed) | |
| `signals`→`deviceStatus` | ✅ (shape differs) | 8-field vs contract `signals` |
| `activeAlertsCount` | ✅ **now populated** | counts active-status history events |
| per-member `activeAlert` | ✅ **now populated** | latest active by `targetMsisdn` |
| `displayName` | ✖ **absent** | `MemberDetails` has no `displayName`; UCM titles unwired |
| `responders[]` | ✖ dropped | |
| `latestCheckInSummary`,`featuresBrokenHint` | 🟡 null | not computed |

### `/members/{membershipId}`
| Field | Status | Note |
|---|---|---|
| `member` | ✖ shape | `MemberDetails` with `deviceStatus` nested (contract = `MemberInfo` + external `deviceDetail`) |
| `deviceDetail` (20 fields) | ✖ not produced | only 8-field `deviceStatus` |
| `activeAlert` | 🟡 null | **`MemberMapper` accepts it but `MemberServiceImpl` passes `null`** — one-line win |
| `services[]` | ⛔ null | no source wired |
| `latestCheckIn`,`checkInHistory[]` | 🟡 null | **`trigger/checkin/status/check` unwired** (exists downstream) |
| `safetyReportUrl` | ⛔ null | no source |
| `deviceSafety`,`parentalControl` | ⛔ null | no Whalebone connector |
| `displayName` | ✖ absent | |

### `/history`
| Field | Status | Note |
|---|---|---|
| `historyInfos[]` | ✅ | |
| `displayName` per entry | ✖ absent | no UCM title enrichment; `HistoryItem` has no field |
| role-scoped visibility | ⛔ not implemented | `role` rejected (403), not re-derived from token |

---

## 4. Error-handling coverage vs `swagger(4)`

| Contract case | Expected | cf8a318 behaviour | Covered? |
|---|---|---|---|
| 400 `SH-40001` VALIDATION | validation/missing param | `MethodArgumentNotValid` + **`MissingServletRequestParameter`** + header → 400 | ✅ |
| 401 `SH-40101` AUTH | missing/invalid token | **code exists but no `AuthenticationEntryPoint` wired** → Spring's default empty 401 | ❌ **still a gap** |
| 403 `SH-40301` FORBIDDEN | caller not in circle | `CALLER_NOT_IN_CIRCLE`/`HISTORY_ROLE_UNSUPPORTED` → **403** | ✅ |
| 404 `SH-40401` NOT_FOUND | family/member not found | `PROFILE_NOT_FOUND`/`PARTY_GROUP_NOT_FOUND`/`REQUESTED_MEMBER_NOT_IN_CIRCLE` → **404** | ✅ |
| 429 `SH-42901` RATE_LIMIT | rate limit | code exists; **no limiter throws it** | ❌ not reachable |
| 500 `SH-50000` UNKNOWN | unexpected | generic → 500 | ✅ |
| 502 `SH-50302` DOWNSTREAM | downstream failed | `AdapterException` → 502 `SH-50302` | ✅ |
| 504 `SH-50401` DOWNSTREAM | timeout | adapter detects timeout (transport + HTTP 504/408) → **504** | ✅ |

**Error shape** now matches the flat v1.2 envelope (`responseCode/responseMessage/statusCode/traceId/errors[{code,message,field}]`). **But `swagger(4)` itself still documents the old `{data,…,statusCode}` wrapper** — so the *document* is now the thing out of sync with the code. Update `swagger(4)` to the flat shape (the repo's v1.2 swagger already is).

Residual error gaps: **401 envelope** (E-B), **429 enforcement**, and **circuit-open → `CIRCUIT_IN_OPEN_STATE`** has no handler (moot until resilience is wired).

---

## 5. How to enhance the code (prioritised)

### 🔴 P0 — Security
- **E-A `/history` authorization (BOLA/IDOR).** Still unverified: `fetchHistory` gets no caller, and `HistoryService` never checks circle membership. Any authenticated consumer can read any family's history by changing `familyId`.
  *Fix:* pass caller MSISDN from `ivUser` into `HistoryRequest`; in `HistoryService` resolve the circle via `SafetyCircleProfileService` and `CALLER_NOT_IN_CIRCLE` (403) if absent — mirror `/home`. Then **re-derive the caller's role from the token** and apply the who-sees-what matrix (fraud/low-battery = responder-only) instead of rejecting `role`.
- **E-B 401 envelope.** `AppErrorCode.AUTH_TOKEN_INVALID` exists but nothing emits it. Add a `RestAuthenticationEntryPoint` (writes the canonical `SH-40101` body) and wire it in `SpringSecurityConfig` via `httpBasic(h -> h.authenticationEntryPoint(entryPoint))` + `exceptionHandling(...)`. (I shipped this class in the `patches/` set — it was not carried into cf8a318.)
- **E-C Secrets + hashing.** Move `security.basic` creds to Consul/vault; raise `BCrypt(4)` → ≥10; mask MSISDN in `SafetyHubAuditLoggingEvent` (full request/response is serialised today) and in `log.info(... id=...)`.

### 🟠 P0 — Resilience (config exists, not applied)
- Annotate the connector (or adapter) methods with `@CircuitBreaker(name=…, fallbackMethod=…)` + `@Retry(name=…)` using the `CircuitBreakerConstants`/`RetryConstant` names already in `bootstrap.yaml`. Reconcile the yaml instance names (`..._INSTANCE`) with the constants.
- Add `@ExceptionHandler(CallNotPermittedException.class)` → `CIRCUIT_IN_OPEN_STATE` (map to 503 or keep 502) so an open circuit returns the envelope, not a 500.

### 🟠 P1 — Finish the aggregate wiring
- **Member `activeAlert`:** `MemberMapper` already takes it; `MemberServiceImpl` passes `null`. Fetch active history for that MSISDN (reuse the Home alert logic) and pass it. One focused change.
- **Member check-ins:** wire `trigger/checkin/status/check` (add a `NetworkAdapter.checkinStatus` + connector method, map `ResponseCheckinStatusPojo` → `latestCheckIn`/`checkInHistory`). It's the only contract read whose downstream already exists but is unused.
- **UCM `displayName`:** add `displayName` to `MemberDetails`/`HistoryItem` and resolve names (relationship/title) from the UCM profile already fetched for `/home`, and a UCM titles batch for `/history`.
- **Downstream business-code check (F3):** `isUnsuccessful` only checks HTTP status. Treat a non-`"0"` `responseCode` on `NetworkFamilyResponse`/`NetworkMembersResponse`/`NetworkHistoryResponse` as a downstream failure (or surface it). `/home` & `/member` are partly shielded by `familyId` cross-checks; `/history` is not.

### 🟡 P1 — Correctness / consistency found in cf8a318
- **Config read duplicated:** both `HomeServiceImpl.fetchHistory` and `HomeMapperImpl.activeAlerts` read `historyProperties.getActiveStatuses()`, and `HomeServiceImpl` throws `IllegalStateException` (→ 500) when it's empty while the mapper would just yield zero alerts. Centralise the active-status filter in one place (mapper), drop the service-side `IllegalStateException`, or make it a config-validation at startup.
- **Silent soft-fail masking:** `HomeServiceImpl.fetchHistory` catches `AdapterException` (incl. the family-mismatch it raises in `validateHistoryFamily`) and returns empty — a real data mismatch becomes "no alerts" with only a `warn`. Add a metric/counter so degraded Home renders are observable.
- **`activeAlertsCount` semantics:** currently counts *active history events*, not distinct alerts/members. Confirm against the badge's intended meaning; if it's "members needing attention", count distinct `targetMsisdn`.

### 🟡 P2 — Contract & platform
- **Update `swagger(4)`** to the flat v1.2 envelope so the published contract matches the code (the repo's `befe-layer1-swagger.json` is already v1.2 — point the App team at it).
- **Decide `/member` URI:** `/members/{membershipId}` (contract) vs `/member?memberId=` (code). The Confluence §7 note assumes the path form and `membershipId→{familyId,msisdn}` resolution.
- **429 limiter:** add a per-MSISDN limiter (bucket4j or gateway) that throws `RATE_LIMITED`; the mapping is already in place.
- **`deviceDetail` richness:** if the member page needs phoneOff/reachable/lockState/simStatus/checkinWorking/sosWorking/location, model the full `DeviceDetail` (device/status/fetch already returns a property list the mapper can widen).

### ⚪ Quality / DX
- **DRY the success envelope:** the `{…, "0", "SUCCESS", traceId}` tail is hand-built in `HomeMapperImpl`, `MemberServiceImpl`, `HistoryServiceImpl`. A small `ResponseEnvelope.success(traceId)` helper (or a shared interface + static factory) removes the repetition and the risk of drift.
- **Remove dead code:** `ConnectorRequest<T>` and `HistoryProperties.circleHistoryRoles` are unused.
- **Tests to add:** controller-level 401 (once wired), 403 (not-in-circle), 404 (not-found), 504 (timeout), circuit-open, rate-limit; a `SocketTimeoutException` cause in `NetworkAdapterTest` asserting `DOWNSTREAM_TIMEOUT`.

---

## 6. Scorecard

| Theme | State |
|---|---|
| Envelope unified | ✅ done (update swagger(4) doc) |
| Error status + `SH` codes | ✅ done except **401 wiring** + **429 enforcement** |
| Alerts on Home | ✅ done |
| `/history` authorization | 🔴 **still open — top priority** |
| Resilience4j applied | 🟠 config present, **not wired** |
| Member check-in / services / deviceDetail / displayName | 🟡 pending (checkin downstream exists) |
| Whalebone deviceSafety/parental | ⛔ no downstream yet |

*Net: the two requested changes landed cleanly and Home alerts are a bonus. The highest-value next steps are **`/history` auth + role scoping** and **turning on the resilience config that's already written**, then finishing the member-page wiring (check-in status + the already-plumbed `activeAlert`).*
