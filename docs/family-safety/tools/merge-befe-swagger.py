import json, copy, re

BASE = "/home/user/lazzy/docs/family-safety/"
OUT  = BASE + "befe-swagger.json"
L = {n: json.load(open(BASE + "befe-layer%s-swagger.json" % n)) for n in "123"}

# ---- renames: a name that means two different things must not be collapsed ----
RENAME = {
    "1": {"ErrorResponse": "FlatErrorResponse",      # L1 is the FLAT envelope, genuinely different
          "MemberProtection": "MemberProtectionDetail"},  # L1 = per-member block; L3 = full member record
}

def rewrite_refs(node, rmap):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str) and v.startswith("#/definitions/"):
                nm = v.split("/")[-1]
                out[k] = "#/definitions/" + rmap.get(nm, nm)
            else:
                out[k] = rewrite_refs(v, rmap)
        return out
    if isinstance(node, list):
        return [rewrite_refs(x, rmap) for x in node]
    return node

# canonical ApiError: same shape everywhere, so keep the richest docs and drop
# `required` so every layer's payloads still validate against it.
CANON_API_ERROR = copy.deepcopy(L["1"]["definitions"]["ApiError"])
CANON_API_ERROR.pop("required", None)
# L2 and L3 ErrorResponse are the same wrapped shape; only the docs and `required` differ.
# Keep L2's (richer) and its `required`, which is the stricter of the two and holds for both.
CANON_ERROR_RESPONSE = copy.deepcopy(L["2"]["definitions"]["ErrorResponse"])
CANON_ERROR_RESPONSE["description"] = (
    "Standard WRAPPED error envelope, used by Layer-2 and Layer-3. `data` is null and `errors[]` "
    "carries the detail. Layer-1 uses `FlatErrorResponse` instead - see the top-level description.")

CANON_API_ERROR["description"] = (
    "One error detail. Identical in shape across all three layers. `code` is a stable SH-namespaced "
    "id independent of the HTTP status and message - use it for client handling, logs and support "
    "correlation, never the message text.")

LAYER_TAG = {"1": "Layer-1", "2": "Layer-2", "3": "Layer-3"}
OPID = {
    ("1", "/home", "get"): "getHome",
    ("1", "/members/{membershipId}", "get"): "getMemberDetail",
    ("1", "/history", "get"): "getHistory",
    ("2", "/checkins", "get"): "getCheckins",
    ("2", "/checkins", "post"): "updateCheckin",
    ("2", "/sos", "get"): "getSos",
    ("2", "/sos", "post"): "updateSos",
}

DESC = """The complete **BEFE (Guardian) app-facing API surface** for Airtel Family Safety - all three
layers in one specification. **13 operations.**

    App  ->  BEFE (Guardian)  ->  Channel BE  ->  FSC v2.0 | Whalebone | UCM | Network LBS

| Layer | Ops | Owns | Downstream |
|---|---|---|---|
| **Layer-1** - aggregate reads | 3 | Home, member detail, history | FSC v2.0, UCM, Whalebone (protection roll-up) |
| **Layer-2** - Check-in & SOS | 4 | Merged GET + unified action POST per journey | FSC v2.0, Network LBS |
| **Layer-3** - Protection | 6 | Device Safety, Parental Control, Ad Blocking | Whalebone Device Management + Events/Content |

## Read this before you generate a client: there are TWO response envelopes

This is a real difference in the live contracts, not a merge artefact. It is called out here because a
generated client that assumes one envelope will break on the other half of the surface.

**Layer-1 - FLAT.** No `data` wrapper. Fields sit at the top level beside the envelope keys:

    { "responseCode": "SH-200", "responseMessage": "Success", "traceId": "...", "members": [ ... ] }

Errors use `FlatErrorResponse` (`responseCode` / `responseMessage`).

**Layer-2 and Layer-3 - WRAPPED.**

    { "data": { ... }, "traceId": "...", "status": "SUCCESS", "message": "...",
      "errors": null, "statusCode": 200 }

Errors use `ErrorResponse`. `status` is `SUCCESS`, `FAILURE`, or - Layer-3 only - `PARTIAL`, for a
multi-section write where some sections applied and others did not.

Unifying the two was considered and rejected: Layer-1 is already live against shipped app builds, so
changing its envelope is a breaking change to earn consistency on paper. The split is documented
instead. If a future major version unifies them, it is Layer-1 that moves.

## Two definitions carry a layer suffix, deliberately

`ErrorResponse` and `MemberProtection` each meant **two different things** in the source specs. They
are not collapsed, because collapsing them would silently corrupt one layer's contract:

| Merged name | Source | What it is |
|---|---|---|
| `FlatErrorResponse` | Layer-1 | the FLAT error envelope |
| `ErrorResponse` | Layer-2 / Layer-3 | the wrapped error envelope |
| `MemberProtectionDetail` | Layer-1 | the protection block on `GET /members/{id}` |
| `MemberProtection` | Layer-3 | a full member record on `GET /protection` |

`ApiError` was identical in shape in all three and **is** collapsed to one definition.

## Error codes

`SH-` namespaced and stable across layers: `SH-40001` validation, `SH-40002` `include` needs
`membershipId`, `SH-40101` auth, `SH-40301` not allowed to manage this member, `SH-40401` not found,
`SH-40402` member not provisioned at Whalebone, `SH-40901`/`SH-40902`/`SH-40903` conflicts,
`SH-41201` consent not accepted, `SH-42901` rate limit, `SH-50000` unexpected, `SH-50100` downstream
not released yet, `SH-50303` Whalebone failed, `SH-50401` downstream timeout.

## Source specifications

`befe-layer1-swagger.json` v1.3 · `befe-layer2-swagger.json` v1.4 · `befe-layer3-swagger.json` v2.0.
Those remain the editable sources; this file is generated from them and is the one to hand to the app
team and to codegen.
"""

merged = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) API", "version": "1.0", "description": DESC},
    "host": "guardian.airtel.com",
    "basePath": "/befe/fsc/v1",
    "schemes": ["https"],
    "consumes": ["application/json"],
    "produces": ["application/json"],
    "tags": [], "paths": {}, "definitions": {},
    "securityDefinitions": {"bearerAuth": {
        "type": "apiKey", "name": "Authorization", "in": "header", "description": "Bearer <token>"}},
    "security": [{"bearerAuth": []}],
}

seen_tags = []
for n in "123":
    src = L[n]
    rmap = RENAME.get(n, {})

    for t in src.get("tags", []):
        name = "%s - %s" % (LAYER_TAG[n], t["name"])
        if name not in seen_tags:
            seen_tags.append(name)
            merged["tags"].append({"name": name, "description": t.get("description", "")})

    for path, ops in src["paths"].items():
        assert path not in merged["paths"], "path collision: " + path
        newops = {}
        for m, op in ops.items():
            op = rewrite_refs(copy.deepcopy(op), rmap)
            op["tags"] = ["%s - %s" % (LAYER_TAG[n], t) for t in op.get("tags", ["API"])]
            if not op.get("operationId"):
                op["operationId"] = OPID.get((n, path, m), "")
            if not op["operationId"]:
                op.pop("operationId")
            env = "FLAT envelope (no `data` wrapper)" if n == "1" else "WRAPPED envelope `{data, traceId, status, message, errors, statusCode}`"
            op["description"] = (op.get("description", "").rstrip()
                                 + "\n\n---\n**%s** - %s." % (LAYER_TAG[n], env))
            newops[m] = op
        merged["paths"][path] = newops

    for name, d in src["definitions"].items():
        final = rmap.get(name, name)
        d = rewrite_refs(copy.deepcopy(d), rmap)
        if final == "ApiError":
            merged["definitions"]["ApiError"] = CANON_API_ERROR
            continue
        if final == "ErrorResponse":
            merged["definitions"]["ErrorResponse"] = CANON_ERROR_RESPONSE
            continue
        assert final not in merged["definitions"], "definition collision survived: " + final
        d.setdefault("title", final)
        merged["definitions"][final] = d

json.dump(merged, open(OUT, "w"), indent=2, ensure_ascii=False)

ops = sum(len(v) for v in merged["paths"].values())
txt = open(OUT).read()
refs = set(re.findall(r'"#/definitions/([A-Za-z]+)"', txt))
missing = refs - set(merged["definitions"])
unused = set(merged["definitions"]) - refs
print("paths: %d  ops: %d  defs: %d  tags: %d"
      % (len(merged["paths"]), ops, len(merged["definitions"]), len(merged["tags"])))
print("unresolved refs:", missing or "none")
print("defs referenced by nothing (top-level response schemas are expected here):",
      ", ".join(sorted(unused)) or "none")
