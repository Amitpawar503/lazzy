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
`narrative` line, `availableActions`, `unread`, `startedAt` - and a two-section
write with arrays of items. v2.0 drops all of it. The read now returns exactly
the fields of FSC's `SpamAlertInfo`, plus `actionsTaken[]` for the log FSC does
not keep; the write body is exactly FSC's `RequestSpamAlertActionPojo`, one
action on one alert. Nothing else.

That is a smaller contract than the one it replaces, and three things move to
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
D["ResponderAction"] = {
    "type": "object", "title": "ResponderAction",
    "description": "One action a responder has already taken on this alert - the "
                   "five fields FSC's action request carries, read back. "
                   "BEFE-held: " + FSC_FETCH + " returns only the alert's current "
                   "`status`, with no record of who did what or when, so the log "
                   "that lets the UI say 'you warned Mom at 1:42 pm' is kept here "
                   "(open item F-4 asks FSC to return it instead).",
    "properties": {
        "action": s("string", "What was done.", enum=ACTIONS),
        "byMsisdn": s("string", "The `responderMsisdn` that was sent.",
                      example="9810000001"),
        "at": s("string", "The `actionTimestamp` that was sent, or server receipt "
                "time when the client sent none.", format="date-time"),
        "message": s("string", "The note or warning text sent, if any; else null."),
        "outcome": s("string", "APPLIED when the downstream accepted it and something "
                     "acts on it, RECORDED_ONLY when FSC stored the action but no "
                     "system acts on it yet (END_CALL, BLOCK_NUMBER), FAILED otherwise.",
                     enum=["APPLIED", "RECORDED_ONLY", "FAILED"]),
    },
    "required": ["action", "at", "outcome"]}

D["FraudAlert"] = {
    "type": "object", "title": "FraudAlert",
    "description": "One fraud / spam call alert. **Field-for-field with FSC's "
                   "`SpamAlertInfo`** - the thirteen fields below are exactly what "
                   "the downstream returns, in the order it declares them, with no "
                   "renames and nothing added - plus `actionsTaken[]`, which FSC does "
                   "not keep (open item F-4).\n\n"
                   "Live while `callActive` is true: `callTimerSeconds` and `otpCount` "
                   "move during the call. The app derives which buttons to offer from "
                   "`status` and `callActive`; there is no `availableActions`.",
    "properties": {
        "alertId": s("string", "Unique id of the alert. This is the id Layer-1 hands "
                     "over in `activeAlert.alertId` when `alertType` is FRAUD_SPAM.",
                     example="SPM-88213"),
        "familyId": s("string", "Family Id of the circle.", example="FAM1024"),
        "memberMsisdn": s("string", "MSISDN of the member on the suspicious call. "
                          "Returned UNMASKED: with `membershipId` gone, this is the "
                          "only way the app can match the alert to a member of the "
                          "circle it already holds from Layer-1 `/home`. Never "
                          "written to a log in full.", example="9810000002"),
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
        "actionsTaken": {"type": "array",
                         "items": {"$ref": "#/definitions/ResponderAction"},
                         "description": "What responders have already done, newest "
                                        "first. Empty array on a fresh alert, never "
                                        "null. The one field here that FSC does not "
                                        "return."},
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
                              "wait for a push). The one computed field kept, because "
                              "it is not derivable from the alerts and the "
                              "alternative is every handset choosing its own interval "
                              "and the busiest screen in the app polling hardest.",
                              format="int32"),
    },
    "required": ["alerts", "pollAfterSeconds"]}

D["FraudActionData"] = {
    "type": "object", "title": "FraudActionData",
    "description": "The alert as it stands after the action, so the screen re-renders "
                   "without a second read.",
    "properties": {
        "alert": {"$ref": "#/definitions/FraudAlert"},
        "outcome": s("string", "APPLIED when something downstream acted on it, "
                     "RECORDED_ONLY when FSC stored the action but nothing acts on it "
                     "yet (END_CALL, BLOCK_NUMBER - open items F-1 and F-2), SKIPPED "
                     "when the alert was already in that state and no call was made.",
                     enum=["APPLIED", "RECORDED_ONLY", "SKIPPED"]),
        "memberNotified": s("boolean", "Whether the member was actually sent "
                            "something. False for MARK_SAFE, which is a responder-side "
                            "judgement and deliberately silent."),
    },
    "required": ["alert", "outcome"]}

D["FraudAlertListApiResponse"] = envelope("FraudAlertListApiResponse",
                                          "FraudAlertListData")
D["FraudActionApiResponse"] = envelope("FraudActionApiResponse", "FraudActionData")

# ----------------------------------------------------------------- requests ---
D["FraudActionRequest"] = strict("FraudActionRequest",
    "One responder action on one alert. **This body is FSC's "
    "`RequestSpamAlertActionPojo`, field for field** - same names, same types, same "
    "three required fields - so BEFE forwards it rather than translating it, and a "
    "field added downstream is one change here, not two.\n\n"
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
                 "effect yet: FSC records them, nothing acts on them, and they come "
                 "back `RECORDED_ONLY` - or `501 SH-50101` where the deployment has "
                 "them switched off. Open items F-1 and F-2.",
                 enum=ACTIONS),
     "actionTimestamp": s("string", "When the action was taken. Optional; server "
                          "receipt time is used when it is absent, and a timestamp "
                          "more than 5 minutes from server time is rejected with "
                          "`400 SH-40001` rather than trusted.", format="date-time"),
     "message": s("string", "Optional warning text / note shown or logged. Read by "
                  "WARN; carried into `actionsTaken[].message` for every action.",
                  maxLength=280),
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
            "lastUpdatedOn": "2026-12-08T13:42:04Z",
            "actionsTaken": []
        }, {
            "alertId": "SPM-88197", "familyId": "FAM1024",
            "memberMsisdn": "9810000003", "callerMsisdn": "+918012345612",
            "alertType": "SPAM", "riskLevel": "LOW", "otpCount": 0,
            "callTimerSeconds": 46, "callActive": False, "status": "Warned",
            "capturedData": None, "additionalData": None,
            "lastUpdatedOn": "2026-12-08T11:02:10Z",
            "actionsTaken": [{"action": "WARN", "byMsisdn": "9810000001",
                              "at": "2026-12-08T11:02:10Z",
                              "message": "Don't share any OTP",
                              "outcome": "APPLIED"}]
        }],
        "pollAfterSeconds": 5},
    "traceId": "dajkkl_12373", "status": "SUCCESS",
    "message": "Fraud alerts fetched successfully", "errors": None, "statusCode": 200}

EX_ACTION = {
    "data": {
        "alert": {
            "alertId": "SPM-88213", "familyId": "FAM1024",
            "memberMsisdn": "9810000002", "callerMsisdn": "+914412345677",
            "alertType": "OTP", "riskLevel": "HIGH", "otpCount": 3,
            "callTimerSeconds": 212, "callActive": True, "status": "Warned",
            "capturedData": "keywords=bank,blocked,urgent; bank=HDFC",
            "additionalData": None,
            "lastUpdatedOn": "2026-12-08T13:42:40Z",
            "actionsTaken": [{"action": "WARN", "byMsisdn": "9810000001",
                              "at": "2026-12-08T13:42:40Z",
                              "message": "Don't share any OTP - hang up",
                              "outcome": "APPLIED"}]},
        "outcome": "APPLIED", "memberNotified": True},
    "traceId": "dajkkl_12374", "status": "SUCCESS",
    "message": "Warning sent to the member", "errors": None, "statusCode": 200}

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
        "**Each alert is FSC's `SpamAlertInfo`, unchanged.** The same thirteen "
        "fields, the same names, the same types, plus `actionsTaken[]` - the "
        "responder log FSC does not keep. Nothing else is fetched and nothing is "
        "composed: no `membershipId`, no display names, no `narrative`, no "
        "`availableActions`, no `unread`. The app resolves `memberMsisdn` against "
        "the circle it already holds from Layer-1 `/home`, and derives which "
        "buttons to offer from `status` and `callActive`.\n\n"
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
        "`additionalData`. One action, one alert, one downstream call. There is no "
        "batch and no sections: an earlier cut had arrays of items and a `read` "
        "section for the unread badge, and neither had a downstream to talk to.\n\n"
        "**`responderMsisdn` is client-asserted and BEFE must verify it.** FSC "
        "performs no actor authorisation - it records whatever `responderMsisdn` it "
        "is sent - so BEFE resolves the authenticated caller, returns "
        "`403 SH-40302` if the body names anybody else, and returns the same code if "
        "the caller is a member but not a responder. Without that check this field is "
        "an impersonation primitive: any member could warn, silence or block on "
        "another member's behalf and the log would name the wrong person.\n\n"
        "**Check `status` and `callActive` before offering a button.** There is no "
        "`availableActions` to ask: END_CALL on an ended call and WARN on an alert "
        "already Safe come back `409 SH-40904`, after the user has pressed. "
        "END_CALL and BLOCK_NUMBER have no downstream effect at all yet - they are "
        "recorded and return `RECORDED_ONLY`, or `501 SH-50101` where the deployment "
        "has them off (open items F-1, F-2).\n\n"
        "**Not idempotent, deliberately.** Two WARNs send two warnings, because the "
        "second is a real decision a responder made. Send `Idempotency-Key` to make a "
        "retry safe; within the key's 24-hour window the stored result is returned "
        "instead of warning the member twice. An action that would not change the "
        "alert's state comes back `SKIPPED` with no downstream call.\n\n"
        "The response carries the alert as it stands afterwards - the same "
        "`FraudAlert` the read returns - so the screen re-renders without a second "
        "request. BEFE re-reads the alert from " + FSC_FETCH + " to build it, because "
        "FSC's action response is a bare `{responseCode, responseMessage, "
        "transactionId}`; that is one extra downstream GET per action, which is "
        "cheaper than the round trip it saves the handset.\n\n"
        "Downstream: " + FSC_ACTION + ", then " + FSC_FETCH + " for the refreshed "
        "alert.",
    "parameters": [P_TRACE,
                   {"name": "Idempotency-Key", "in": "header", "required": False,
                    "type": "string",
                    "description": "Opaque key, max 64 chars. Replays the stored "
                                   "result for 24 hours instead of acting twice."},
                   P_FAMILY,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/FraudActionRequest"}}],
    "responses": dict({"200": {
        "description": "Recorded. `data.alert` is the alert as it stands afterwards.",
        "schema": {"$ref": "#/definitions/FraudActionApiResponse"},
        "examples": {"application/json": EX_ACTION}}}, **err_responses(ALL_WRITE))}

# -------------------------------------------------------------- description ---
DESC = """App-facing BEFE for the Airtel Family Safety fraud / spam call alerts.
App -> Channel BE (Guardian) -> FSC fraud APIs (`/fsc`).

One read and one write, 1:1 with the two FSC endpoints:

| BEFE | FSC v2.2 | Payload |
|---|---|---|
| `GET /fraud-alerts` | `GET /fraud/alert/fetch` | `SpamAlertInfo` + `actionsTaken[]` |
| `POST /fraud-alerts` | `POST /fraud/alert/action` | `RequestSpamAlertActionPojo`, as-is |

Every response is wrapped in `{data, traceId, status, message, errors,
statusCode}`.

## The contract is the downstream contract

The read returns exactly the thirteen fields of FSC's `SpamAlertInfo`, in the
order FSC declares them, with no renames and nothing composed on top - plus
`actionsTaken[]`, because FSC keeps no record of who acted and when (open item
F-4). The write body is exactly FSC's `RequestSpamAlertActionPojo`. BEFE
forwards; it does not translate.

That is deliberate, and it is narrower than the v1.x cut it replaces. v1.x
added `membershipId`, display names, a `narrative` line, `availableActions` and
`unread`, and shaped the write as two sections of arrays. All of it is gone.
Three jobs move to the client as a result:

* **Which buttons to offer.** No `availableActions`, so the app derives them
  from `status` and `callActive`. `409 SH-40904` and `501 SH-50101` are the only
  guard, and they arrive after the user has pressed.
* **Which member the alert is about.** No `membershipId` and no display name, so
  the app matches `memberMsisdn` against the circle it already has from Layer-1
  `/home`. This is why `memberMsisdn` is returned **unmasked**: masking it while
  removing the id would leave the app unable to name the relative. Masking is
  now a logging and UI policy, not a contract feature - full MSISDNs still never
  reach a log.
* **The unread badge.** No `unread`, so it is per-device in app storage. Read
  state never had an FSC endpoint and no longer has a BEFE field.

`responderMsisdn` now arrives in the request body, because that is where FSC
takes it. It is therefore client-asserted, and **BEFE must check it against the
authenticated caller** (`403 SH-40302`). FSC performs no actor authorisation of
any kind, so that check is the only thing standing between this field and one
member acting as another.

## Why this is its own BEFE

FSC v2.2 added the fraud APIs; they are served here rather than from Layer-1 or
Layer-2 because this data behaves differently from everything in those specs.
`callTimerSeconds` changes every second, so these reads are uncached while
Layer-1 `/home` is an ETagged aggregate - opposite cache headers cannot share an
endpoint. The write is responder-only and partly acts on somebody else's phone,
which is authority neither existing spec carries. And Layer-1 is live against
shipped app builds with a flat envelope, so adding a resource there would mean
touching a handset contract to ship a new feature.

The seam is one field the app already has: Layer-1 returns
`activeAlert.alertType = FRAUD_SPAM` with an `alertId`, and the app follows that
id into this spec. Nothing in Layer-1 or Layer-2 changed to enable fraud alerts.
Settled fraud events stay in Layer-1 `GET /history?eventType=FRAUD` - live state
here, history there.

## Consent and visibility

A fraud alert tells the circle that a named relative is on a call with a
specific number. That is call metadata about an adult, shown to their family, so
it is gated on the member's own consent: without it the alert is counted but
neither detail nor actions are served, and the read returns 412 SH-41202.
Consent is BEFE state - FSC has no concept of it - and is captured when the
member joins the circle or first enables the feature. Where that capture happens
is still open and blocks pilot.

## What BEFE still adds

Four things, and nothing that touches the payload shape:

1. `actionsTaken[]` - the responder log FSC does not keep (F-4).
2. `pollAfterSeconds` - not derivable from the alerts, and the alternative is
   every handset choosing its own polling interval.
3. The responder and impersonation checks FSC does not perform.
4. The consent gate, and `Idempotency-Key` replay on the write.

## Open items

* **F-1 `END_CALL` has no downstream.** FSC records it; nothing ends the call.
  Ending a third party's live call also needs a network capability and a consent
  basis neither spec establishes. Returns `RECORDED_ONLY`, or 501 SH-50101 where
  the deployment has it switched off.
* **F-2 `BLOCK_NUMBER` has no downstream.** Same shape: recorded, not applied.
  Real blocking needs a network or DND blocklist integration.
* **F-3 `capturedData` and `additionalData` have no schema.** Free-text strings
  carrying keywords, bank names and amounts. Passed through opaque; they need a
  published schema from the FSC team before anything parses them.
* **F-4 FSC returns no action log.** `SpamAlertInfo` carries only the current
  `status`, so BEFE keeps its own log to show who warned whom and when. Better
  as a downstream field, and it is the only field this spec adds to the read.
* **F-5 `WARN` and `NOTIFY_MEMBER` overlap.** FSC distinguishes them; the
  product difference (a responder's own words vs a stock notification) needs
  confirming, or one of them should go.
* **F-6 `otpCount` provenance.** Detecting that an OTP was read out during a
  call is on-device work. Which component reports it, and over which API, is not
  in FSC v2.2.
* **F-7 No push contract.** The alert is useless if the circle learns about it
  by polling. `POST /api/v1/alarm/incoming` looks like the intended carrier but
  no `alarmType` for fraud is documented. **This blocks the feature.**
* **F-8 502 is `SH-50302` here**, matching Layer-1 and Layer-2, while the
  Protection BEFE uses `SH-50303` for the same condition. One of the two should
  move; this spec follows the FSC-fronting pair.
* **F-11 no `availableActions` means a user can press a button that fails.**
  Accepted consequence of the field-for-field read. If the 409 rate on
  END_CALL turns out to be high in pilot, the fix is either a client rule table
  or a single derived field - not a return to BEFE-composed payloads.

Wiring, sequence diagrams and the HLD/LLD live beside this spec, not in it:
`BEFE-FraudAlert-API-Contract-Confluence.md`, `BEFE-FraudAlert-HLD-LLD.md`, and
`FSC-v2.2-BEFE-Impact-Analysis.md` for the Layer-1 / Layer-2 delta."""

SPEC = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Fraud Alert API",
             "version": "2.0", "description": DESC},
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
    got = [k for k in D["FraudAlert"]["properties"] if k != "actionsTaken"]
    assert got == want, "FraudAlert drifted from SpamAlertInfo:\n  fsc  %s\n  befe %s" % (
        want, got)
    wreq = fsc["definitions"]["RequestSpamAlertActionPojo"]
    assert list(D["FraudActionRequest"]["properties"]) == list(wreq["properties"]), \
        "FraudActionRequest drifted from RequestSpamAlertActionPojo"
    assert D["FraudActionRequest"]["required"] == wreq["required"], \
        "required fields drifted from RequestSpamAlertActionPojo"
    assert (D["FraudActionRequest"]["properties"]["action"]["enum"]
            == wreq["properties"]["action"]["enum"]), "action enum drifted"
    print("field-for-field with FSC SpamAlertInfo (%d) and "
          "RequestSpamAlertActionPojo (%d): ok" % (len(want), len(wreq["properties"])))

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
