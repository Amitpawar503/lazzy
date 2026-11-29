# Safety-Hub — Code & Architecture Analysis (Safety-Circle APIs)

**Branch:** `MYAIR-123570-Safety-Circle-APIs` · **Commit:** `c129520` · **Date:** 29 Nov 2026
**Scope:** full `safety-hub` service — the Family Safety orchestrator (BEFE/Guardian), channel context `/safety/hub`.
**Basis:** git HEAD code extract (no working-tree changes). This supersedes the earlier two-branch analysis; the Network and UCM branches are now merged into one compiling codebase.

---

## 1. What changed since the last analysis

The previous extract was two diverging branches that would not cleanly merge. This one is **one integrated service** and most of the earlier 🔴/🟠 items are resolved:

| Earlier finding | Status now |
|---|---|
| Network & UCM branches diverge; won't compile together | ✅ **Merged** — single `AppErrorCode`, one `GlobalExceptionHandler`, one context-path `/safety/hub` |
| Stale `member/get` endpoint | ✅ Replaced by `NETWORK_GET_MEMBER` (+ family/device/history) |
| Network side has zero tests | ✅ **Fixed** — adapter, connector, service, mapper, audit, consul-bootstrap tests present |
| Context-path mismatch (`/fsc` vs `/cx/network`) | ✅ Single `/safety/hub` + rest-connect URLs from Consul |
| No resilience scaffolding | 🟠 Config now exists **but is not wired** (see F2) |
| Envelope `responseCode`/`responseMessage`/`transactionId` | ✅ Now **flat** `responseCode`/`responseMessage`/`traceId` — matches BEFE Layer-1 swagger v1.2 |

New since then: an explicit **adapter layer** on top of the connector layer, three aggregate reads (`/home`, `/member`, `/history`) wired end-to-end, Resilience4j + OpenTelemetry/Jaeger config, and stub controllers for the not-yet-built domains.

---

## 2. Architecture

```mermaid
flowchart LR
    APP[Thanks App / Channel] -->|GET /family-safety/home,/member,/history| C[FamilySafetyController]
    C --> HS[HomeService]
    C --> MS[MemberService]
    C --> HIS[HistoryService]
    C --> PS[SafetyCircleProfileService]
    HS --> PS
    MS --> PS
    HS --> HM[HomeMapper]
    MS --> MM[MemberMapper]
    PS --> SM[SafetyCircleProfileMapper ACL]
    HS --> NA[NetworkAdapter]
    MS --> NA
    HIS --> NA
    PS --> UA[UcmAdapter]
    NA --> NC[NetworkConnector] --> HC[(rest-connect HttpServiceClient)]
    UA --> UC[UcmConnector] --> HC
    HC --> NET[(Network FSC)]
    HC --> UCM[(UCM /profile/safetycircle)]
    C -.audit/trace.-> OBS[Micrometer + channels-logger + OTLP/Jaeger]
    C -.errors.-> GEH[GlobalExceptionHandler]
```

**Layering:** `controller → service → adapter(port) → connector(port) → HttpServiceClient`, with mappers as an anti-corruption layer and DTOs isolated in `pojo/vos`. The **adapter** owns request validation + response unwrapping (`requireResponse`, HTTP-status check, typed `AdapterException`); the **connector** owns the actual REST call and `@Audit`. Clean separation, consistent across UCM and Network.

**Aggregate flows**
- **`/home`** → UCM profile → *verify caller ∈ circle* → Network `getFamily` (familyId cross-check) → Network `fetchDeviceStatus` family-wide (familyId cross-check) → `HomeMapper` fans device signals to each member by MSISDN.
- **`/member`** → UCM profile → *verify caller ∈ circle* → resolve target by `memberId` → Network `getMember` (msisdn + familyId match) → `fetchDeviceStatus` for that MSISDN → `MemberMapper`.
- **`/history`** → validation → Network `fetchHistory` → scope filter by configured statuses. **No caller/membership check** (see F1).

---

## 3. Strengths

- **Clean hexagonal design** — ports + adapters, ACL mapper (UCM TMF party model → channel VO), facade services. SOLID/DIP throughout; tiny interfaces.
- **Immutability** — records everywhere; Java 21 `getFirst()`, enhanced enums with `@JsonValue`/`@JsonCreator`.
- **Flat envelope now matches the App↔BEFE contract** (`responseCode`/`responseMessage`/`traceId`).
- **Defensive cross-checks** — `/home` and `/member` reject downstream responses whose `familyId` doesn't match the request, which also catches most malformed/degraded downstream payloads.
- **Observability** — `TraceSupport` (Micrometer span → MDC → generated id), W3C/B3 + Jaeger propagation, OTLP, channels-logger `@Audit` on controller **and** connector.
- **Test coverage is materially better** — Network adapter/connector, all three services, mapper, audit enricher, device-status enum, and a real Consul-bootstrap integration test. The controller `@WebMvcTest` asserts the flat shape (`$.data` doesn't exist, `$.traceId` present).

---

## 4. Findings (prioritised)

### 🔴 F1 — `/history` has no caller / circle-membership authorization (BOLA/IDOR)
`FamilySafetyController.fetchHistory` reads `IV_USER` for header validation but **passes only `familyId` (and filters) to the service** — never the caller identity:
```java
historyService.fetchHistory(new HistoryRequest(familyId, msisdn, eventType, fromDate, toDate, scope, role));
```
`HistoryServiceImpl` then validates inputs and calls the network, but **never verifies the caller belongs to the circle** (the code comment says so explicitly). `/home` and `/member` both do `callerIsMember` checks; `/history` does not. **Impact:** any authenticated consumer can read any family's alert/activity history by guessing/altering `familyId`. **Fix:** pass the caller MSISDN into `HistoryService` and enforce the same circle-membership check as `/home` (via `SafetyCircleProfileService`) before hitting the network.

### 🔴 F2 — Resilience4j is configured but not applied
`bootstrap.yaml` defines retry + circuit-breaker instances, and `CircuitBreakerConstants` / `RetryConstant` name them, but **no `@CircuitBreaker` or `@Retry` annotation exists on any adapter or connector method** in the extract. So:
- The retry/circuit config is dead — no resilience actually wraps UCM/Network calls.
- `AppErrorCode.CIRCUIT_IN_OPEN_STATE` is defined but there's **no handler** for `CallNotPermittedException` in `GlobalExceptionHandler`, so even if a breaker were wired, an open circuit would fall through to the generic 500 rather than a mapped error.

**Fix:** annotate the connector (or adapter) methods with `@CircuitBreaker(name=…)` + `@Retry(name=…)` using the declared instance names, add a `fallback`, and map `CallNotPermittedException` → `CIRCUIT_IN_OPEN_STATE` (503) in the handler. Note the yaml has `..._INSTANCE` circuit-breaker names while `CircuitBreakerConstants` only declares `UCM_…_INSTANCE`; reconcile names when wiring.

### 🟠 F3 — HTTP-200 with a business `FAILURE` is treated as success
`ValidationUtil.isUnsuccessful` checks only the **HTTP status** (`<200 || ≥300`); `NetworkAdapterImpl.requireResponse` additionally checks only that the payload is non-null. The downstream business field (`responseCode`/`responseMessage` on `NetworkFamilyResponse`/`NetworkMembersResponse`/`NetworkHistoryResponse`) is **never validated**. `/home` and `/member` are partly shielded by their `familyId` cross-checks, but **`/history` is not** — a downstream `responseCode="FAILED"` with HTTP 200 is passed straight through to the caller as data. **Fix:** in the adapter, treat a non-success business `responseCode` as a downstream failure (or explicitly surface it), consistently for all four calls.

### 🟠 F4 — Committed placeholder credentials + weak hashing
`SpringSecurityProp` and `bootstrap.yaml` ship identical hard-coded placeholder basic-auth credentials, and `BCryptPasswordEncoder(4)` uses a very low work factor. `UcmProperties.xUserId` is a dummy and Network calls carry no visible credentials. **Fix:** move basic-auth creds to vault/Consul secrets (not source), raise BCrypt strength (≥10), and confirm real downstream auth (mTLS/OAuth/API-key via rest-connect) before go-live.

### 🟠 F5 — PII in audit/logs is unmasked
`SafetyHubAuditLoggingEvent` serialises full request args and responses (MSISDNs, profile) to the audit sink with no masking; `fetchSafetyCircleProfile` logs `id` (which may be an MSISDN). **Fix:** mask MSISDN and redact payloads in the audit enricher and in info logs.

### 🟡 F6 — Error shape is inconsistent for missing query params
`GlobalExceptionHandler` overrides `handleMethodArgumentNotValid` and handles `MissingRequestHeaderException`, but **not** `MissingServletRequestParameterException`. A missing required `@RequestParam` (e.g. `familyId`) therefore returns Spring's default `ProblemDetail`, not the `{errors[], traceId}` envelope every other error uses. **Fix:** add a handler (or override `handleMissingServletRequestParameter`) that emits the standard envelope.

### 🟡 F7 — Envelope drift vs the BEFE swagger
Two mismatches between the code DTOs and the App↔BEFE swagger (v1.2) we maintain:
1. **`checkInHistory`** — removed from the swagger (per product decision) but `MemberResponse` still carries `List<CheckInDetails> checkInHistory` (returned null). Drop it from the record to match, or re-add to the swagger.
2. **`transactionId`** — `HistoryResponse` exposes a downstream `transactionId` in addition to `traceId`; `HomeResponse`/`MemberResponse` and the swagger do not. Remove it (or standardise) so history doesn't leak the downstream id.
Also: the swagger's `HistoryItem` has `displayName` (UCM title enrichment), but the code's `HistoryItem` has no such field and no UCM enrichment on `/history` — align the contract with reality.

### 🟡 F8 — `history.role` always 400; caller role never verified
`HistoryServiceImpl` throws `HISTORY_ROLE_UNSUPPORTED` whenever `role` is present, and the "never trust a client-supplied role" comment is correct — but the param is still exposed on the controller and in the swagger. Until role-scoping lands, document that clients must not send `role`, or drop the param from the surface.

### ⚪ F9 — Minor / cleanup
- **Dead code:** `ConnectorRequest<T>` record is unused; `HistoryProperties.circleHistoryRoles` is unused; `NetworkMember` vs `NetworkFamilyMember` overlap (different sources — acceptable, but document).
- **`HomeMapperImpl`** resolves `currentMember` with a bare `.orElseThrow()` → `NoSuchElementException` → generic 500 if the caller somehow isn't in the mapped list; throw a domain `ServiceException` instead.
- **`NetworkAdapterImpl.fetchDeviceStatus`** validation (`if (isBlank(familyId) && isBlank(msisdn)) requireNonBlank(familyId, …)`) is convoluted; simplify to "require at least one identifier".
- **No pagination** on `/history` or member lists — fine for now; revisit at scale.
- `activeAlertsCount`, `latestCheckInSummary`, `activeAlert`, `featuresBrokenHint`, `services`, `latestCheckIn`, `deviceSafety`, `parentalControl` are intentionally null (source-pending) — matches the swagger's pending markers.

---

## 5. Quick wins (in order)

1. **Enforce circle membership on `/history`** (F1) — pass caller MSISDN, reuse the `/home` check.
2. **Wire Resilience4j** (F2) — annotate connector methods, add fallback, map open-circuit → `CIRCUIT_IN_OPEN_STATE`.
3. **Check downstream `responseCode`** in the adapter (F3) — stop treating 200+FAILURE as success.
4. **Secrets + BCrypt strength** (F4) and **MSISDN masking** (F5).
5. **Missing-param handler** (F6) + **reconcile `checkInHistory`/`transactionId`/`displayName`** with the swagger (F7).

---

*Analysis of the `MYAIR-123570-Safety-Circle-APIs` extract. Net: a clean, well-tested, properly merged hexagonal service whose contract now matches the BEFE Layer-1 swagger. The two must-fix items before go-live are the **`/history` authorization gap** and the **unwired resilience config**; the rest are hardening (downstream business-code checks, secrets, PII masking) and small swagger/DTO reconciliations.*
