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

## History

`merge-befe-swagger.py` (removed) merged all three layer specs into one 13-operation file. The BEFE
swagger is scoped to the protection domain instead; Layer-1 and Layer-2 stay in their own specs.
`befe-layer3-swagger.json` was retired at the same time — it was byte-equivalent to `befe-swagger.json`
and two copies of one contract drift. Both are in git history.
