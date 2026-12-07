# tools

## `merge-befe-swagger.py`

Generates `befe-swagger.json` — the unified BEFE (Guardian) spec, all 13 operations — from the three
editable source specs:

| Source | Version | Ops |
|---|---|---|
| `befe-layer1-swagger.json` | 1.3 | 3 |
| `befe-layer2-swagger.json` | 1.4 | 4 |
| `befe-layer3-swagger.json` | 2.0 | 6 |

```bash
cd docs/family-safety && python3 -I tools/merge-befe-swagger.py
```

**Edit the layer specs, never `befe-swagger.json`** — it is overwritten on every run.

The merge is not a concatenation. Three definition names meant different things in different layers
and are reconciled explicitly:

| Name | Treatment |
|---|---|
| `ApiError` | **collapsed** — identical shape in all three; richest docs kept, `required` dropped so every layer's payloads validate |
| `ErrorResponse` | **collapsed** across Layer-2/3 — same wrapped shape; Layer-1's FLAT one is renamed `FlatErrorResponse` |
| `MemberProtection` | **kept apart** — Layer-1's per-member block becomes `MemberProtectionDetail`; Layer-3's full member record keeps the name |

`$ref`s are rewritten inside the renamed layer's subtree only, so a rename cannot reach across layers.
The script asserts on any surviving path or definition collision rather than silently overwriting, and
reports unresolved and orphaned `$ref`s at the end — treat non-empty output there as a failure.
