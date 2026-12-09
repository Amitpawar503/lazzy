#!/usr/bin/env python3
"""Generate befe-fraud-swagger.json - the BEFE (Guardian) Fraud Alert API.

Run from docs/family-safety:  python3 -I tools/build-befe-fraud-swagger.py

befe-fraud-swagger.json is DERIVED. Edit this script, never the JSON.

WHY THIS IS A SEPARATE BEFE AND NOT PART OF LAYER-1 OR LAYER-2
--------------------------------------------------------------
FSC v2.2 added GET /fraud/alert/fetch and POST /fraud/alert/action. They could
have been folded into Layer-1 (/home, /members, /history) or Layer-2 (check-in
and SOS). They are not, for four reasons that are about the data, not about
tidiness:

1. It is live call state. callTimerSeconds and callActive change every second
   while a call is in progress. Layer-1 /home is a cached aggregate served with
   an ETag; a field that changes every second makes the ETag useless and turns
   a cache into a thundering herd. The two have opposite caching needs, so they
   get opposite cache headers - which means separate endpoints.

2. The write is responder-only and partly destructive. END_CALL ends somebody
   else's live phone call; BLOCK_NUMBER blocks a number for them. Nothing in
   Layer-1 (read-only) or Layer-2 (the member acting on their own check-in or
   their own SOS) carries that authority, and mixing it in would widen the
   authorisation surface of two live specs at once.

3. Layer-1 is live against shipped app builds with a FLAT envelope. Adding a
   resource there means touching a contract that ships on handsets; a new spec
   is the WRAPPED envelope used by every BEFE written since, and ships without
   touching Layer-1 at all. That is what "must not impact the current flow"
   buys you.

4. Different journey, different lifecycle. An alert is created by the network
   during a call, not by a user; it expires on its own; its actors are the
   circle's responders, not the member. It shares no state machine with a
   check-in schedule or an SOS escalation.

WHAT LAYER-1 STILL DOES - and this is the whole integration surface:
   `activeAlert.alertType = FRAUD_SPAM` with its `alertId`, and the existing
   `activeAlertsCount`. The home screen already shows a fraud alert badge; the
   app follows the alertId into THIS spec for detail and actions. Layer-1
   needed no new field, which is why nothing in it had to change.
   Fraud HISTORY stays in Layer-1 GET /history (eventType=FRAUD). Live state
   here, settled history there - one boundary, easy to remember.

v2.0: FIELD-FOR-FIELD WITH THE DOWNSTREAM
-----------------------------------------
v1.x added BEFE-composed fields on top of FSC - membershipId, display names, a
`narrative` line, `availableActions`, `unread`, `startedAt`, an `actionsTaken[]`
log - and a two-section write with arrays of items. v2.0 drops all of it. There
is now a one-to-one correspondence with three FSC schemas and nothing beside it:

    GET  response alert  ==  SpamAlertInfo            (13 fields)
    POST request body    ==  RequestSpamAlertActionPojo (6 fields, 3 required)
    POST response data   ==  ResponseGenericPojo      (3 fields)

All three are asserted against fsc-swagger-v2.2.json at build time, so the spec
cannot be emitted if any of them drifts.

That is a smaller contract than the one it replaces, and four things move to
the client as a result - which is the trade, stated plainly rather than hidden:

* There is no `availableActions`, so the app decides which buttons to offer
  from `status` and `callActive`. `409 SH-40904` and `501 SH-50101` are now the
  only guard, and they arrive after the user has already pressed the button.
* There is no `membershipId` or `memberDisplayName`, so the app maps
  `memberMsisdn` to a member itself. It can: Layer-1 `/home` already gives it
  the circle with every member's MSISDN. This is why `memberMsisdn` is now
  returned UNMASKED - masking it while removing the id would leave the app
  unable to say which relative the alert is about. Masking is now a logging and
  UI policy, not a contract feature; full MSISDNs still never reach a log.
* There is no `unread`, so the badge is per-device, in app storage. Read state
  had no FSC endpoint and no longer has a BEFE field either.
* There is no `actionsTaken[]` and no action log on the wire. FSC returns none
  (F-4) and BEFE no longer adds one, so a responder hub cannot show who warned
  whom and when, and two responders can warn the same member without either
  seeing the other's action. BEFE still writes `fraud_action_log` for audit;
  it is simply not a response field any more.

The POST answers with FSC's `{responseCode, responseMessage, transactionId}`
and nothing else. It does NOT return the updated alert, and BEFE performs no
re-read to build one: a client that needs the new state calls GET afterwards,
which during a live call it is polling anyway.

`responderMsisdn` moves into the request body because that is where FSC takes
it. It is therefore CLIENT-ASSERTED, and BEFE must still check it against the
authenticated caller before forwarding - see the operation description. FSC
performs no actor authorisation at all; without that check the body is an
impersonation primitive.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swagger_html import write_html

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(HERE, "befe-fraud-swagger.json")
OUT_HTML = os.path.join(HERE, "befe-fraud-swagger.html")

FSC_FETCH = "FSC GET /api/v1/fraud/alert/fetch"
FSC_ACTION = "FSC POST /api/v1/fraud/alert/action"


def s(t, desc, **kw):
    out = {"type": t, "description": desc}
    out.update(kw)
    return out


def strict(title, desc, props, required):
    """A request body that rejects anything it does not name."""
    return {"type": "object", "title": title, "description": desc,
            "properties": props, "required": required,
            "additionalProperties": False}


# Order as FSC's RequestSpamAlertActionPojo declares it.
ACTIONS = ["WARN", "END_CALL", "MARK_SAFE", "NOTIFY_MEMBER", "BLOCK_NUMBER"]
STATUSES = ["Active", "Warned", "Ended", "Safe"]

D = {}
P = {}

# ----------------------------------------------------------------- envelope ---
D["ApiError"] = {
    "type": "object", "title": "ApiError",
    "description": "One error detail.",
    "properties": {
        "code": s("string", "Application error code in the SH namespace, stable "
                  "across message changes, e.g. SH-40302."),
        "message": s("string", "Human-readable error."),
        "field": s("string", "Offending field or parameter, if any; else null."),
    },
    "required": ["code", "message"]}


def envelope(title, data_ref):
    return {
        "type": "object", "title": title,
        "description": "Standard BEFE response envelope.",
        "properties": {
            "data": ({"$ref": "#/definitions/" + data_ref} if data_ref
                     else s("object", "null on error")),
            "traceId": s("string", "End-to-end trace id (X-Request-ID)."),
            "status": s("string", "SUCCESS or FAILURE. There is no PARTIAL: every "
                        "write carries one action on one alert, so it either "
                        "happened or it did not.",
                        enum=["SUCCESS", "FAILURE"]),
            "message": s("string", "Human-readable status."),
            "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"},
                       "description": "null on success"},
            "statusCode": s("integer", "HTTP status code.", format="int32"),
        },
        "required": ["status", "statusCode"]}


D["ErrorResponse"] = {
    "type": "object", "title": "ErrorResponse",
    "description": "Standard error envelope (data = null).",
    "properties": {
        "data": s("object", "null on error"),
        "traceId": s("string", "End-to-end trace id (X-Request-ID)."),
        "status": s("string", "Always FAILURE here.", enum=["FAILURE"]),
        "message": s("string", "Human-readable error."),
        "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"}},
        "statusCode": s("integer", "HTTP status code.", format="int32"),
    },
    "required": ["status", "statusCode", "errors"]}

# ------------------------------------------------------------------- errors ---
ERRORS = [
    (400, "SH-40001", "Validation failed - missing or invalid parameter.", "familyId"),
    (401, "SH-40101", "Missing or invalid authentication token.", None),
    (403, "SH-40301", "Caller is not a member of this circle.", None),
    (403, "SH-40302", "`responderMsisdn` does not match the authenticated caller, or "
                      "the caller is a member but not a responder. Only responders may "
                      "act on a fraud alert, and nobody may act as somebody else.",
                      "responderMsisdn"),
    (404, "SH-40401", "Circle or member not found.", None),
    (404, "SH-40403", "Alert not found, or it has aged out of the live window.", "alertId"),
    (409, "SH-40904", "Action not allowed in the alert's current state - e.g. "
                      "END_CALL once `callActive` is false, or WARN on an alert "
                      "already Safe. The read returns `status` and `callActive`; "
                      "derive the buttons from those before offering them.", "action"),
    (412, "SH-41202", "The member has not consented to their call alerts being "
                      "visible to the circle, so neither detail nor actions are "
                      "served. See section 'Consent and visibility'.", None),
    (429, "SH-42901", "Too many requests - per-MSISDN rate limit. Respect "
                      "`pollAfterSeconds` from the read instead of polling faster.", None),
    (500, "SH-50000", "Unexpected error occurred.", None),
    (501, "SH-50101", "The action is part of this contract but has no downstream "
                      "capability yet. END_CALL and BLOCK_NUMBER are recorded by "
                      "FSC but nothing acts on them - see open items F-1 and F-2.",
                      "action"),
    (502, "SH-50302", "Downstream service (FSC / Network) failed.", None),
    (504, "SH-50401", "Downstream service timed out.", None),
]


def err_responses(codes):
    out = {}
    for http, code, msg, field in ERRORS:
        if code not in codes:
            continue
        out.setdefault(str(http), {
            "description": msg,
            "schema": {"$ref": "#/definitions/ErrorResponse"},
            "examples": {"application/json": {
                "data": None, "traceId": "b70f89b1", "status": "FAILURE",
                "message": msg,
                "errors": [{"code": code, "message": msg, "field": field}],
                "statusCode": http}}})
    return out


ALL_READ = {"SH-40001", "SH-40101", "SH-40301", "SH-40401", "SH-40403",
            "SH-41202", "SH-42901", "SH-50000", "SH-50302", "SH-50401"}
ALL_WRITE = ALL_READ | {"SH-40302", "SH-40904", "SH-50101"}

# ---------------------------------------------------------------- the alert ---
D["FraudAlert"] = {
    "type": "object", "title": "FraudAlert",
    "description": "One fraud / spam call alert. **Field-for-field with FSC's "
                   "`SpamAlertInfo`**: these thirteen fields are exactly what the "
                   "downstream returns, in the order it declares them, and nothing "
                   "else is added.\n\n"
                   "Live while `callActive` is true: `callTimerSeconds` and `otpCount` "
                   "move during the call. The app derives which buttons to offer from "
                   "`status` and `callActive`.\n\n"
                   "There is no action log. FSC returns none (open item F-4) and BEFE "
                   "no longer adds one, so the alert carries its current `status` and "
                   "nothing about how it got there - a responder hub cannot show who "
                   "warned whom and when from this payload.",
    "properties": {
        "alertId": s("string", "Unique id of the alert. This is the id Layer-1 hands "
                     "over in `activeAlert.alertId` when `alertType` is FRAUD_SPAM.",
                     example="SPM-88213"),
        "familyId": s("string", "Family Id of the circle.", example="FAM1024"),
        "memberMsisdn": s("string", "MSISDN of the member on the suspicious call. "
                          "Returned UNMASKED: it is how the app matches the alert to "
                          "a member of the circle it already holds from Layer-1 "
                          "`/home`. Never written to a log in full.",
                          example="9810000002"),
        "callerMsisdn": s("string", "MSISDN of the spam caller, if captured. Passed "
                          "through as FSC sends it; never written to a log in full. "
                          "BLOCK_NUMBER acts from the `alertId`, so the app never "
                          "needs to send this number back.", example="+914412345677"),
        "alertType": s("string", "Type of alert.", enum=["SPAM", "OTP", "FRAUD", "PHISHING"]),
        "riskLevel": s("string", "Assessed risk, straight from FSC.",
                       enum=["HIGH", "MEDIUM", "LOW"]),
        "otpCount": s("integer", "Number of OTPs detected / read out during the call. "
                      "The signal that turns a nuisance call into a fraud in progress: "
                      "a caller who has had three OTPs read out is not selling "
                      "anything.", format="int32"),
        "callTimerSeconds": s("integer", "Call duration so far, in seconds (the live "
                              "call timer).", format="int64"),
        "callActive": s("boolean", "True while the call is still ongoing. When false, "
                        "END_CALL returns 409 SH-40904."),
        "status": s("string", "Current alert status. Active = call in progress or "
                    "alert still open; Warned = a responder has warned the member; "
                    "Ended = the call ended; Safe = marked a false positive.",
                    enum=STATUSES),
        "capturedData": s("string", "Other data captured for that call window - "
                          "keywords, bank name, amount. Passed through verbatim as an "
                          "OPAQUE STRING: FSC v2.2 publishes no schema for it, so BEFE "
                          "does not parse it and neither should the app. Open item F-3."),
        "additionalData": s("string", "Any additional alert data. Opaque, same as "
                            "`capturedData`."),
        "lastUpdatedOn": s("string", "When this alert was last updated.",
                           format="date-time"),
    },
    "required": ["alertId", "memberMsisdn", "alertType", "status"]}

D["FraudAlertListData"] = {
    "type": "object", "title": "FraudAlertListData",
    "description": "The live alerts, plus how soon to ask again.",
    "properties": {
        "alerts": {"type": "array", "items": {"$ref": "#/definitions/FraudAlert"},
                   "description": "Matching alerts, newest first - FSC's "
                                  "`spamAlertInfo[]`. Exactly one element when "
                                  "`alertId` was supplied; empty when nothing is "
                                  "live - an empty array, never null."},
        "pollAfterSeconds": s("integer", "How long to wait before reading again: 5 "
                              "while a call is active, 60 when alerts are open but no "
                              "call is up, 0 when nothing is live (stop polling and "
                              "wait for a push). Not derivable from the alerts, and "
                              "the alternative is every handset choosing its own "
                              "interval and the busiest screen in the app polling "
                              "hardest.",
                              format="int32"),
    },
    "required": ["alerts", "pollAfterSeconds"]}

D["FraudActionData"] = {
    "type": "object", "title": "FraudActionData",
    "description": "**FSC's `ResponseGenericPojo`, field for field.** The downstream "
                   "action API answers with three fields and nothing else, so this "
                   "does too - no alert is returned and no re-read is performed.\n\n"
                   "The alert's new state is therefore not in this response. A client "
                   "that needs to re-render calls `GET /fraud-alerts?alertId=...` "
                   "afterwards, which during a live call it is polling anyway.",
    "properties": {
        "responseCode": s("string", "FSC's response code, passed through.",
                          example="0"),
        "responseMessage": s("string", "FSC's response message, passed through.",
                             example="SUCCESS"),
        "transactionId": s("string", "FSC's transaction id for this action. Not the "
                           "same thing as `traceId`: `traceId` is the BEFE request "
                           "trace, this is the downstream's own handle, and a support "
                           "query about a missing warning needs this one.",
                           example="TXN-99812"),
    },
    "required": ["responseCode"]}

D["FraudAlertListApiResponse"] = envelope("FraudAlertListApiResponse",
                                          "FraudAlertListData")
D["FraudActionApiResponse"] = envelope("FraudActionApiResponse", "FraudActionData")

# ----------------------------------------------------------------- requests ---
D["FraudActionRequest"] = strict("FraudActionRequest",
    "One responder action on one alert. **This body is FSC's "
    "`RequestSpamAlertActionPojo`, field for field** - same names, same types, same "
    "three required fields - so BEFE forwards it rather than translating it.\n\n"
    "`responderMsisdn` is client-asserted. BEFE checks it against the authenticated "
    "caller and returns `403 SH-40302` if they differ: FSC performs no actor "
    "authorisation, so without that check this field would let any member act as "
    "any other.",
    {"alertId": s("string", "Alert the action is taken on.", example="SPM-88213"),
     "responderMsisdn": s("string", "MSISDN of the responder taking the action. Must "
                          "be the authenticated caller's own number.",
                          example="9810000001"),
     "action": s("string",
                 "Action taken. WARN sends the member a warning they see during the "
                 "call. NOTIFY_MEMBER sends a notification without the responder's "
                 "words - use it when there is nothing to add. MARK_SAFE closes the "
                 "alert as a false positive and tells nobody. END_CALL and "
                 "BLOCK_NUMBER are accepted by the contract but have no downstream "
                 "effect yet: FSC records them and nothing acts on them. A deployment "
                 "with them switched off returns `501 SH-50101`; one without returns "
                 "an ordinary `200`, which the response cannot be told apart from a "
                 "real one. Open items F-1 and F-2.",
                 enum=ACTIONS),
     "actionTimestamp": s("string", "When the action was taken. Optional; server "
                          "receipt time is used when it is absent, and a timestamp "
                          "more than 5 minutes from server time is rejected with "
                          "`400 SH-40001` rather than trusted.", format="date-time"),
     "message": s("string", "Optional warning text / note shown or logged. "
                  "Read by WARN; forwarded to FSC for every action.", maxLength=280),
     "additionalData": s("string", "Any additional data. Opaque to BEFE and forwarded "
                         "to FSC unchanged.")},
    ["alertId", "responderMsisdn", "action"])

# ------------------------------------------------------------------ examples ---
EX_LIST = {
    "data": {
        "alerts": [{
            "alertId": "SPM-88213", "familyId": "FAM1024",
            "memberMsisdn": "9810000002", "callerMsisdn": "+914412345677",
            "alertType": "OTP", "riskLevel": "HIGH", "otpCount": 3,
            "callTimerSeconds": 184, "callActive": True, "status": "Active",
            "capturedData": "keywords=bank,blocked,urgent; bank=HDFC",
            "additionalData": None,
            "lastUpdatedOn": "2026-12-08T13:42:04Z"
        }, {
            "alertId": "SPM-88197", "familyId": "FAM1024",
            "memberMsisdn": "9810000003", "callerMsisdn": "+918012345612",
            "alertType": "SPAM", "riskLevel": "LOW", "otpCount": 0,
            "callTimerSeconds": 46, "callActive": False, "status": "Warned",
            "capturedData": None, "additionalData": None,
            "lastUpdatedOn": "2026-12-08T11:02:10Z"
        }],
        "pollAfterSeconds": 5},
    "traceId": "dajkkl_12373", "status": "SUCCESS",
    "message": "Fraud alerts fetched successfully", "errors": None, "statusCode": 200}

EX_ACTION = {
    "data": {"responseCode": "0", "responseMessage": "SUCCESS",
             "transactionId": "TXN-99812"},
    "traceId": "dajkkl_12374", "status": "SUCCESS",
    "message": "Action recorded", "errors": None, "statusCode": 200}

# -------------------------------------------------------------------- paths ---
P_TRACE = {"name": "X-Request-ID", "in": "header", "required": False, "type": "string",
           "description": "Trace id; generated when absent and echoed as `traceId`."}
P_FAMILY = {"name": "familyId", "in": "query", "required": True, "type": "string",
            "description": "Circle id."}

P["/fraud-alerts"] = {"get": {
    "tags": ["Fraud alerts"],
    "summary": "Live fraud / spam alerts for the circle. Add ?alertId for one.",
    "operationId": "getFraudAlerts",
    "description":
        "The circle's live alerts, newest first. With `alertId` the array holds "
        "that one alert; without it, everything currently open.\n\n"
        "**Each alert is FSC's `SpamAlertInfo`, unchanged** - the same thirteen "
        "fields, names and types, and nothing else. The app resolves "
        "`memberMsisdn` against the circle it already holds from Layer-1 `/home`, "
        "and derives which buttons to offer from `status` and `callActive`.\n\n"
        "**This is live data and is never cached.** It is served "
        "`Cache-Control: no-store` with no ETag: `callTimerSeconds` moves every "
        "second, so a validator would miss on every request and buy nothing. Read "
        "`pollAfterSeconds` and wait that long - it is 5 during a call, 60 when "
        "alerts are open but no call is up, and 0 when nothing is live, which means "
        "stop polling.\n\n"
        "**History is not here.** Settled fraud events are part of the circle's "
        "timeline and stay in Layer-1 `GET /history?eventType=FRAUD`. This endpoint "
        "answers 'what is happening now', which is why it can afford to be uncached "
        "and small.\n\n"
        "Downstream: " + FSC_FETCH + ". One call, passed through.",
    "parameters": [P_TRACE, P_FAMILY,
                   {"name": "alertId", "in": "query", "required": False, "type": "string",
                    "description": "Return just this alert, in a one-element array."},
                   {"name": "msisdn", "in": "query", "required": False, "type": "string",
                    "description": "Only alerts for this member."},
                   {"name": "status", "in": "query", "required": False, "type": "string",
                    "enum": STATUSES,
                    "description": "Only alerts in this state. Omit for everything "
                                   "live, which is the normal case."}],
    "responses": dict({"200": {
        "description": "Live alerts for the circle.",
        "schema": {"$ref": "#/definitions/FraudAlertListApiResponse"},
        "headers": {"Cache-Control": {"type": "string",
                                      "description": "Always `no-store`."}},
        "examples": {"application/json": EX_LIST}}}, **err_responses(ALL_READ))}}

P["/fraud-alerts"]["post"] = {
    "tags": ["Fraud alerts"],
    "summary": "Record one responder action on one alert.",
    "operationId": "actOnFraudAlert",
    "description":
        "**The body is FSC's `RequestSpamAlertActionPojo`, field for field** - "
        "`alertId`, `responderMsisdn`, `action`, `actionTimestamp`, `message`, "
        "`additionalData`. One action, one alert, one downstream call.\n\n"
        "**`responderMsisdn` is client-asserted and BEFE must verify it.** FSC "
        "performs no actor authorisation - it records whatever `responderMsisdn` it "
        "is sent - so BEFE resolves the authenticated caller, returns "
        "`403 SH-40302` if the body names anybody else, and returns the same code if "
        "the caller is a member but not a responder. Without that check this field is "
        "an impersonation primitive: any member could warn, silence or block on "
        "another member's behalf and the log would name the wrong person.\n\n"
        "**Check `status` and `callActive` before offering a button.** The server "
        "does not publish a list of what is currently valid, so the client decides: "
        "END_CALL on an ended call and WARN on an alert already Safe come back "
        "`409 SH-40904`, after the user has pressed. "
        "END_CALL and BLOCK_NUMBER have no downstream effect at all yet - FSC "
        "records them and nothing acts on them. With them switched off the deployment "
        "returns `501 SH-50101`; with them on, the answer is an ordinary `200` the "
        "client cannot tell from a real one - so do not offer either button until "
        "open items F-1 and F-2 close.\n\n"
        "**Not idempotent, deliberately.** Two WARNs send two warnings, because the "
        "second is a real decision a responder made. Send `Idempotency-Key` to make a "
        "retry safe; within the key's 24-hour window the stored result is returned "
        "instead of warning the member twice.\n\n"
        "**The response is FSC's `{responseCode, responseMessage, transactionId}`, "
        "passed through.** No alert comes back and no re-read is performed, so the "
        "alert's new state is not in this response: a client that needs to "
        "re-render calls `GET /fraud-alerts?alertId=...` afterwards, which during a "
        "live call it is polling anyway.\n\n"
        "Downstream: " + FSC_ACTION + ". One call, passed through.",
    "parameters": [P_TRACE,
                   {"name": "Idempotency-Key", "in": "header", "required": False,
                    "type": "string",
                    "description": "Opaque key, max 64 chars. Replays the stored "
                                   "result for 24 hours instead of acting twice."},
                   P_FAMILY,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/FraudActionRequest"}}],
    "responses": dict({"200": {
        "description": "Recorded. `data` is FSC's response, passed through.",
        "schema": {"$ref": "#/definitions/FraudActionApiResponse"},
        "examples": {"application/json": EX_ACTION}}}, **err_responses(ALL_WRITE))}

# ------------------------------------------------------------------- spec ---
# No info.description. The rationale, the open items and the v1.x -> v2.0
# narrative live in the companion documents, not in the contract:
#   BEFE-FraudAlert-API-Contract-Confluence.md
#   BEFE-FraudAlert-HLD-LLD.md
#   FSC-v2.2-BEFE-Impact-Analysis.md

SPEC = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Fraud Alert API",
             "version": "2.0"},
    "host": "guardian.airtel.com",
    "basePath": "/befe/fsc/v1",
    "schemes": ["https"],
    "consumes": ["application/json"],
    "produces": ["application/json"],
    "tags": [{"name": "Fraud alerts",
              "description": "Live spam / fraud call alerts and responder actions"}],
    "paths": P,
    "definitions": D,
}


# ------------------------------------------------------- nullability pass -----
def mark_nullable(sch, inst, defs, trail=""):
    """Swagger 2.0 has no `nullable`. Any field an example shows as null gets
    x-nullable: true, derived rather than hand-maintained, so a generated client
    does not reject a real response."""
    hits = []
    if "$ref" in sch:
        name = sch["$ref"].split("/")[-1]
        return mark_nullable(defs[name], inst, defs, trail)
    if sch.get("type") == "object" or "properties" in sch:
        for k, v in (inst or {}).items():
            p = sch.get("properties", {}).get(k)
            if p is None:
                continue
            if v is None:
                target = defs[p["$ref"].split("/")[-1]] if "$ref" in p else p
                if not target.get("x-nullable"):
                    target["x-nullable"] = True
                    hits.append(trail + "." + k)
            else:
                hits += mark_nullable(p, v, defs, trail + "." + k)
    elif sch.get("type") == "array" and isinstance(inst, list):
        for i, v in enumerate(inst):
            hits += mark_nullable(sch["items"], v, defs, "%s[%d]" % (trail, i))
    return hits


if __name__ == "__main__":
    marked = []
    for path, ops in P.items():
        for method, op in ops.items():
            for code, resp in op["responses"].items():
                ex = resp.get("examples", {}).get("application/json")
                if ex is None or "schema" not in resp:
                    continue
                marked += mark_nullable(resp["schema"], ex, D, "%s %s %s" % (method, path, code))
    print("x-nullable marked on %d field paths" % len(set(marked)))

    # The read is field-for-field with FSC. Prove it here rather than in prose.
    fsc = json.load(io.open(os.path.join(HERE, "fsc-swagger-v2.2.json"),
                            encoding="utf-8"))
    want = list(fsc["definitions"]["SpamAlertInfo"]["properties"])
    got = list(D["FraudAlert"]["properties"])
    assert got == want, "FraudAlert drifted from SpamAlertInfo:\n  fsc  %s\n  befe %s" % (
        want, got)
    wres = list(fsc["definitions"]["ResponseGenericPojo"]["properties"])
    gres = list(D["FraudActionData"]["properties"])
    assert gres == wres, "FraudActionData drifted from ResponseGenericPojo:\n  fsc  %s\n  befe %s" % (
        wres, gres)
    wreq = fsc["definitions"]["RequestSpamAlertActionPojo"]
    assert list(D["FraudActionRequest"]["properties"]) == list(wreq["properties"]), \
        "FraudActionRequest drifted from RequestSpamAlertActionPojo"
    assert D["FraudActionRequest"]["required"] == wreq["required"], \
        "required fields drifted from RequestSpamAlertActionPojo"
    assert (D["FraudActionRequest"]["properties"]["action"]["enum"]
            == wreq["properties"]["action"]["enum"]), "action enum drifted"
    print("field-for-field with FSC SpamAlertInfo (%d), "
          "RequestSpamAlertActionPojo (%d) and ResponseGenericPojo (%d): ok"
          % (len(want), len(wreq["properties"]), len(wres)))

    blob = json.dumps(SPEC)
    import re
    refs = set(re.findall(r'#/definitions/([A-Za-z0-9_]+)', blob))
    unresolved = refs - set(D)
    assert not unresolved, "unresolved refs: %s" % sorted(unresolved)
    orphans = set(D) - refs
    assert not orphans, "orphan definitions: %s" % sorted(orphans)

    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(SPEC, indent=2, ensure_ascii=False) + "\n")
    write_html(SPEC, OUT_HTML, "BEFE Fraud Alert API - Swagger UI")
    print("paths: %d  ops: %d  defs: %d"
          % (len(P), sum(len(v) for v in P.values()), len(D)))
    print("wrote %s + .html" % OUT_JSON)
