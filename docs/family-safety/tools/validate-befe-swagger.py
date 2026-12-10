"""Validate befe-swagger.json: structure, refs, example conformance, and the documented behaviour
of the write bodies. Run after every generator change.

    cd docs/family-safety && python3 -I tools/validate-befe-swagger.py

Exit code 0 = clean. Anything else means the spec and its documentation disagree.
"""
import json, os, sys
from jsonschema import Draft4Validator

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = json.load(open(os.path.join(os.path.dirname(HERE), "befe-swagger.json")))
fail = 0


def relax(node):
    """x-nullable:true -> the type also accepts null, which is what an x-nullable-aware client enforces."""
    if isinstance(node, dict):
        out = {k: relax(v) for k, v in node.items()}
        if out.pop("x-nullable", False) and isinstance(out.get("type"), str):
            out["type"] = [out["type"], "null"]
            if "enum" in out and None not in out["enum"]:
                out["enum"] = out["enum"] + [None]
            out.pop("pattern", None)
            out.pop("format", None)
        return out
    if isinstance(node, list):
        return [relax(v) for v in node]
    return node


BASE = {"definitions": relax(SPEC["definitions"])}


def check(ref, instance):
    sch = dict(BASE)
    sch["$ref"] = "#/definitions/" + ref
    errs = sorted(Draft4Validator(sch).iter_errors(instance), key=lambda e: list(e.path))
    if not errs:
        return None
    e = errs[0]
    return "%s: %s" % ("/".join(map(str, e.path)) or "(root)", e.message[:160])


print("1. structure")
for path, ops in SPEC["paths"].items():
    for m, op in ops.items():
        if "200" not in op["responses"]:
            print("   FAIL no 200:", m, path); fail += 1
        if not op.get("operationId"):
            print("   FAIL no operationId:", m, path); fail += 1
        for pr in op.get("parameters", []):
            if pr["in"] != "body" and "type" not in pr:
                print("   FAIL untyped param:", m, path, pr["name"]); fail += 1
print("   %d paths, %d operations" % (len(SPEC["paths"]), sum(len(v) for v in SPEC["paths"].values())))

print("2. $refs")
import re
refs = set(re.findall(r'"#/definitions/(\w+)"', json.dumps(SPEC)))
missing = refs - set(SPEC["definitions"])
orphan = set(SPEC["definitions"]) - refs
if missing:
    print("   FAIL unresolved:", sorted(missing)); fail += 1
if orphan:
    print("   FAIL orphaned:", sorted(orphan)); fail += 1
print("   %d definitions, all reachable and resolving" % len(SPEC["definitions"]))

print("3. feature enum is consistent across params, request and response")
schema_feats = set(SPEC["definitions"]["FeatureSettings"]["properties"]["feature"]["enum"])
req_feats = set(SPEC["definitions"]["FeatureSettingsWrite"]["properties"]["featureName"]["enum"])
param_feats = []
for path in ("/v1/protection/member-status", "/v1/protection/blocked-activity"):
    for p in SPEC["paths"][path]["get"]["parameters"]:
        if p["name"] == "feature":
            param_feats.append(set(p["enum"]))
if req_feats != schema_feats:
    print("   FAIL request feature enum != response feature enum"); fail += 1
for pf in param_feats:
    if pf != schema_feats:
        print("   FAIL a feature query enum != response feature enum"); fail += 1
print("   feature enum (%d values) consistent in %d places" % (len(schema_feats), 2 + len(param_feats)))

print("4. response examples conform")
n = 0
for path, ops in SPEC["paths"].items():
    for m, op in ops.items():
        for code, resp in op["responses"].items():
            ref = (resp.get("schema") or {}).get("$ref", "").split("/")[-1]
            if not ref:
                continue
            for name, ex in (resp.get("examples") or {}).items():
                msg = check(ref, ex)
                n += 1
                if msg:
                    print("   FAIL %s %s %s | %s -> %s" % (m.upper(), path, code, ref, msg)); fail += 1
print("   %d examples checked" % n)

print("5. write bodies behave as documented")
def MSR(members, familyId="FAM1024"):
    return {"familyId": familyId, "members": members}

CASES = [
    ("MemberSettingsRequest",
     MSR([{"memberId": "M1", "features": [{"featureName": "DEVICE_SAFETY", "enabled": True}]}]),
     True, "valid feature toggle"),
    ("MemberSettingsRequest",
     MSR([{"memberId": "M1", "features": [{"featureName": "PARENTAL_CONTROL",
           "settings": [{"key": "social-media", "isEnabled": True}]}]}]),
     True, "valid generic settings change"),
    ("MemberSettingsRequest",
     MSR([{"memberId": "M1", "features": [{"featureName": "PARENTAL_CONTROL",
           "settings": [{"key": "blocked-apps", "isEnabled": ["tiktok", "instagram"]}]}]}]),
     True, "a list value (apps) is accepted - isEnabled is generic"),
    ("MemberSettingsRequest",
     MSR([{"memberId": "M1", "features": [{"featureName": "PARENTAL_CONTROL", "settings": [{"key": "schedule",
           "isEnabled": [{"category": "games-and-streaming", "days": ["MON"], "startTime": "20:00",
                          "endTime": "23:00"}]}]}]}]),
     True, "a schedule window value is accepted"),
    ("MemberSettingsRequest",
     MSR([{"memberId": "M1", "features": [{"featureName": "DEVICE_SAFETY"}]}], familyId=None),
     False, "no familyId is rejected"),
    ("MemberSettingsRequest", {"familyId": "FAM1024"}, False, "no members is rejected"),
    ("MemberSettingsRequest", MSR([]), False, "empty members is rejected"),
    ("MemberSettingsRequest", MSR([{"features": [{"featureName": "DEVICE_SAFETY"}]}]),
     False, "a member with no memberId is rejected"),
    ("MemberSettingsRequest", MSR([{"memberId": "M1", "features": []}]),
     False, "a member with no features is rejected"),
    ("MemberSettingsRequest", MSR([{"memberId": "M1", "features": [{"enabled": True}]}]),
     False, "a feature with no featureName is rejected"),
    ("MemberSettingsRequest", MSR([{"memberId": "M1", "features": [{"featureName": "FACE_ID"}]}]),
     False, "an unknown feature is rejected"),
    ("MemberSettingsRequest", MSR([{"memberId": "M1", "features": [{"featureName": "DEVICE_SAFETY"}],
                                    "extra": 1}]),
     False, "a typo'd field is rejected, not ignored"),
    ("MemberSettingsRequest", MSR([{"memberId": "M1", "features": [{"featureName": "DEVICE_SAFETY",
                                    "settings": [{"key": "malware"}]}]}]),
     False, "a setting with no isEnabled is rejected"),
    ("ListsWriteRequest", {"familyId": "FAM1024", "allow": [{"domain": "a.org", "listed": False}],
                           "deny": [{"domain": "a.org", "listed": True}]},
     True, "moving a domain between lists in ONE call is accepted"),
    ("ListsWriteRequest", {"allow": [{"domain": "a.org", "listed": True}]},
     False, "a lists body with no familyId is rejected"),
    ("ListsWriteRequest", {"action": "ADD", "list": "DENY", "domains": ["x.co"]},
     False, "a legacy lists body is rejected"),
    ("PairingRequest", {"memberId": "M1", "action": "PAIR"}, True, "valid pairing"),
    ("PairingRequest", {"memberId": "M1", "action": "LINK"}, False, "a bad action is rejected"),
    ("PairingRequest", {"memberId": "M1", "action": "PAIR", "requestConsent": True},
     False, "a stray flag is rejected"),
]
for ref, inst, want_valid, label in CASES:
    got_valid = check(ref, inst) is None
    if got_valid != want_valid:
        print("   FAIL (%s, expected %s): %s" % ("accepted" if got_valid else "rejected",
                                                 "accepted" if want_valid else "rejected", label))
        fail += 1
print("   %d behaviour cases checked" % len(CASES))

print()
print("CLEAN" if fail == 0 else "%d FAILURE(S)" % fail)
sys.exit(0 if fail == 0 else 1)
