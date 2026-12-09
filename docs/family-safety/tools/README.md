# tools

## `build-befe-swagger.py`

Generates **`befe-swagger.json`** — the BEFE (Guardian) Protection API: Device Safety, Parental
Control and Ad Blocking. **6 operations, 38 definitions.**

```bash
cd docs/family-safety && python3 -I tools/build-befe-swagger.py
```

The spec is **generated, not hand-edited** — edit this script and re-run, or the next run overwrites
your change. It prints `paths / ops / defs` and an unresolved-`$ref` check; treat anything other than
`unresolved refs: none` as a failure.

### Scope

| In scope | Out of scope — separate specs |
|---|---|
| Device Safety — dangerous websites, scam links | `befe-layer1-swagger.json` — Home, member detail, history |
| Parental Control — content filter, app blocking, schedule | `befe-layer2-swagger.json` — Check-in, SOS |
| Ad Blocking | |
| Family allow/deny lists, blocked activity, app pairing | |

Layer-1's `GET /home` and `GET /members/{membershipId}` also return a read-only protection roll-up, so
the Home and member screens need nothing from this spec. Every protection **write**, and every
protection **detail**, is here.

## `validate-befe-swagger.py`

```bash
cd docs/family-safety && python3 -I tools/validate-befe-swagger.py   # exit 0 = clean
```

Five checks. Run it after every generator change; a non-zero exit means the spec and its own
documentation disagree.

1. **Structure** — every operation has a `200`, an `operationId`, and typed non-body parameters.
2. **`$ref`s** — none unresolved, none orphaned.
3. **`include` integrity** — every `include` enum value maps to a real response field. This is the
   v1.0 defect that made the member settings screen need four round-trips, and it is the one most
   likely to come back from a hand-edit.
4. **Example conformance** — all 59 response examples validate against their own schemas, with
   `x-nullable` honoured the way a generated client honours it.
5. **Documented write behaviour** — 14 cases asserting what the bodies accept *and reject*: a missing
   `membershipIds`, a typo'd field, `{"categories":[{}]}`, a half-hour schedule time, the old v2.0
   lists body. Each one is a claim the contract makes, checked rather than asserted in prose.

### Design invariants the generator encodes

These are the reasons the script exists rather than a checked-in JSON blob — each is easy to break by
hand-editing and expensive to notice later.

- **Every `include` value maps to a real field.** `SERVICES`/`FILTER`/`APPS`/`SCHEDULE` resolve to
  `MemberProtection` properties and `LISTS` to `ProtectionData.lists`. v1.0 advertised four and
  implemented one; three enum values were accepted and silently ignored.
- **One error-code table.** `errors()` builds the standard `401/403/404/429/500/502/504` set for every
  operation, so a code cannot drift between endpoints.
- **One response envelope.** `api_wrap()` wraps every payload in
  `{data, traceId, status, message, errors, statusCode}` with `status` ∈ `SUCCESS|FAILURE|PARTIAL`.
- **Every `$ref` resolves.** Checked at the end of every run.
- **Nullability is derived, not hand-maintained.** Swagger 2.0 has no `nullable` keyword, so a field
  that is legitimately null in a normal response (`errors` on success, `data` on failure,
  `inactivityReason` when a feature is ACTIVE) would be typed `{"type":"string"}` and rejected by a
  strict generated client. The generator walks the response examples and marks every null field
  `x-nullable: true`, so an example and its schema cannot drift apart.

## History

`merge-befe-swagger.py` (removed) merged all three layer specs into one 13-operation file. The BEFE
swagger is scoped to the protection domain instead; Layer-1 and Layer-2 stay in their own specs.
`befe-layer3-swagger.json` was retired at the same time — it was byte-equivalent to `befe-swagger.json`
and two copies of one contract drift. Both are in git history.

---

## FSC v2.2 work (8 Dec 2026)

| Script | Does |
|---|---|
| `swagger_html.py` | The one Swagger-UI wrapper (pinned `swagger-ui-dist@5.17.14`) every spec page uses |
| `apply-fsc-v22.py` | Idempotent patcher: Layer-1 v1.3→v1.4, Layer-2 v1.4→v1.5. Asserts its assumptions, so a surprise in either spec fails the run instead of producing a quietly wrong contract |
| `build-befe-fraud-swagger.py` | Generates `befe-fraud-swagger.json` (derived — edit the script). **Fails if the fraud payloads drift from `fsc-swagger-v2.2.json`** |
| `validate-befe-specs.py` | All four BEFE specs + the cross-spec invariants |

```bash
cd docs/family-safety
python3 -I tools/apply-fsc-v22.py
python3 -I tools/build-befe-fraud-swagger.py
python3 -I tools/validate-befe-specs.py      # exit 0 = clean
python3 -I tools/validate-befe-swagger.py    # Protection write-body cases
```

### Why the enum maps live in `apply-fsc-v22.py`

`STRENGTH_MAP`, `REACH_MAP` and `SERVICE_MAP` are code, not config, because **each one loses information**: FSC's six signal-strength buckets collapse into the app's four, and two `unreachability` values have no source at all. Those losses should be reviewable in a diff, not buried in a service class.

### What `validate-befe-specs.py` checks that no single spec can

1. **One SH code, one meaning** — a code must not be HTTP 403 in one spec and 404 in another.
2. **No stale FSC field names** — FSC v2.2 de-pluralised every array field, and a renamed field does not throw, it returns `null`. A BEFE spec still naming `deviceStatusInfos` as its source fails the build. An occurrence written as `old -> new` is the changelog documenting the rename and is allowed.
3. **The Layer-1 → Fraud handoff survives** — `AlertSummary.alertType` must keep `FRAUD_SPAM`, with `alertId` beside it. That one field is the whole integration surface.
4. **No live-call field leaks into Layer-1** — `callTimerSeconds`, `callActive` and `otpCount` must never appear in the ETagged aggregate.
5. **The fraud BEFE is field-for-field with its downstream**, across all three schemas — `FraudAlert` must equal FSC's `SpamAlertInfo` exactly, in FSC's own field order with nothing added; `FraudActionRequest` must equal `RequestSpamAlertActionPojo` down to the required list and the `action` enum; and `FraudActionData` must equal `ResponseGenericPojo`. The generator asserts all three too; they are repeated in the validator so a hand-edit of the committed JSON is caught as well.
6. **The fraud BEFE is no wider than its downstream** — 2 operations against FSC's 2.

Check 5 is the one worth explaining. The fraud BEFE deliberately adds nothing to what FSC returns — a decision taken in v2.0 after an earlier cut had composed seven extra fields on top, an action log among them. Prose saying "field-for-field" rots the first time somebody adds a convenient field; an assertion against the downstream spec does not. The 15 write-body behaviour cases beside it prove the documented accept/reject behaviour, including that the pre-v2.0 batch shape no longer validates.

### Nullability

Swagger 2.0 has no `nullable`, so a field an example shows as `null` violates its own declared type and a strictly generated client rejects the real response. Layer-1 and Layer-2 carried that defect from v1.0 — every error example sends `data: null`, every success sends `errors: null`. All three generators now derive `x-nullable` from the examples rather than maintaining it by hand, so it cannot drift.

---

## Document build (`/tmp/fslib/build2.js`)

`node /tmp/fslib/build2.js file.md` → `.html` + `.pdf`, with mermaid diagrams rendered.

Three bugs were fixed in it on 8 Dec 2026, each of which produced **silently broken diagrams** in committed PDFs:

1. **markdown-it mangled the diagram source.** The `<div class="mermaid">` was injected *before* `md.render()`, so a blank line inside a diagram ended the HTML block, the rest got wrapped in `<p>`, and quotes became `&quot;`. The source is now substituted back after rendering, via a placeholder.
2. **mermaid 10 ships ESM.** The plain `<script src>` plus an inline `mermaid.initialize()` threw `mermaid is not defined`; diagrams only ever rendered through mermaid's own default auto-start, with the theme and `securityLevel` config silently ignored. It is now imported as a module and run explicitly. ES modules are CORS-blocked from `file://`, so the PDF renders from a throwaway localhost origin; the saved `.html` keeps the CDN URL so it works on a normal machine.
3. **Failures were swallowed.** The render wait was wrapped in `try {} catch(e){}`. A failure is now `exit 3`, and because mermaid draws a bomb graphic reading "Syntax error" instead of throwing, **a present `<svg>` is not proof** — the check also fails on that text.

Verify a document after building: `pdftotext x.pdf - | grep -c "sequenceDiagram\|flowchart \|stateDiagram-v2\|Syntax error"` must be `0`.

**Mermaid syntax that bites** (all three were live in this directory):
* `A-->>B-->>C: text` — sequence diagrams have no chained messages. Two lines.
* `;` in sequence message text — it is a statement separator, so the text ends there.
* `{}` `[]` `:` in a `stateDiagram-v2` transition label — all structural; the label ends early.
