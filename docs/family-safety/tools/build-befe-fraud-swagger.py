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


ACTIONS = ["WARN", "NOTIFY_MEMBER", "MARK_SAFE", "END_CALL", "BLOCK_NUMBER"]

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


def envelope(title, data_ref, data_desc):
    return {
        "type": "object", "title": title,
        "description": "Standard BEFE response envelope.",
        "properties": {
            "data": ({"$ref": "#/definitions/" + data_ref} if data_ref
                     else s("object", "null on error")),
            "traceId": s("string", "End-to-end trace id (X-Request-ID)."),
            "status": s("string", "SUCCESS, FAILURE, or PARTIAL when some items "
                        "in a batch succeeded and others did not.",
                        enum=["SUCCESS", "FAILURE", "PARTIAL"]),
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
    (403, "SH-40302", "Caller is a member but not a responder, and only responders "
                      "may act on a fraud alert.", None),
    (404, "SH-40401", "Circle or member not found.", None),
    (404, "SH-40403", "Alert not found, or it has aged out of the live window.", "alertId"),
    (409, "SH-40904", "Action not allowed in the alert's current state - e.g. "
                      "END_CALL once the call has ended, or WARN on an alert "
                      "already marked Safe. `availableActions` on the read tells "
                      "you what is allowed right now.", "action"),
    (412, "SH-41202", "The member has not consented to their call alerts being "
                      "visible to the circle, so neither detail nor actions are "
                      "served. See section 'Consent and visibility'.", None),
    (429, "SH-42901", "Too many requests - per-MSISDN rate limit. Respect "
                      "`pollAfterSeconds` from the read instead of polling faster.", None),
    (500, "SH-50000", "Unexpected error occurred.", None),
    (501, "SH-50101", "The action is part of this contract but has no downstream "
                      "capability yet. END_CALL and BLOCK_NUMBER are recorded by "
                      "FSC but nothing acts on them - see open items F-1 and F-2. "
                      "`availableActions` omits an action that would return this.", "action"),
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
    "description": "One action a responder has already taken on this alert. "
                   "BEFE-held: " + FSC_FETCH + " returns only the alert's current "
                   "`status`, with no record of who did what or when, so the log "
                   "that lets the UI say 'you warned Mom at 1:42 pm' is kept here "
                   "(open item F-4 asks FSC to return it instead).",
    "properties": {
        "action": s("string", "What was done.", enum=ACTIONS),
        "byMsisdn": s("string", "Responder who acted, masked.", example="98100*****1"),
        "byDisplayName": s("string", "Responder's name or relation, via UCM.",
                           example="Vaibhav"),
        "at": s("string", "When it was done.", format="date-time"),
        "message": s("string", "The warning text sent, if any; else null."),
        "outcome": s("string", "APPLIED when the downstream accepted it, "
                     "RECORDED_ONLY when FSC stored the action but no system acts "
                     "on it yet (END_CALL, BLOCK_NUMBER), FAILED otherwise.",
                     enum=["APPLIED", "RECORDED_ONLY", "FAILED"]),
    },
    "required": ["action", "at", "outcome"]}

D["FraudAlert"] = {
    "type": "object", "title": "FraudAlert",
    "description": "One fraud / spam call alert. Live while `callActive` is true: "
                   "`callTimerSeconds` and `otpCount` move during the call.",
    "properties": {
        "alertId": s("string", "Alert id. This is the id Layer-1 hands over in "
                     "`activeAlert.alertId` when `alertType` is FRAUD_SPAM.",
                     example="SPM-88213"),
        "familyId": s("string", "Circle id.", example="FAM1024"),
        "membershipId": s("string", "The member on the call, as Layer-1 identifies "
                          "them. FSC returns only an MSISDN; BEFE resolves it so the "
                          "app can link straight to the member page.", example="M002"),
        "memberMsisdn": s("string", "The member on the call, masked.",
                          example="98100*****2"),
        "memberDisplayName": s("string", "Member's name or relation, via UCM.",
                               example="Mom"),
        "callerMsisdn": s("string", "The suspicious caller, masked. Never returned "
                          "in full and never written to a log.", example="+9144*****77"),
        "alertType": s("string", "What was detected.", enum=["SPAM", "OTP", "FRAUD", "PHISHING"]),
        "riskLevel": s("string", "Assessed risk, straight from FSC.",
                       enum=["HIGH", "MEDIUM", "LOW"]),
        "status": s("string", "Alert state. Active = call in progress or alert still "
                    "open; Warned = a responder has warned the member; Ended = the "
                    "call ended; Safe = marked a false positive.",
                    enum=["Active", "Warned", "Ended", "Safe"]),
        "callActive": s("boolean", "True while the call is still up. When false, the "
                        "timer has stopped and END_CALL is no longer offered."),
        "callTimerSeconds": s("integer", "Call duration so far, in seconds.",
                              format="int64"),
        "otpCount": s("integer", "OTPs detected during the call. The signal that "
                      "turns a nuisance call into a fraud in progress: a caller who "
                      "has had three OTPs read out is not selling anything.",
                      format="int32"),
        "narrative": s("string", "One-line copy for the alert card, composed by BEFE. "
                       "FSC sends no user-facing text, and the three places that would "
                       "otherwise invent it (app, notification, history) would each "
                       "word it differently.",
                       example="Mom is on a call flagged as fraud - 3 OTPs were read out"),
        "capturedData": s("string", "Whatever FSC captured for the call window - "
                          "keywords, bank name, amount. Passed through verbatim as an "
                          "OPAQUE STRING: FSC v2.2 publishes no schema for it, so BEFE "
                          "does not parse it and neither should the app. Open item F-3."),
        "availableActions": {
            "type": "array", "items": s("string", "", enum=ACTIONS),
            "description": "The actions that will succeed right now, given the alert "
                           "state, the caller's role and what the downstream can "
                           "actually do. The UI should offer exactly these buttons. "
                           "Anything outside this list returns 409 SH-40904 or 501 "
                           "SH-50101 - which is why the list exists: it moves the "
                           "'which action is valid' question out of the request body "
                           "and onto the server, where the state lives."},
        "actionsTaken": {"type": "array", "items": {"$ref": "#/definitions/ResponderAction"},
                         "description": "What responders have already done, newest "
                                        "first. Empty on a fresh alert."},
        "unread": s("boolean", "True when the calling member has not opened this "
                    "alert yet. BEFE-held; drives the badge."),
        "startedAt": s("string", "When the alert was raised.", format="date-time"),
        "lastUpdatedOn": s("string", "When FSC last updated the alert.", format="date-time"),
    },
    "required": ["alertId", "memberMsisdn", "alertType", "status", "callActive",
                 "availableActions"]}

D["FraudAlertListData"] = {
    "type": "object", "title": "FraudAlertListData",
    "description": "The live alerts, plus how soon to ask again.",
    "properties": {
        "alerts": {"type": "array", "items": {"$ref": "#/definitions/FraudAlert"},
                   "description": "Matching alerts, newest first. Exactly one element "
                                  "when `alertId` was supplied; empty when nothing is "
                                  "live - an empty array, never null."},
        "activeCount": s("integer", "Alerts with status Active. Matches the fraud "
                         "share of Layer-1's `activeAlertsCount`.", format="int32"),
        "pollAfterSeconds": s("integer", "How long to wait before reading again: 5 "
                              "while a call is active, 60 when alerts are open but no "
                              "call is up, 0 when nothing is live (stop polling and "
                              "wait for a push). Sent because the alternative is every "
                              "handset choosing its own interval and the busiest "
                              "screen in the app polling hardest.", format="int32"),
    },
    "required": ["alerts", "pollAfterSeconds"]}

D["FraudActionData"] = {
    "type": "object", "title": "FraudActionData",
    "description": "What the action did.",
    "properties": {
        "alertId": s("string", "The alert acted on."),
        "action": s("string", "Echo of the action performed.", enum=ACTIONS),
        "outcome": s("string", "APPLIED, or RECORDED_ONLY when FSC stored the action "
                     "but nothing downstream acts on it yet.",
                     enum=["APPLIED", "RECORDED_ONLY"]),
        "status": s("string", "The alert's state after the action.",
                    enum=["Active", "Warned", "Ended", "Safe"]),
        "availableActions": {"type": "array", "items": s("string", "", enum=ACTIONS),
                             "description": "What is still possible, so the UI can "
                                            "re-render without a second read."},
        "memberNotified": s("boolean", "Whether the member was actually sent "
                            "something. False for MARK_SAFE, which is a responder-side "
                            "judgement and deliberately silent."),
    },
    "required": ["alertId", "action", "outcome", "status"]}

D["FraudReadData"] = {
    "type": "object", "title": "FraudReadData",
    "description": "Result of marking alerts read.",
    "properties": {
        "marked": {"type": "array", "items": s("string", ""),
                   "description": "Alert ids now marked read for the caller."},
        "unknown": {"type": "array", "items": s("string", ""),
                    "description": "Ids that matched no live alert. Reported rather "
                                   "than failing the call: an id that has aged out is "
                                   "not an error worth losing the other nine over - "
                                   "`status` is PARTIAL when this is non-empty."},
        "unreadRemaining": s("integer", "Unread alerts still left for the caller.",
                             format="int32"),
    },
    "required": ["marked", "unreadRemaining"]}

D["FraudAlertListApiResponse"] = envelope("FraudAlertListApiResponse",
                                          "FraudAlertListData", "")
D["FraudActionApiResponse"] = envelope("FraudActionApiResponse", "FraudActionData", "")
D["FraudReadApiResponse"] = envelope("FraudReadApiResponse", "FraudReadData", "")

# ----------------------------------------------------------------- requests ---
D["FraudActionRequest"] = strict("FraudActionRequest",
    "The responder action. `alertId` is in the path, not here - every action "
    "targets an alert that already exists, because alerts are raised by the "
    "network and never created by the app. That is why this body has no "
    "conditionally-required id and no field that applies to only some actions.",
    {"action": s("string",
                 "What to do. WARN sends the member a warning they see during the "
                 "call. NOTIFY_MEMBER sends a notification without the responder's "
                 "words - use it when there is nothing to add. MARK_SAFE closes the "
                 "alert as a false positive and tells nobody. END_CALL and "
                 "BLOCK_NUMBER are accepted by the contract but have no downstream "
                 "effect yet (501 SH-50101) - check `availableActions` before "
                 "offering them.",
                 enum=ACTIONS),
     "message": s("string", "[WARN] The warning text. Ignored by every other "
                  "action, and the only field here that is action-specific, so it "
                  "is documented rather than enforced by a second schema.",
                  maxLength=280)},
    ["action"])

D["FraudReadRequest"] = strict("FraudReadRequest",
    "Alerts to mark read for the calling member. A list, because the hub marks "
    "everything on screen read at once and one call per alert would be a burst "
    "of writes every time somebody opens a tab.",
    {"alertIds": {"type": "array", "items": s("string", ""), "minItems": 1,
                  "description": "Ids to mark read. Unknown ids come back in "
                                 "`unknown` instead of failing the call."}},
    ["alertIds"])

# ------------------------------------------------------------------ examples ---
EX_LIST = {
    "data": {
        "alerts": [{
            "alertId": "SPM-88213", "familyId": "FAM1024", "membershipId": "M002",
            "memberMsisdn": "98100*****2", "memberDisplayName": "Mom",
            "callerMsisdn": "+9144*****77", "alertType": "OTP", "riskLevel": "HIGH",
            "status": "Active", "callActive": True, "callTimerSeconds": 184,
            "otpCount": 3,
            "narrative": "Mom is on a call flagged as fraud - 3 OTPs were read out",
            "capturedData": "keywords=bank,blocked,urgent; bank=HDFC",
            "availableActions": ["WARN", "NOTIFY_MEMBER", "MARK_SAFE"],
            "actionsTaken": [], "unread": True,
            "startedAt": "2026-12-08T13:39:00Z",
            "lastUpdatedOn": "2026-12-08T13:42:04Z"
        }, {
            "alertId": "SPM-88197", "familyId": "FAM1024", "membershipId": "M003",
            "memberMsisdn": "98100*****3", "memberDisplayName": "Dad",
            "callerMsisdn": "+9180*****12", "alertType": "SPAM", "riskLevel": "LOW",
            "status": "Warned", "callActive": False, "callTimerSeconds": 46,
            "otpCount": 0,
            "narrative": "Dad got a spam call - you sent him a warning",
            "capturedData": None,
            "availableActions": ["MARK_SAFE"],
            "actionsTaken": [{"action": "WARN", "byMsisdn": "98100*****1",
                              "byDisplayName": "Vaibhav",
                              "at": "2026-12-08T11:02:10Z",
                              "message": "Don't share any OTP", "outcome": "APPLIED"}],
            "unread": False,
            "startedAt": "2026-12-08T11:01:12Z",
            "lastUpdatedOn": "2026-12-08T11:02:10Z"
        }],
        "activeCount": 1, "pollAfterSeconds": 5},
    "traceId": "dajkkl_12373", "status": "SUCCESS",
    "message": "Fraud alerts fetched successfully", "errors": None, "statusCode": 200}

EX_ACTION = {
    "data": {"alertId": "SPM-88213", "action": "WARN", "outcome": "APPLIED",
             "status": "Warned",
             "availableActions": ["NOTIFY_MEMBER", "MARK_SAFE"],
             "memberNotified": True},
    "traceId": "dajkkl_12374", "status": "SUCCESS",
    "message": "Warning sent to the member", "errors": None, "statusCode": 200}

EX_READ = {
    "data": {"marked": ["SPM-88213", "SPM-88197"], "unknown": [], "unreadRemaining": 0},
    "traceId": "dajkkl_12375", "status": "SUCCESS",
    "message": "Alerts marked read", "errors": None, "statusCode": 200}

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
        "Downstream: " + FSC_FETCH + ", plus UCM for names and the circle's "
        "responder list, which FSC does not return.",
    "parameters": [P_TRACE, P_FAMILY,
                   {"name": "alertId", "in": "query", "required": False, "type": "string",
                    "description": "Return just this alert, in a one-element array."},
                   {"name": "msisdn", "in": "query", "required": False, "type": "string",
                    "description": "Only alerts for this member."},
                   {"name": "status", "in": "query", "required": False, "type": "string",
                    "enum": ["Active", "Warned", "Ended", "Safe"],
                    "description": "Only alerts in this state. Omit for everything "
                                   "live, which is the normal case."}],
    "responses": dict({"200": {
        "description": "Live alerts for the circle.",
        "schema": {"$ref": "#/definitions/FraudAlertListApiResponse"},
        "headers": {"Cache-Control": {"type": "string",
                                      "description": "Always `no-store`."}},
        "examples": {"application/json": EX_LIST}}}, **err_responses(ALL_READ))}}

P["/fraud-alerts/{alertId}/actions"] = {"post": {
    "tags": ["Fraud alerts"],
    "summary": "Record a responder action on one alert (warn, notify, mark safe).",
    "operationId": "actOnFraudAlert",
    "description":
        "**Responders only.** FSC performs no actor authorisation - it accepts any "
        "`responderMsisdn` sent to it - so BEFE checks the caller is a responder or "
        "admin in the circle before calling downstream, and returns 403 SH-40302 "
        "otherwise. Without that check any member could warn, silence or block on "
        "another member's behalf.\n\n"
        "**Ask `availableActions` first.** The read tells you which actions are "
        "valid for the alert's current state; this endpoint returns 409 SH-40904 for "
        "anything else, and 501 SH-50101 for the two actions with no downstream "
        "capability yet. The response repeats `availableActions` so the screen can "
        "re-render without a second read.\n\n"
        "**Not idempotent, deliberately.** Two WARNs send two warnings, because the "
        "second one is a real decision a responder made. Send `Idempotency-Key` to "
        "make a retry safe; within the key's 24-hour window the stored result is "
        "returned instead of warning the member twice.\n\n"
        "Downstream: " + FSC_ACTION + " with the caller resolved to "
        "`responderMsisdn`.",
    "parameters": [P_TRACE,
                   {"name": "Idempotency-Key", "in": "header", "required": False,
                    "type": "string",
                    "description": "Opaque key, max 64 chars. Replays the stored "
                                   "result for 24 hours instead of acting twice."},
                   {"name": "alertId", "in": "path", "required": True, "type": "string",
                    "description": "The alert to act on."},
                   P_FAMILY,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/FraudActionRequest"}}],
    "responses": dict({"200": {
        "description": "Action recorded. `outcome` says whether anything downstream "
                       "acted on it.",
        "schema": {"$ref": "#/definitions/FraudActionApiResponse"},
        "examples": {"application/json": EX_ACTION}}}, **err_responses(ALL_WRITE))}}

P["/fraud-alerts/read"] = {"post": {
    "tags": ["Fraud alerts"],
    "summary": "Mark alerts read for the calling member (badge state).",
    "operationId": "markFraudAlertsRead",
    "description":
        "Clears the unread badge for the caller only - it is per-viewer state, not a "
        "property of the alert, so one responder reading an alert does not clear it "
        "for the rest of the circle.\n\n"
        "Entirely BEFE state: FSC has no concept of read or unread. Notifying nobody "
        "and changing no alert, this is the one write here that needs no responder "
        "check - any member of the circle may mark their own view read.\n\n"
        "Unknown or aged-out ids come back in `unknown` with `status: PARTIAL` rather "
        "than failing the call.",
    "parameters": [P_TRACE, P_FAMILY,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/FraudReadRequest"}}],
    "responses": dict({"200": {
        "description": "Marked. PARTIAL when some ids were unknown.",
        "schema": {"$ref": "#/definitions/FraudReadApiResponse"},
        "examples": {"application/json": EX_READ}}},
        **err_responses(ALL_READ - {"SH-40403"}))}}

# -------------------------------------------------------------- description ---
DESC = """App-facing BEFE for the Airtel Family Safety fraud / spam call alerts.
App -> Channel BE (Guardian) -> FSC fraud APIs (`/fsc`), with UCM for names and
the circle's responder list.

Three operations: read the live alerts, act on one as a responder, mark them
read. Every response is wrapped in `{data, traceId, status, message, errors,
statusCode}`.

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
member joins the circle or first enables the feature. `callerMsisdn` and
`memberMsisdn` are always masked and are never written to a log in full.

## What BEFE adds that FSC does not return

`membershipId` (FSC returns only MSISDNs), display names and relations, the
`narrative` line, `availableActions`, `actionsTaken` (FSC keeps no action log),
`unread`, `pollAfterSeconds`, and the responder check that FSC does not perform.

## Open items

* **F-1 `END_CALL` has no downstream.** FSC records it; nothing ends the call.
  Ending a third party's live call also needs a network capability and a consent
  basis neither spec establishes. Returns 501 SH-50101 and is left out of
  `availableActions` until both exist.
* **F-2 `BLOCK_NUMBER` has no downstream.** Same shape: recorded, not applied.
  Real blocking needs a network or DND blocklist integration.
* **F-3 `capturedData` has no schema.** A free-text string carrying keywords,
  bank names and amounts. Passed through opaque; needs a published schema from
  the FSC team before anything parses it.
* **F-4 FSC returns no action log.** `SpamAlertInfo` carries only the current
  `status`, so BEFE keeps its own log to show who warned whom and when. Better
  as a downstream field.
* **F-5 `WARN` and `NOTIFY_MEMBER` overlap.** FSC distinguishes them; the
  product difference (a responder's own words vs a stock notification) needs
  confirming, or one of them should go.
* **F-6 `otpCount` provenance.** Detecting that an OTP was read out during a
  call is on-device work. Which component reports it, and over which API, is not
  in FSC v2.2.
* **F-7 No push contract.** The alert is useless if the circle learns about it
  by polling. `POST /api/v1/alarm/incoming` looks like the intended carrier but
  no `alarmType` for fraud is documented.
* **F-8 502 is `SH-50302` here**, matching Layer-1 and Layer-2, while the
  Protection BEFE uses `SH-50303` for the same condition. One of the two should
  move; this spec follows the FSC-fronting pair.

Wiring, sequence diagrams and the HLD/LLD live beside this spec, not in it:
`BEFE-FraudAlert-API-Contract-Confluence.md`, `BEFE-FraudAlert-HLD-LLD.md`, and
`FSC-v2.2-BEFE-Impact-Analysis.md` for the Layer-1 / Layer-2 delta."""

SPEC = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Fraud Alert API",
             "version": "1.0", "description": DESC},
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
