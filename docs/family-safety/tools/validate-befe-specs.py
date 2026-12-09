#!/usr/bin/env python3
"""Validate every BEFE spec in this directory against itself.

    cd docs/family-safety && python3 -I tools/validate-befe-specs.py

Checks, per spec: Swagger 2.0 structure, $ref resolution, and that every
response example conforms to the schema it is declared against (with
x-nullable relaxed, the way an x-nullable-aware client enforces it).

Then checks the cross-spec invariants that no single spec can see:
  * one SH error code never means two different things
  * BEFE never reads an FSC array field under its pre-v2.2 plural name
  * the Layer-1 -> Fraud handoff field still exists

Exit 0 = clean. Companion to validate-befe-swagger.py, which additionally
checks the Protection write-body behaviour cases.
"""
import json
import os
import re
import sys

from jsonschema import Draft4Validator

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SPECS = ["befe-layer1-swagger.json", "befe-layer2-swagger.json",
         "befe-fraud-swagger.json", "befe-swagger.json"]
METHODS = ("get", "post", "put", "delete", "patch")
fail = 0


def relax(node):
    """x-nullable:true -> the type also accepts null."""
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


def load(name):
    return json.load(open(os.path.join(ROOT, name)))


loaded = {}
for name in SPECS:
    spec = load(name)
    loaded[name] = spec
    print("%s  v%s" % (name, spec["info"]["version"]))

    # 1. structure
    assert spec["swagger"] == "2.0"
    ops = [(p, m, o) for p, v in spec["paths"].items()
           for m, o in v.items() if m in METHODS]
    ids = [o.get("operationId") for _, _, o in ops]
    for p, m, o in ops:
        if not o.get("operationId"):
            print("   FAIL no operationId: %s %s" % (m.upper(), p)); fail += 1
        if "200" not in o["responses"]:
            print("   FAIL no 200: %s %s" % (m.upper(), p)); fail += 1
        for q in o.get("parameters", []):
            if q.get("in") != "body" and "type" not in q:
                print("   FAIL untyped param %s on %s %s" % (q["name"], m.upper(), p))
                fail += 1
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        print("   FAIL duplicate operationIds: %s" % sorted(dupes)); fail += 1
    print("   %d paths, %d operations" % (len(spec["paths"]), len(ops)))

    # 2. refs
    blob = json.dumps(spec)
    refs = set(re.findall(r'#/definitions/([A-Za-z0-9_]+)', blob))
    defs = set(spec.get("definitions", {}))
    if refs - defs:
        print("   FAIL unresolved refs: %s" % sorted(refs - defs)); fail += 1
    if defs - refs:
        print("   WARN unreferenced definitions: %s" % sorted(defs - refs))
    print("   %d definitions, all resolving" % len(defs))

    # 3. examples conform
    base = {"definitions": relax(spec["definitions"])}
    n = 0
    for p, m, o in ops:
        for code, resp in o["responses"].items():
            ex = resp.get("examples", {}).get("application/json")
            if ex is None or "schema" not in resp:
                continue
            ref = resp["schema"].get("$ref")
            if not ref:
                continue
            sch = dict(base, **{"$ref": ref})
            errs = sorted(Draft4Validator(sch).iter_errors(ex),
                          key=lambda e: list(e.path))
            n += 1
            if errs:
                e = errs[0]
                print("   FAIL example %s %s %s -> %s: %s"
                      % (m.upper(), p, code, "/".join(map(str, e.path)) or "(root)",
                         e.message[:140]))
                fail += 1
    print("   %d response examples checked" % n)

# --- fraud write body: accept what the docs promise, reject what they forbid ---
print("\nfraud write-body behaviour")
fraud = loaded["befe-fraud-swagger.json"]
fbase = {"definitions": relax(fraud["definitions"])}


def accepts(body):
    sch = dict(fbase, **{"$ref": "#/definitions/FraudActionRequest"})
    return not list(Draft4Validator(sch).iter_errors(body))


TS = "2026-12-09T04:45:40.626Z"
CASES = [
    # (should be accepted, body, what the contract says)
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001", "action": "WARN",
             "actionTimestamp": TS, "message": "hi", "additionalData": "x"},
     "the full downstream body"),
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001", "action": "WARN"},
     "only the three required fields"),
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001", "action": "MARK_SAFE"},
     "message is optional"),
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001", "action": "END_CALL"},
     "END_CALL is valid in the contract - it fails at runtime with 501/409, not in schema"),
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001", "action": "BLOCK_NUMBER"},
     "BLOCK_NUMBER likewise - no caller number is sent, the alertId carries it"),
    (True,  {"alertId": "A1", "responderMsisdn": "9810000001",
             "action": "NOTIFY_MEMBER"},
     "NOTIFY_MEMBER needs no text"),
    (False, {"responderMsisdn": "9810000001", "action": "WARN"},
     "the body must name its alert"),
    (False, {"alertId": "A1", "action": "WARN"},
     "responderMsisdn is required - it is what the log records and what 403 checks"),
    (False, {"alertId": "A1", "responderMsisdn": "9810000001"},
     "an action is required - there is no default"),
    (False, {"alertId": "A1", "responderMsisdn": "9810000001", "action": "SHOUT"},
     "unknown action"),
    (False, {"alertId": "A1", "responderMsisdn": "9810000001", "action": "WARN",
             "note": "x"},
     "unknown field is rejected, not ignored"),
    (False, {},
     "an empty body is a write that does nothing"),
    (False, {"alertId": "A1", "responderMsisdn": "9810000001", "action": "WARN",
             "message": "x" * 281},
     "warning text is bounded"),
    (False, {"alertId": "A1", "responderMsisdn": "9810000001", "action": "WARN",
             "actions": [{"alertId": "A2", "action": "WARN"}]},
     "the pre-v2.0 batch shape no longer validates"),
    (False, {"read": [{"alertId": "A1", "read": True}]},
     "read state is not part of this contract any more"),
]

bad = 0
for expected, body, why in CASES:
    got = accepts(body)
    if got != expected:
        print("   FAIL %s: expected %s, got %s -- %s"
              % (why, "accept" if expected else "reject",
                 "accept" if got else "reject", json.dumps(body)[:90]))
        bad += 1
print("   %d behaviour cases checked" % len(CASES))
fail += bad

# the BEFE write surface must not be wider than the downstream it fronts
fops = sum(len(v) for v in fraud["paths"].values())
print("   fraud operations: %d (FSC fronts 2: /fraud/alert/fetch, /fraud/alert/action)"
      % fops)
if fops != 2:
    print("   FAIL fraud BEFE has %d operations against 2 downstream" % fops)
    fail += 1

# the fraud payloads must stay field-for-field with the downstream they front.
# The generator asserts this too; it is repeated here so a hand-edit of the JSON
# is caught as well.
_fsc = json.load(open(os.path.join(ROOT, "fsc-swagger-v2.2.json"),
                      encoding="utf-8"))["definitions"]
_want = list(_fsc["SpamAlertInfo"]["properties"])
_got = list(fraud["definitions"]["FraudAlert"]["properties"])
print("   FraudAlert == SpamAlertInfo (%d fields, nothing added): %s"
      % (len(_want), "ok" if _got == _want else "DRIFTED"))
if _got != _want:
    print("      fsc  %s\n      befe %s" % (_want, _got))
    fail += 1
_wres = list(_fsc["ResponseGenericPojo"]["properties"])
_gres = list(fraud["definitions"]["FraudActionData"]["properties"])
print("   FraudActionData == ResponseGenericPojo (%d fields): %s"
      % (len(_wres), "ok" if _gres == _wres else "DRIFTED"))
if _gres != _wres:
    print("      fsc  %s\n      befe %s" % (_wres, _gres))
    fail += 1
_wreq = _fsc["RequestSpamAlertActionPojo"]
_greq = fraud["definitions"]["FraudActionRequest"]
same = (list(_greq["properties"]) == list(_wreq["properties"])
        and _greq["required"] == _wreq["required"]
        and _greq["properties"]["action"]["enum"] == _wreq["properties"]["action"]["enum"])
print("   FraudActionRequest == RequestSpamAlertActionPojo (%d fields, %d required): %s"
      % (len(_wreq["properties"]), len(_wreq["required"]), "ok" if same else "DRIFTED"))
if not same:
    fail += 1

# --- cross-spec invariants ---------------------------------------------------
print("\ncross-spec invariants")

# one error code, one meaning
meanings = {}
clashes = 0
for name, spec in loaded.items():
    for p, v in spec["paths"].items():
        for m, o in v.items():
            if m not in METHODS:
                continue
            for code, resp in o["responses"].items():
                ex = resp.get("examples", {}).get("application/json") or {}
                for e in (ex.get("errors") or []):
                    sh, http = e.get("code"), ex.get("statusCode")
                    if not sh:
                        continue
                    prev = meanings.setdefault(sh, (http, name))
                    if prev[0] != http:
                        print("   FAIL %s is HTTP %s in %s but %s in %s"
                              % (sh, prev[0], prev[1], http, name))
                        clashes += 1
print("   %d SH codes, %d HTTP-status clashes" % (len(meanings), clashes))
fail += clashes

# no BEFE spec may still name a pre-v2.2 FSC array field as its downstream source
STALE = ["familyMemberPojos", "memberPojos", "deviceStatusInfos",
         "responseCheckinDatas", "responseCheckinInfos", "responseSosDatas",
         "sosAcknowledgementDatas"]
stale_hits = 0
for name, spec in loaded.items():
    blob = json.dumps(spec)
    for f in STALE:
        # A stale name written as "oldName -> newName" is the changelog DOCUMENTING
        # the rename, which is the opposite of a stale reference. Only an occurrence
        # that is not part of such a mapping means the spec still reads the old field.
        live = re.sub(re.escape(f) + r"\s*(->|-&gt;)", "", blob)
        if f in live:
            print("   FAIL %s still references pre-v2.2 FSC field `%s`" % (name, f))
            stale_hits += 1
print("   %d stale FSC field names (pre-v2.2 plurals)" % stale_hits)
fail += stale_hits

# the Layer-1 -> Fraud handoff must survive
l1 = loaded["befe-layer1-swagger.json"]
alert = l1["definitions"]["AlertSummary"]["properties"]
ok = ("FRAUD_SPAM" in alert["alertType"]["enum"]) and ("alertId" in alert)
print("   Layer-1 -> Fraud handoff (AlertSummary.alertType FRAUD_SPAM + alertId): %s"
      % ("present" if ok else "MISSING"))
if not ok:
    fail += 1

# Layer-1 must not have grown a live-call field
live = {"callTimerSeconds", "callActive", "otpCount"}
leaked = live & set(json.dumps(l1).split('"'))
if leaked:
    print("   FAIL live-call fields leaked into Layer-1: %s" % sorted(leaked))
    fail += 1
else:
    print("   Layer-1 carries no live-call field: confirmed")

print("\n%s" % ("CLEAN" if not fail else "%d PROBLEM(S)" % fail))
sys.exit(1 if fail else 0)
