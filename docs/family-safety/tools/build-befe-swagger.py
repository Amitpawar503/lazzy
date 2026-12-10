import json

import os
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "befe-swagger.json")

# ---------- envelope helpers (identical to L1/L2/L3 v1.0) ----------
def api_wrap(title, data_ref):
    return {"type": "object", "title": title, "description": "Standard BEFE response envelope", "properties": {
        "data": {"$ref": "#/definitions/" + data_ref},
        "traceId": {"type": "string", "description": "End-to-end trace id (echoes X-Request-Id)."},
        "status": {"type": "string", "description": "Overall outcome of the request.",
                   "enum": ["SUCCESS", "FAILURE", "PARTIAL"]},
        "message": {"type": "string", "description": "Human-readable summary."},
        "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"},
                   "description": "Errors, or null on success."},
        "statusCode": {"type": "integer", "format": "int32", "description": "HTTP status code."},
    }, "required": ["status", "statusCode"]}

def ok_env(data, msg, status="SUCCESS"):
    return {"data": data, "traceId": "a1f2c3d4-5e6f", "status": status, "message": msg,
            "errors": None, "statusCode": 200}

def err(code, msg, httpcode, field=None):
    return {"data": None, "traceId": "a1f2c3d4-5e6f", "status": "FAILURE", "message": msg,
            "errors": [{"code": code, "message": msg, "field": field}], "statusCode": httpcode}

def errors(extra=None, drop=None):
    base = {
        "400": ("SH-40001", "Validation failed - missing or invalid parameter"),
        "401": ("SH-40101", "Missing or invalid authentication token"),
        "403": ("SH-40301", "Caller may not manage this member (UCM may-manage check failed)"),
        "404": ("SH-40401", "Circle or member not found"),
        "429": ("SH-42901", "Too many requests - per-MSISDN rate limit; retry after backoff"),
        "500": ("SH-50000", "Unexpected error occurred"),
        "502": ("SH-50303", "Whalebone call failed"),
        "504": ("SH-50401", "Downstream service timed out"),
    }
    if extra:
        base.update(extra)
    for d in (drop or []):
        base.pop(d, None)
    return {http: {"description": m, "schema": {"$ref": "#/definitions/ErrorResponse"},
                   "examples": {"application/json": err(c, m, int(http),
                                                        "action" if http == "400" else None)}}
            for http, (c, m) in base.items()}

def ok(desc, ref, example, headers=None):
    r = {"200": {"description": desc, "schema": {"$ref": "#/definitions/" + ref},
                 "examples": {"application/json": example}}}
    if headers:
        r["200"]["headers"] = headers
    return r

# ---------- vocabularies ----------
# `feature` is a property/enum, never a URL segment. Everything a feature exposes is carried as a
# generic list of settings, so a new feature or control needs no contract change.
FEATURES_ENUM = ["DEVICE_SAFETY", "PARENTAL_CONTROL", "AD_BLOCKING"]   # the `feature` property
SETTING_TYPES = ["TOGGLE", "SELECT", "MULTISELECT", "SCHEDULE"]        # generic UI control kinds
FEAT_STATUS   = ["ACTIVE", "BLOCKED", "NOT_CONFIGURED", "DISABLED", "UNKNOWN"]
INACTIVITY    = ["INSUFFICIENT_PERMISSIONS", "CONTENT_FILTER_NOT_CONFIGURED", "APP_FILTER_NOT_CONFIGURED",
                 "DNS_NOT_RUNNING", "VPN_NOT_ALLOWED", "ACCESSIBILITY_NOT_RUNNING", "APP_NOT_PAIRED",
                 "SERVICE_DISABLED", "CONSENT_PENDING", "UNKNOWN"]
CONSENT       = ["NOT_REQUIRED", "NOT_REQUESTED", "PENDING", "ACCEPTED", "DECLINED", "EXPIRED"]
RELATIONSHIP  = ["SELF", "SPOUSE", "SON", "DAUGHTER", "PARENT", "OTHER"]
SOURCE        = ["SUMMARY_API", "DEVICE_APIS", "MIXED"]
ACT_CAT       = ["THREATS", "SCAM_LINKS", "CONTENT", "ADS"]
THREAT_TYPES  = ["MALWARE", "PHISHING", "C_AND_C", "SPAM", "BLACKLIST", "CRYPTOMINING", "DGA", "UNKNOWN"]
CATEGORIES    = ["ADULT_CONTENT", "GAMBLING", "VIOLENCE_AND_WEAPONS", "DRUGS_AND_ALCOHOL",
                 "SOCIAL_MEDIA", "GAMES_AND_STREAMING", "MALWARE_AND_SCAM_SITES"]
DAYS          = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

spec = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Protection API",
             "version": "4.0"},
    "host": "guardian.airtel.com",
    "basePath": "/befe/fsc",
    "schemes": ["https"],
    "consumes": ["application/json"],
    "produces": ["application/json"],
    "tags": [
        {"name": "Protection - overview", "description": "Family dashboard: every member at a glance"},
        {"name": "Protection - status", "description": "One member's status and settings"},
        {"name": "Protection - settings", "description": "Change a member's settings"},
        {"name": "Protection - activity", "description": "Blocked activity and counts"},
        {"name": "Protection - consent", "description": "Ask a member to consent to a feature"},
        {"name": "Protection - lists", "description": "Family allow / deny website lists"},
        {"name": "Protection - pairing", "description": "Whalebone app pairing token"},
    ],
    "securityDefinitions": {"bearerAuth": {"type": "apiKey", "name": "Authorization", "in": "header",
                                           "description": "Bearer <token>"}},
    "security": [{"bearerAuth": []}],
    "paths": {}, "definitions": {},
}
D = spec["definitions"]
P = spec["paths"]

# ================= shared params =================
P_TRACE = {"name": "X-Request-Id", "in": "header", "required": False, "type": "string",
           "description": "Caller-supplied trace id; echoed back as `traceId`."}
P_IDEM = {"name": "X-Idempotency-Key", "in": "header", "required": False, "type": "string",
          "description": "Replay guard for writes; a repeat with the same key returns the first result."}
P_INM = {"name": "If-None-Match", "in": "header", "required": False, "type": "string",
         "description": "ETag from a previous read; returns 304 if nothing changed."}
P_MEMBER_REQ = {"name": "membershipId", "in": "query", "required": True, "type": "string",
                "description": "The member to read."}
P_MEMBER_OPT = {"name": "membershipId", "in": "query", "required": False, "type": "string",
                "description": "Member to scope to; omit for the whole family."}
P_FEATURE_Q = {"name": "feature", "in": "query", "required": False, "type": "string", "enum": FEATURES_ENUM,
               "description": "Feature to return; omit for all features."}

# ================= 1. GET /v1/protection/family-overview =================
EX_OVERVIEW = ok_env({
    "familyId": "FAM1024", "source": "SUMMARY_API", "catalogueVersion": "2026-11-28",
    "generatedAt": "2026-12-10T11:02:00+05:30",
    "members": [
        {"membershipId": "MEM-0001", "name": "Vaibhav", "msisdn": "9198123XXXXX", "relationship": "SELF",
         "provisioned": True, "billable": True, "features": [
            {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "status": "ACTIVE",
             "blockedCount30d": 8},
            {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": False, "status": "DISABLED",
             "blockedCount30d": 0},
            {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "status": "DISABLED",
             "blockedCount30d": 0}]},
        {"membershipId": "MEM-0002", "name": "Riya", "msisdn": "9198123XXXXX", "relationship": "DAUGHTER",
         "provisioned": True, "billable": True, "features": [
            {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "status": "ACTIVE",
             "blockedCount30d": 14},
            {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": True, "status": "ACTIVE",
             "blockedCount30d": 27},
            {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "status": "DISABLED",
             "blockedCount30d": 0}]},
    ]}, "Family overview fetched")

P["/v1/protection/family-overview"] = {"get": {
    "tags": ["Protection - overview"],
    "summary": "Family dashboard - every member and which features are on",
    "operationId": "getFamilyOverview",
    "description": (
        "The dashboard read: all members, and for each the on/off state and status of every feature. "
        "Flat and compact for easy binding.\n\n"
        "**Downstream:** one call - the Whalebone Summary API when live (`source: SUMMARY_API`), else the "
        "device-tags fallback (`source: DEVICE_APIS`), which gives on/off but leaves `status: UNKNOWN`. "
        "Per-member settings are not read here; open a member to load them."),
    "parameters": [P_INM, P_TRACE],
    "responses": dict(
        ok("Family overview", "FamilyOverviewApiResponse", EX_OVERVIEW,
           headers={"ETag": {"type": "string", "description": "Strong validator for If-None-Match."},
                    "Cache-Control": {"type": "string", "description": "private, max-age=30"}}),
        **{"304": {"description": "Not modified - the ETag still matches."}},
        **errors(),
    )}}

# ================= 2. GET /v1/protection/member-status =================
EX_STATUS = ok_env({
    "familyId": "FAM1024", "membershipId": "MEM-0002", "name": "Riya", "msisdn": "9198123XXXXX",
    "relationship": "DAUGHTER", "provisioned": True, "billable": True,
    "catalogueVersion": "2026-11-28", "generatedAt": "2026-12-10T11:04:00+05:30",
    "features": [
        {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "status": "ACTIVE",
         "inactivityReason": None, "blockedCount30d": 14,
         "consent": {"status": "ACCEPTED", "requestedAt": "2026-10-13T09:10:00+05:30",
                     "respondedAt": "2026-10-13T09:14:00+05:30"},
         "settings": [
             {"key": "malware", "label": "Malware", "type": "TOGGLE", "value": True,
              "options": None, "editable": True, "group": "threats"},
             {"key": "phishing", "label": "Phishing", "type": "TOGGLE", "value": True,
              "options": None, "editable": True, "group": "threats"}]},
        {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": True, "status": "ACTIVE",
         "inactivityReason": None, "blockedCount30d": 27,
         "consent": {"status": "ACCEPTED", "requestedAt": "2026-10-16T18:00:00+05:30",
                     "respondedAt": "2026-10-16T18:02:00+05:30"},
         "settings": [
             {"key": "adult-content", "label": "Adult content", "type": "TOGGLE", "value": True,
              "options": None, "editable": True, "group": "categories"},
             {"key": "social-media", "label": "Social media", "type": "TOGGLE", "value": False,
              "options": None, "editable": True, "group": "categories"},
             {"key": "blocked-apps", "label": "Blocked apps", "type": "MULTISELECT", "value": ["tiktok"],
              "options": [{"key": "tiktok", "label": "TikTok", "iconUrl": "https://cdn.airtel.in/apps/tiktok.png"},
                          {"key": "instagram", "label": "Instagram", "iconUrl": "https://cdn.airtel.in/apps/instagram.png"}],
              "editable": True, "group": "apps"},
             {"key": "schedule", "label": "Blocking schedule", "type": "SCHEDULE",
              "value": [{"category": "games-and-streaming", "days": ["MON", "TUE", "WED", "THU", "FRI"],
                         "startTime": "20:00", "endTime": "23:00"}],
              "options": None, "editable": True, "group": "schedule"}]},
        {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "status": "DISABLED",
         "inactivityReason": "SERVICE_DISABLED", "blockedCount30d": 0,
         "consent": {"status": "NOT_REQUESTED", "requestedAt": None, "respondedAt": None},
         "settings": []},
    ]}, "Member status fetched")

P["/v1/protection/member-status"] = {"get": {
    "tags": ["Protection - status"],
    "summary": "One member's status and settings",
    "operationId": "getMemberStatus",
    "description": (
        "Everything behind a member's protection screen: per feature the on/off state, live status, and a "
        "generic `settings[]` list the UI renders by each item's `type`. Pass `feature` to return just one.\n\n"
        "**Downstream:** per requested feature, BEFE reads the matching Whalebone object "
        "(`/filter`, `/applications`, `/scheduled-filter`) and maps it into `settings[]`. Calls run in "
        "parallel."),
    "parameters": [P_MEMBER_REQ, P_FEATURE_Q, P_INM, P_TRACE],
    "responses": dict(
        ok("Member status and settings", "MemberStatusApiResponse", EX_STATUS,
           headers={"ETag": {"type": "string", "description": "Strong validator for If-None-Match."}}),
        **{"304": {"description": "Not modified - the ETag still matches."}},
        **errors(extra={"404": ("SH-40402", "Member is not provisioned at Whalebone yet")}),
    )}}

# ================= 3. PUT /v1/protection/member-settings =================
EX_WRITE = {"data": {"catalogueVersion": "2026-11-28", "members": [
    {"membershipId": "MEM-0002", "feature": "PARENTAL_CONTROL", "enabled": True,
     "provisionedNow": False, "billableNow": True, "results": [
        {"target": "social-media", "status": "APPLIED", "message": "Blocked", "errorCode": None},
        {"target": "blocked-apps", "status": "APPLIED", "message": "1 app blocked", "errorCode": None},
        {"target": "schedule", "status": "FAILED",
         "message": "Whalebone rejected the schedule: start/end must be whole hours",
         "errorCode": "SH-50303"}]}]},
    "traceId": "a1f2c3d4-5e6f", "status": "PARTIAL", "message": "2 of 3 changes applied",
    "errors": None, "statusCode": 200}

P["/v1/protection/member-settings"] = {"put": {
    "tags": ["Protection - settings"],
    "summary": "Change a member's settings for one feature",
    "operationId": "updateMemberSettings",
    "description": (
        "Turns a feature on or off and/or changes its settings, for one or more members. The body mirrors "
        "the read: `feature`, optional `enabled`, and a generic `settings[]` of `{key, value}`. Send only "
        "what changes.\n\n"
        "**Downstream:** BEFE groups the keys by Whalebone object, reads each, merges the change and writes "
        "it back (so unsent items are untouched), provisioning the device first if a feature is being "
        "enabled. Nothing is rolled back, so `status` can be `PARTIAL` and every change reports its own "
        "`results[]` entry."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The members, the feature, and the on/off state and settings to change.",
                    "schema": {"$ref": "#/definitions/MemberSettingsRequest"}}],
    "responses": dict(
        ok("Applied. `status` is PARTIAL when some changes failed - read results[].",
           "MemberSettingsApiResponse", EX_WRITE),
        **errors(extra={
            "400": ("SH-40001", "Validation failed - unknown feature or setting key, bad value, or an "
                                "unexpected field"),
            "404": ("SH-40402", "Member is not provisioned and the call enables nothing"),
            "409": ("SH-40902", "Family device limit reached"),
            "412": ("SH-41201", "Consent not accepted - call consent-request, then retry once accepted")}),
    )}}

# ================= 4. GET /v1/protection/blocked-activity =================
EX_ACT = ok_env({"familyId": "FAM1024", "membershipId": "MEM-0002",
    "range": {"days": 30, "from": "2026-11-10T00:00:00+05:30", "to": "2026-12-10T11:30:00+05:30",
              "granularity": "ROLLING_DAYS"},
    "counts": {"total": 44, "threats": 14, "scamLinks": 3, "content": 27, "ads": 0,
               "byCategory": [{"key": "GAMBLING", "count": 18}, {"key": "SOCIAL_MEDIA", "count": 9}],
               "byApp": [{"key": "tiktok", "count": 5}]},
    "events": [
        {"eventId": "ev-91023", "category": "THREATS", "occurredAt": "2026-12-06T19:44:00+05:30",
         "domain": "parcel-fee-refund.top", "threatType": "PHISHING", "contentCategory": None,
         "appId": None, "sourceChannel": None, "outcome": "BLOCKED", "blockedBy": None,
         "isThreat": True, "narrative": "Tried to charge her card for a fake parcel fee", "seen": False},
        {"eventId": "ev-91031", "category": "CONTENT", "occurredAt": "2026-12-06T21:10:00+05:30",
         "domain": "casino.example", "threatType": None, "contentCategory": "GAMBLING",
         "appId": None, "sourceChannel": None, "outcome": "BYPASSED",
         "blockedBy": ["CONTENT_TYPE"], "isThreat": False, "narrative": None, "seen": False}],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ=="}, "Activity fetched")

P["/v1/protection/blocked-activity"] = {"get": {
    "tags": ["Protection - activity"],
    "summary": "Blocked activity and counts",
    "operationId": "getBlockedActivity",
    "description": (
        "One feed of blocked activity - threats, scam links, blocked content and blocked ads - with counts, "
        "for a member or the whole family. Use `feature` and `category` to filter and `countsOnly=true` for "
        "just the badge counts.\n\n"
        "**Downstream:** BEFE normalises four Whalebone sources (`/events`, `/urlevents`, `/content/search`, "
        "`/content/stats`) into one shape. Content and ad events return `501 SH-50100` until those endpoints "
        "ship; threats and scam links work now."),
    "parameters": [P_MEMBER_OPT, P_FEATURE_Q,
        {"name": "category", "in": "query", "required": False, "type": "array",
         "collectionFormat": "multi", "items": {"type": "string", "enum": ACT_CAT},
         "description": "Filter by category; omit for all four."},
        {"name": "days", "in": "query", "required": False, "type": "integer", "default": 30,
         "maximum": 90, "description": "Rolling window in days; Whalebone caps history at 90."},
        {"name": "countsOnly", "in": "query", "required": False, "type": "boolean", "default": False,
         "description": "Return counts without the event list."},
        {"name": "limit", "in": "query", "required": False, "type": "integer", "default": 50, "maximum": 200,
         "description": "Max events per page. Default 50, max 200."},
        {"name": "cursor", "in": "query", "required": False, "type": "string",
         "description": "Opaque cursor from `nextCursor`."},
        P_TRACE],
    "responses": dict(
        ok("Activity and counts", "ActivityApiResponse", EX_ACT),
        **errors(extra={"501": ("SH-50100", "Content and ad data is not available yet - the Whalebone "
                                            "content endpoints are due 2026-12-18; threats and scam links "
                                            "are unaffected")}),
    )}}

# ================= 5. POST /v1/protection/consent-request =================
EX_CONSENT = ok_env({"results": [
    {"membershipId": "MEM-0003", "feature": "DEVICE_SAFETY", "consentStatus": "PENDING",
     "requestedAt": "2026-12-10T11:20:00+05:30", "expiresAt": "2026-12-17T11:20:00+05:30",
     "message": "Request sent to the member's phone", "errorCode": None},
    {"membershipId": "MEM-0002", "feature": "DEVICE_SAFETY", "consentStatus": "ACCEPTED",
     "requestedAt": None, "expiresAt": None,
     "message": "Already accepted - no request sent", "errorCode": None}]},
    "Consent requests sent")

P["/v1/protection/consent-request"] = {"post": {
    "tags": ["Protection - consent"],
    "summary": "Ask a member to consent to a feature",
    "operationId": "requestConsent",
    "description": (
        "Sends a consent request to each member's phone. Nothing is enabled and nothing becomes billable "
        "until the member accepts - no Whalebone call is made here.\n\n"
        "Call this when a settings write returns `412 SH-41201`. A member who has already accepted returns "
        "`ACCEPTED` with no new request; the admin's own device returns `NOT_REQUIRED`. Requests expire "
        "after 7 days."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The members to ask and the features to request consent for.",
                    "schema": {"$ref": "#/definitions/ConsentRequest"}}],
    "responses": dict(
        ok("Per member and feature: the consent state after the call", "ConsentApiResponse", EX_CONSENT),
        **errors(extra={"400": ("SH-40001", "Validation failed - unknown member or feature, or an "
                                            "unexpected field")}),
    )}}

# ================= 6. POST /v1/protection/website-lists =================
EX_LISTS = ok_env({"familyId": "FAM1024", "scope": "FAMILY",
    "appliesTo": "Every member of the family - Whalebone has no per-member list",
    "allow": [{"domain": "khanacademy.org", "addedAt": "2026-11-02T08:00:00+05:30",
               "addedByMembershipId": "MEM-0001"}],
    "deny": [{"domain": "teenpatti-gold.co", "addedAt": "2026-11-20T21:30:00+05:30",
              "addedByMembershipId": "MEM-0001"}]}, "Lists updated")

P["/v1/protection/website-lists"] = {"post": {
    "tags": ["Protection - lists"],
    "summary": "Update the family allow / deny website list (admin only)",
    "operationId": "updateWebsiteLists",
    "description": (
        "Adds or removes domains on the family allow/deny list. Each entry is `{domain, listed}` - "
        "`listed: true` adds, `false` removes - and BEFE merges onto the current list.\n\n"
        "**Downstream:** Whalebone keeps one `/whitelist` and `/blacklist` per family with no per-member "
        "scope, so the list applies to everyone and only the family admin may change it; the response "
        "states `appliesTo`."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "Domains to add or remove, each as `{domain, listed}`.",
                    "schema": {"$ref": "#/definitions/ListsWriteRequest"}}],
    "responses": dict(
        ok("The complete lists after the change", "ListsApiResponse", EX_LISTS),
        **errors(extra={"400": ("SH-40001", "Validation failed - malformed domain, or an unexpected field"),
                        "403": ("SH-40301", "Only the family admin may change the lists"),
                        "409": ("SH-40903", "Domain is already on the other list")}),
    )}}

# ================= 7. POST /v1/protection/device-pairing =================
EX_PAIR = ok_env({"membershipId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
    "pairingToken": "wb-pair-7f3a9c2e-single-use", "expiresAt": "2026-12-10T11:45:00+05:30",
    "previousTokenInvalidated": True}, "Pairing token issued")

P["/v1/protection/device-pairing"] = {"post": {
    "tags": ["Protection - pairing"],
    "summary": "Issue or revoke the app pairing token",
    "operationId": "updateDevicePairing",
    "description": (
        "Pairs or unpairs the member's device with Whalebone.\n\n"
        "- `PAIR` returns a short-lived, single-use token for the app; the Whalebone API key never reaches "
        "the handset. A second `PAIR` invalidates the previous token.\n"
        "- `UNPAIR` revokes pairing. On-device features then report inactive via `inactivityReason`."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The member and whether to `PAIR` or `UNPAIR`.",
                    "schema": {"$ref": "#/definitions/PairingRequest"}}],
    "responses": dict(
        ok("Pairing token issued or revoked", "PairingApiResponse", EX_PAIR),
        **errors(extra={"404": ("SH-40402", "Member is not provisioned at Whalebone - enable a feature first")}),
    )}}

# ================= definitions =================
def s(t, d=None, **kw):
    o = {"type": t}
    if d: o["description"] = d
    o.update(kw); return o

def strict(title, desc, props, required):
    return {"type": "object", "title": title, "description": desc, "properties": props,
            "required": required, "additionalProperties": False}

# ---------- shared ----------
D["ApiError"] = {"type": "object", "properties": {
    "code": s("string", "Machine-readable error code (SH-xxxxx).", example="SH-40301"),
    "message": s("string", "Human-readable error message."),
    "field": s("string", "Offending field, when the error is about one.")},
    "required": ["code", "message"]}
D["ErrorResponse"] = {"type": "object", "properties": {
    "data": {"type": "object", "description": "Always null on failure."},
    "traceId": s("string", "End-to-end trace id (echoes X-Request-Id)."),
    "status": s("string", "Always FAILURE for an error.", enum=["FAILURE"]),
    "message": s("string", "Summary of what went wrong."),
    "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"}, "description": "One entry per error."},
    "statusCode": s("integer", "HTTP status code.", format="int32")},
    "required": ["status", "statusCode", "errors"]}

D["Consent"] = {"type": "object", "description": "Consent state for one feature.",
    "properties": {"status": s("string", "Current consent state.", enum=CONSENT),
                   "requestedAt": s("string", "When consent was requested, else null.", format="date-time"),
                   "respondedAt": s("string", "When the member responded, else null.", format="date-time")},
    "required": ["status"]}

# ---------- generic settings model ----------
D["SettingOption"] = {"type": "object", "title": "SettingOption",
    "description": "One choice for a SELECT or MULTISELECT setting.",
    "properties": {
        "key": s("string", "Stable id of the option.", example="tiktok"),
        "label": s("string", "Display label.", example="TikTok"),
        "iconUrl": s("string", "Optional icon URL.")},
    "required": ["key", "label"]}

D["SettingItem"] = {"type": "object", "title": "SettingItem",
    "description": "One control the UI renders by `type` and binds to `value`.",
    "properties": {
        "key": s("string", "Stable id of the setting; what a write sends back.", example="malware"),
        "label": s("string", "Display label.", example="Malware"),
        "type": s("string", "UI control kind, which fixes the shape of `value`.", enum=SETTING_TYPES),
        "value": {"description": "Current value: boolean for TOGGLE, string for SELECT, array of option "
                                 "keys for MULTISELECT, array of schedule entries for SCHEDULE."},
        "options": {"type": "array", "items": {"$ref": "#/definitions/SettingOption"},
                    "description": "Choices for SELECT / MULTISELECT; null otherwise."},
        "editable": s("boolean", "False when the control is read-only."),
        "group": s("string", "Optional UI grouping, e.g. threats or categories.")},
    "required": ["key", "label", "type", "value"]}

D["FeatureSettings"] = {"type": "object", "title": "FeatureSettings",
    "description": "One feature's state plus its generic settings list.",
    "properties": {
        "feature": s("string", "Which feature.", enum=FEATURES_ENUM),
        "label": s("string", "Display name of the feature.", example="Device Safety"),
        "enabled": s("boolean", "True when the feature is turned on."),
        "status": s("string", "Live state: ACTIVE, BLOCKED, NOT_CONFIGURED, DISABLED or UNKNOWN.",
                    enum=FEAT_STATUS),
        "inactivityReason": s("string", "Why the feature is not ACTIVE; null when ACTIVE.", enum=INACTIVITY),
        "blockedCount30d": s("integer", "Blocks in the last 30 days, or null if not counted."),
        "consent": {"$ref": "#/definitions/Consent"},
        "settings": {"type": "array", "items": {"$ref": "#/definitions/SettingItem"},
                     "description": "The feature's controls; empty when the feature is off."}},
    "required": ["feature", "label", "enabled", "status", "consent", "settings"]}

D["FeatureSummary"] = {"type": "object", "title": "FeatureSummary",
    "description": "Compact per-feature state for the dashboard.",
    "properties": {
        "feature": s("string", "Which feature.", enum=FEATURES_ENUM),
        "label": s("string", "Display name of the feature.", example="Device Safety"),
        "enabled": s("boolean", "True when the feature is turned on."),
        "status": s("string", "Live state of the feature.", enum=FEAT_STATUS),
        "blockedCount30d": s("integer", "Blocks in the last 30 days, or null if not counted.")},
    "required": ["feature", "label", "enabled", "status"]}

# ---------- overview ----------
D["OverviewMember"] = {"type": "object", "title": "OverviewMember",
    "description": "One member on the dashboard.",
    "properties": {
        "membershipId": s("string", "The member's id."),
        "name": s("string", "Member name from UCM."),
        "msisdn": s("string", "Member MSISDN, masked per PII policy."),
        "relationship": s("string", "Relationship to the family admin.", enum=RELATIONSHIP),
        "provisioned": s("boolean", "True when a Whalebone device exists for the member."),
        "billable": s("boolean", "True when the member is billable at Whalebone."),
        "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureSummary"},
                     "description": "One summary per feature."}},
    "required": ["membershipId", "name", "msisdn", "relationship", "provisioned", "billable", "features"]}

D["FamilyOverviewData"] = {"type": "object", "title": "FamilyOverviewData",
    "properties": {
        "familyId": s("string", "Whalebone subscription id for the family."),
        "source": s("string", "Which downstream path served this read.", enum=SOURCE),
        "catalogueVersion": s("string", "Version of the category/app catalogues."),
        "generatedAt": s("string", "When this response was built.", format="date-time"),
        "members": {"type": "array", "items": {"$ref": "#/definitions/OverviewMember"},
                    "description": "One entry per family member."}},
    "required": ["familyId", "source", "generatedAt", "members"]}
D["FamilyOverviewApiResponse"] = api_wrap("FamilyOverviewApiResponse", "FamilyOverviewData")

# ---------- member status ----------
D["MemberStatusData"] = {"type": "object", "title": "MemberStatusData",
    "properties": {
        "familyId": s("string", "Whalebone subscription id for the family."),
        "membershipId": s("string", "The member this status is for."),
        "name": s("string", "Member name from UCM."),
        "msisdn": s("string", "Member MSISDN, masked per PII policy."),
        "relationship": s("string", "Relationship to the family admin.", enum=RELATIONSHIP),
        "provisioned": s("boolean", "True when a Whalebone device exists for the member."),
        "billable": s("boolean", "True when the member is billable at Whalebone."),
        "catalogueVersion": s("string", "Version of the category/app catalogues."),
        "generatedAt": s("string", "When this response was built.", format="date-time"),
        "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureSettings"},
                     "description": "One entry per feature requested."}},
    "required": ["familyId", "membershipId", "name", "msisdn", "relationship", "provisioned", "billable",
                 "generatedAt", "features"]}
D["MemberStatusApiResponse"] = api_wrap("MemberStatusApiResponse", "MemberStatusData")

# ---------- settings write ----------
D["SettingWrite"] = strict("SettingWrite",
    "One setting change: the setting's key and its new value.",
    {"key": s("string", "Setting key from the read's settings[].", example="social-media"),
     "value": {"description": "New value, matching the setting's type (boolean, string, array of keys, "
                              "or array of schedule entries)."}},
    ["key", "value"])

D["MemberSettingsRequest"] = strict("MemberSettingsRequest",
    "Change one feature for one or more members: turn it on/off and/or change its settings.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string", "A member id."),
        "description": "Members to apply this change to; at least one. The caller must manage each."},
     "feature": s("string", "Which feature to change.", enum=FEATURES_ENUM),
     "enabled": s("boolean", "Turn the feature on (true) or off (false). Omit to leave it as is."),
     "settings": {"type": "array", "items": {"$ref": "#/definitions/SettingWrite"},
                  "description": "Setting changes; send only what changes. Omit to change nothing."}},
    ["membershipIds", "feature"])

D["WriteResult"] = {"type": "object", "title": "WriteResult", "properties": {
    "target": s("string", "What this outcome is about: a setting key, or FEATURE for the on/off change.",
                example="social-media"),
    "status": s("string", "APPLIED = changed; UNCHANGED = already in that state; FAILED = see errorCode.",
                enum=["APPLIED", "UNCHANGED", "FAILED"]),
    "message": s("string", "Human-readable outcome."),
    "errorCode": s("string", "Error code when status is FAILED, else null.")},
    "required": ["target", "status", "message"]}

D["MemberWriteOutcome"] = {"type": "object", "title": "MemberWriteOutcome", "properties": {
    "membershipId": s("string", "The member this outcome is for."),
    "feature": s("string", "The feature that was changed.", enum=FEATURES_ENUM),
    "enabled": s("boolean", "The feature's on/off state after the call."),
    "provisionedNow": s("boolean", "True when this call created the member's Whalebone device."),
    "billableNow": s("boolean", "Billing state after the call."),
    "results": {"type": "array", "items": {"$ref": "#/definitions/WriteResult"},
                "description": "One entry per change applied for this member."}},
    "required": ["membershipId", "feature", "provisionedNow", "billableNow", "results"]}

D["MemberSettingsData"] = {"type": "object", "title": "MemberSettingsData", "properties": {
    "catalogueVersion": s("string", "Version of the category/app catalogues."),
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberWriteOutcome"},
                "description": "One entry per member in the request."}},
    "required": ["catalogueVersion", "members"]}
D["MemberSettingsApiResponse"] = api_wrap("MemberSettingsApiResponse", "MemberSettingsData")

# ---------- activity ----------
D["CountByKey"] = {"type": "object", "title": "CountByKey", "properties": {
    "key": s("string", "Content category or app id.", example="GAMBLING"),
    "count": s("integer", "Number of blocks for this key.")},
    "required": ["key", "count"]}
D["ActivityCounts"] = {"type": "object", "properties": {
    "total": s("integer", "Total blocked events in range."),
    "threats": s("integer", "Blocked dangerous-website events."),
    "scamLinks": s("integer", "Blocked scam-link events."),
    "content": s("integer", "Blocked content events."),
    "ads": s("integer", "Blocked ad events; null until the content endpoints ship."),
    "byCategory": {"type": "array", "items": {"$ref": "#/definitions/CountByKey"},
                   "description": "Counts per content category, highest first."},
    "byApp": {"type": "array", "items": {"$ref": "#/definitions/CountByKey"},
              "description": "Counts per app, highest first."}},
    "required": ["total", "threats", "scamLinks", "content", "ads", "byCategory", "byApp"]}
D["ActivityRange"] = {"type": "object", "properties": {
    "days": s("integer", "Size of the window in days."),
    "from": s("string", "Start of the window.", format="date-time"),
    "to": s("string", "End of the window.", format="date-time"),
    "granularity": s("string", "ROLLING_DAYS for a rolling window, CALENDAR for a calendar range.",
                     enum=["ROLLING_DAYS", "CALENDAR"])},
    "required": ["days", "from", "to", "granularity"]}
D["ActivityEvent"] = {"type": "object", "properties": {
    "eventId": s("string", "Unique id for the event."),
    "category": s("string", "Which feed the event belongs to.", enum=ACT_CAT),
    "occurredAt": s("string", "When the event happened.", format="date-time"),
    "domain": s("string", "The domain involved."),
    "threatType": s("string", "Threat type, for threat and scam-link events.", enum=THREAT_TYPES),
    "contentCategory": s("string", "Content category, for content events.", enum=CATEGORIES),
    "appId": s("string", "App id, for app-related events."),
    "sourceChannel": s("string", "Where a scam link arrived; UNKNOWN until available.",
                       enum=["SMS", "WHATSAPP", "BROWSER", "EMAIL", "UNKNOWN"]),
    "outcome": s("string", "BLOCKED = request stopped; BYPASSED = a blocked domain was let through.",
                 enum=["BLOCKED", "BYPASSED"]),
    "blockedBy": {"type": "array", "items": s("string", "What the domain matched.",
                                              enum=["CONTENT_TYPE", "APP", "DENY_LIST"]),
                  "description": "Why it was blocked: content type, app, or the deny list."},
    "isThreat": s("boolean", "True when the domain was also blocked as a security threat."),
    "narrative": s("string", "Plain-language 'what it tried', or null when none."),
    "seen": s("boolean", "True when the user has seen this alert.")},
    "required": ["eventId", "category", "occurredAt", "domain", "outcome", "isThreat", "seen"]}
D["ActivityData"] = {"type": "object", "properties": {
    "familyId": s("string", "Family this activity is for."),
    "membershipId": s("string", "Member this activity is for, when member-scoped."),
    "range": {"$ref": "#/definitions/ActivityRange"},
    "counts": {"$ref": "#/definitions/ActivityCounts"},
    "events": {"type": "array", "items": {"$ref": "#/definitions/ActivityEvent"},
               "description": "The blocked events in range."},
    "nextCursor": s("string", "Cursor for the next page, or null when there is no more.")},
    "required": ["familyId", "range", "counts", "events"]}
D["ActivityApiResponse"] = api_wrap("ActivityApiResponse", "ActivityData")

# ---------- consent ----------
D["ConsentRequest"] = strict("ConsentRequest",
    "Which members to ask, and for which features.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string", "A member id."),
        "description": "Members to ask; at least one. The caller must manage each."},
     "features": {"type": "array", "minItems": 1, "items": s("string", "A feature.", enum=FEATURES_ENUM),
        "description": "Features to request consent for; at least one."}},
    ["membershipIds", "features"])
D["ConsentResult"] = {"type": "object", "title": "ConsentResult", "properties": {
    "membershipId": s("string", "The member this result is for."),
    "feature": s("string", "Which feature this consent covers.", enum=FEATURES_ENUM),
    "consentStatus": s("string", "Consent state after the call.", enum=CONSENT),
    "requestedAt": s("string", "When the request was sent, or null if none was needed.", format="date-time"),
    "expiresAt": s("string", "When the request expires (7 days), or null.", format="date-time"),
    "message": s("string", "Human-readable outcome for this entry."),
    "errorCode": s("string", "Error code when this entry failed, else null.")},
    "required": ["membershipId", "feature", "consentStatus", "message"]}
D["ConsentData"] = {"type": "object", "title": "ConsentData", "properties": {
    "results": {"type": "array", "items": {"$ref": "#/definitions/ConsentResult"},
                "description": "One entry per member x feature requested."}},
    "required": ["results"]}
D["ConsentApiResponse"] = api_wrap("ConsentApiResponse", "ConsentData")

# ---------- website lists ----------
D["DomainToggle"] = strict("DomainToggle",
    "Desired list membership of one domain.",
    {"domain": s("string", "Bare domain, no scheme or path.", example="khanacademy.org"),
     "listed": s("boolean", "true puts it on the list, false takes it off.")},
    ["domain", "listed"])
D["ListsWriteRequest"] = strict("ListsWriteRequest",
    "Family allow/deny list changes; merged onto the current lists.",
    {"allow": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
               "description": "Always-allowed domains to add or remove."},
     "deny": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
              "description": "Always-blocked domains to add or remove."}},
    [])
D["ListEntry"] = {"type": "object", "properties": {
    "domain": s("string", "The listed domain."),
    "addedAt": s("string", "When the domain was added.", format="date-time"),
    "addedByMembershipId": s("string", "Member who added the domain.")},
    "required": ["domain", "addedAt", "addedByMembershipId"]}
D["ListsData"] = {"type": "object", "title": "ListsData", "properties": {
    "familyId": s("string", "The family the lists belong to."),
    "scope": s("string", "Always FAMILY - the list has no per-member scope.", enum=["FAMILY"]),
    "appliesTo": s("string", "Human-readable statement of who the list applies to."),
    "allow": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
              "description": "Always-allowed domains."},
    "deny": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
             "description": "Always-blocked domains."}},
    "required": ["familyId", "scope", "appliesTo", "allow", "deny"]}
D["ListsApiResponse"] = api_wrap("ListsApiResponse", "ListsData")

# ---------- pairing ----------
D["PairingRequest"] = strict("PairingRequest",
    "Pair or unpair exactly one member's app.",
    {"membershipId": s("string", "The member whose app is being paired."),
     "action": s("string", "PAIR issues a single-use token; UNPAIR revokes pairing.", enum=["PAIR", "UNPAIR"])},
    ["membershipId", "action"])
D["PairingData"] = {"type": "object", "properties": {
    "membershipId": s("string", "The member this result is for."),
    "action": s("string", "The action performed.", enum=["PAIR", "UNPAIR"]),
    "status": s("string", "ISSUED for a new token, REVOKED after unpair.", enum=["ISSUED", "REVOKED"]),
    "pairingToken": s("string", "Single-use, short-lived token for the app; null on UNPAIR."),
    "expiresAt": s("string", "When the token expires, or null.", format="date-time"),
    "previousTokenInvalidated": s("boolean", "True when an earlier token was superseded.")},
    "required": ["membershipId", "action", "status"]}
D["PairingApiResponse"] = api_wrap("PairingApiResponse", "PairingData")

# ---------- nullability, derived from the examples ----------
# Swagger 2.0 has no `nullable` keyword, so a field documented in prose as "null when ..." is
# typed `{"type":"string"}` and a strict generated client rejects the very response the API sends.
# Every field an example shows as null is marked `x-nullable: true` here - the extension
# swagger-codegen, openapi-generator, NSwag and swagger-ui all understand - so clients emit a
# nullable type. Deriving it from the examples rather than by hand means a future example carrying a
# null cannot silently reintroduce the mismatch.

def _resolve(sch):
    while "$ref" in sch:
        sch = spec["definitions"][sch["$ref"].split("/")[-1]]
    return sch

NULLED = set()

def mark_nullable(sch, inst, trail=""):
    if sch is None or inst is None:
        return
    sch = _resolve(sch)
    if isinstance(inst, dict):
        props = sch.get("properties", {})
        for k, v in inst.items():
            if k not in props:
                continue
            target = props[k]
            if v is None:
                # mark on the concrete schema, so every use of a shared definition agrees
                _resolve(target)["x-nullable"] = True if "$ref" in target else None
                target["x-nullable"] = True
                NULLED.add((trail or "root") + "." + k)
            else:
                mark_nullable(target, v, (trail + "." + k).lstrip("."))
    elif isinstance(inst, list):
        items = sch.get("items")
        for el in inst:
            mark_nullable(items, el, trail + "[]")

for _path, _ops in spec["paths"].items():
    for _m, _op in _ops.items():
        for _code, _resp in _op.get("responses", {}).items():
            _ref = (_resp.get("schema") or {}).get("$ref")
            if not _ref:
                continue
            for _name, _ex in (_resp.get("examples") or {}).items():
                mark_nullable({"$ref": _ref}, _ex)

# tidy: the helper can leave an explicit None on a $ref wrapper; drop those
def _clean(node):
    if isinstance(node, dict):
        if node.get("x-nullable") is None and "x-nullable" in node:
            del node["x-nullable"]
        for v in node.values():
            _clean(v)
    elif isinstance(node, list):
        for v in node:
            _clean(v)
_clean(spec)

json.dump(spec, open(OUT, "w"), indent=2, ensure_ascii=False)
print("x-nullable marked on %d field paths" % len(NULLED))
ops = sum(len(v) for v in P.values())
print("paths:", len(P), "ops:", ops, "defs:", len(D))
print("wrote", OUT)
# integrity: every $ref resolves
import re
txt = open(OUT).read()
refs = set(re.findall(r'"#/definitions/([A-Za-z]+)"', txt))
missing = refs - set(D)
print("unresolved refs:", missing or "none")
