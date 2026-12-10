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
# generic list of settings, so a new feature or control needs no contract change. The UI renders
# each setting by its `group`, so a new control only needs a new group value, not a new field.
FEATURES_ENUM = ["DEVICE_SAFETY", "PARENTAL_CONTROL", "AD_BLOCKING"]   # the `feature` property
SETTING_GROUPS = ["threats", "content-filter", "apps", "schedule", "allowlist", "ads"]  # drives rendering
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
        {"name": "Protection - settings", "description": "Change members' settings"},
        {"name": "Protection - activity", "description": "Blocked activity and counts"},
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
P_MEMBER_REQ = {"name": "memberId", "in": "query", "required": True, "type": "string",
                "description": "The member to read."}
P_MEMBER_OPT = {"name": "memberId", "in": "query", "required": False, "type": "string",
                "description": "Member to scope to; omit for the whole family."}
P_FEATURE_Q = {"name": "feature", "in": "query", "required": False, "type": "string", "enum": FEATURES_ENUM,
               "description": "Feature to return; omit for all features."}
P_FAMILY_OPT = {"name": "familyId", "in": "query", "required": False, "type": "string",
                "description": "Family (circle) to read; defaults to the authenticated admin's family."}

# ================= 1. GET /v1/protection/family-overview =================
EX_OVERVIEW = ok_env({
    "familyId": "FAM1024", "source": "SUMMARY_API",
    "members": [
        {"memberId": "MEM-0001", "name": "Vaibhav", "msisdn": "9198123XXXXX", "relationship": "SELF",
         "features": [
            {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "blockedCount": 8},
            {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": False, "blockedCount": 0},
            {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "blockedCount": 0}]},
        {"memberId": "MEM-0002", "name": "Riya", "msisdn": "9198123XXXXX", "relationship": "DAUGHTER",
         "features": [
            {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "blockedCount": 14},
            {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": True, "blockedCount": 27},
            {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "blockedCount": 0}]},
    ]}, "Family overview fetched")

P["/v1/protection/family-overview"] = {"get": {
    "tags": ["Protection - overview"],
    "summary": "Family dashboard - every member and which features are on",
    "operationId": "getFamilyOverview",
    "description": (
        "The dashboard read: all members, and for each the on/off state of every feature with its "
        "30-day blocked count. Flat and compact for easy binding.\n\n"
        "**Downstream:** one call - the Whalebone Summary API when live (`source: SUMMARY_API`), else "
        "`GET /management/subscriptions/{familyId}/devices` (`source: DEVICE_APIS`), which gives each "
        "member's device tags (so on/off). Per-member settings are not read here; open a member to load "
        "them.\n\n"
        "The family (circle) is resolved from the authenticated admin, or pass `familyId` to pick one "
        "explicitly; either way it is echoed back as `familyId`."),
    "parameters": [P_FAMILY_OPT, P_INM, P_TRACE],
    "responses": dict(
        ok("Family overview", "FamilyOverviewApiResponse", EX_OVERVIEW,
           headers={"ETag": {"type": "string", "description": "Strong validator for If-None-Match."},
                    "Cache-Control": {"type": "string", "description": "private, max-age=30"}}),
        **{"304": {"description": "Not modified - the ETag still matches."}},
        **errors(),
    )}}

# ================= 2. GET /v1/protection/member-status =================
EX_STATUS = ok_env({
    "familyId": "FAM1024", "source": "DEVICE_APIS",
    "members": [
        {"memberId": "MEM-0002", "msisdn": "9198123XXXXX", "relationship": "DAUGHTER", "features": [
            {"feature": "DEVICE_SAFETY", "label": "Device Safety", "enabled": True, "blockedCount": 14,
             "settings": [
                {"key": "malware", "label": "Malware", "group": "threats", "isEnabled": True, "options": None},
                {"key": "phishing", "label": "Phishing", "group": "threats", "isEnabled": True, "options": None},
                {"key": "cryptomining", "label": "Cryptomining", "group": "threats", "isEnabled": False,
                 "options": None},
                {"key": "c-and-c", "label": "Command & control", "group": "threats", "isEnabled": True,
                 "options": None}]},
            {"feature": "PARENTAL_CONTROL", "label": "Parental Control", "enabled": True, "blockedCount": 27,
             "settings": [
                {"key": "adult-content", "label": "Adult content", "group": "content-filter",
                 "isEnabled": True, "options": None},
                {"key": "gambling", "label": "Gambling", "group": "content-filter", "isEnabled": True,
                 "options": None},
                {"key": "social-media", "label": "Social media", "group": "content-filter",
                 "isEnabled": False, "options": None},
                {"key": "games-and-streaming", "label": "Games and streaming", "group": "content-filter",
                 "isEnabled": True, "options": None},
                {"key": "blocked-apps", "label": "Blocked apps", "group": "apps", "isEnabled": ["tiktok"],
                 "options": [{"key": "tiktok", "label": "TikTok", "iconUrl": "https://cdn.airtel.in/apps/tiktok.png"},
                             {"key": "instagram", "label": "Instagram",
                              "iconUrl": "https://cdn.airtel.in/apps/instagram.png"}]},
                {"key": "schedule", "label": "Blocking schedule", "group": "schedule", "options": None,
                 "isEnabled": [{"category": "games-and-streaming", "days": ["MON", "TUE", "WED", "THU", "FRI"],
                                "startTime": "20:00", "endTime": "23:00"}]}]},
            {"feature": "AD_BLOCKING", "label": "Ad Blocking", "enabled": False, "blockedCount": 0,
             "settings": [
                {"key": "advertisement", "label": "Advertisement", "group": "ads", "isEnabled": False,
                 "options": None}]}]}]}, "Member status fetched")

P["/v1/protection/member-status"] = {"get": {
    "tags": ["Protection - status"],
    "summary": "One member's status and settings",
    "operationId": "getMemberStatus",
    "description": (
        "Everything behind a member's protection screen, in the same `{familyId, source, members[]}` shape "
        "as the dashboard but with one member and that member's full settings. Per feature: the on/off state "
        "and a generic `settings[]` list the UI renders by each item's `group`. Pass `feature` to return "
        "just one.\n\n"
        "**Downstream:** per requested feature, BEFE reads the matching Whalebone object and maps it into "
        "`settings[]` - `GET …/filter` (`threats[]` + `contents[]`), `GET …/applications`, "
        "`GET …/scheduled-filter`. Calls run in parallel."),
    "parameters": [P_MEMBER_REQ, P_FEATURE_Q, P_INM, P_TRACE],
    "responses": dict(
        ok("Member status and settings", "MemberStatusApiResponse", EX_STATUS,
           headers={"ETag": {"type": "string", "description": "Strong validator for If-None-Match."}}),
        **{"304": {"description": "Not modified - the ETag still matches."}},
        **errors(extra={"404": ("SH-40402", "Member is not provisioned at Whalebone yet")}),
    )}}

# ================= 3. POST /v1/protection/member-settings =================
EX_WRITE = {"data": {"members": [
    {"memberId": "MEM-0002", "featureName": "PARENTAL_CONTROL", "enabled": True,
     "provisionedNow": False, "billableNow": True, "results": [
        {"target": "FEATURE", "status": "APPLIED", "message": "Parental Control enabled", "errorCode": None},
        {"target": "social-media", "status": "APPLIED", "message": "Blocked", "errorCode": None},
        {"target": "blocked-apps", "status": "APPLIED", "message": "1 app blocked", "errorCode": None},
        {"target": "schedule", "status": "FAILED",
         "message": "Whalebone rejected the schedule: start/end must be whole hours",
         "errorCode": "SH-50303"}]}]},
    "traceId": "a1f2c3d4-5e6f", "status": "PARTIAL", "message": "3 of 4 changes applied",
    "errors": None, "statusCode": 200}

P["/v1/protection/member-settings"] = {"post": {
    "tags": ["Protection - settings"],
    "summary": "Change settings for one or more members",
    "operationId": "updateMemberSettings",
    "description": (
        "Turns features on/off and/or changes their settings, for one or more members in one call. The body "
        "is `{familyId, members:[{memberId, features:[{featureName, enabled?, settings:[{key, isEnabled}]}]}]}` "
        "- send only what changes.\n\n"
        "**Downstream:** per feature BEFE groups the setting keys by Whalebone object, reads each, merges the "
        "change and writes it back (so unsent items are untouched), provisioning the device "
        "(`POST /management/devices`) first if a feature is being enabled. Nothing is rolled back, so `status` "
        "can be `PARTIAL` and every change reports its own `results[]` entry.\n\n"
        "**Billing:** enabling a feature provisions the device and starts billing. Turning every feature off "
        "leaves the device provisioned and **still billable** - only removing the member stops billing."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The family, the members, and per member the features and settings to change.",
                    "schema": {"$ref": "#/definitions/MemberSettingsRequest"}}],
    "responses": dict(
        ok("Applied. `status` is PARTIAL when some changes failed - read results[].",
           "MemberSettingsApiResponse", EX_WRITE),
        **errors(extra={
            "400": ("SH-40001", "Validation failed - unknown feature or setting key, bad value, or an "
                                "unexpected field"),
            "404": ("SH-40402", "A member is not provisioned and the call enables nothing"),
            "409": ("SH-40902", "Family device limit reached (Whalebone TOO_MANY_RECORDS)")}),
    )}}

# ================= 4. GET /v1/protection/blocked-activity =================
EX_ACT = ok_env({"familyId": "FAM1024", "source": "DEVICE_APIS",
    "range": {"days": 30, "from": "2026-11-10T00:00:00+05:30", "to": "2026-12-10T11:30:00+05:30",
              "granularity": "ROLLING_DAYS"},
    "members": [
        {"memberId": "MEM-0002",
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
             "blockedBy": ["CONTENT_TYPE"], "isThreat": False, "narrative": None, "seen": False}]}],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ=="}, "Activity fetched")

P["/v1/protection/blocked-activity"] = {"get": {
    "tags": ["Protection - activity"],
    "summary": "Blocked activity and counts",
    "operationId": "getBlockedActivity",
    "description": (
        "Blocked activity - threats, scam links, blocked content and blocked ads - grouped per member in the "
        "same `{familyId, source, members[]}` shape as the dashboard, each member carrying its own `counts` "
        "and `events[]`. Scope to one member with `memberId`, and use `feature` and `category` to filter or "
        "`countsOnly=true` for just the badge counts.\n\n"
        "**Downstream:** BEFE normalises four Whalebone sources - `GET /events/search` (dangerous websites), "
        "`GET /urlevents/search` (scam links), `GET /content/search` and `GET /content/stats` (content and "
        "ads) - into one shape. Those two content endpoints are not live yet, so `category=CONTENT|ADS` "
        "returns `501 SH-50100`; threats and scam links work now."),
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

# ================= 5. POST /v1/protection/website-lists =================
EX_LISTS = ok_env({"familyId": "FAM1024", "scope": "FAMILY",
    "appliesTo": "Every member of the family - Whalebone has no per-member list",
    "allow": [{"domain": "khanacademy.org", "addedAt": "2026-11-02T08:00:00+05:30",
               "addedByMemberId": "MEM-0001"}],
    "deny": [{"domain": "teenpatti-gold.co", "addedAt": "2026-11-20T21:30:00+05:30",
              "addedByMemberId": "MEM-0001"}]}, "Lists updated")

P["/v1/protection/website-lists"] = {"post": {
    "tags": ["Protection - lists"],
    "summary": "Update the family allow / deny website list (admin only)",
    "operationId": "updateWebsiteLists",
    "description": (
        "Adds or removes domains on the family allow/deny list. The body carries `familyId`, the acting "
        "`memberId`, and `allow`/`deny` entries of `{domain, listed}` - `listed: true` adds, `false` removes "
        "- which BEFE merges onto the current list.\n\n"
        "**Downstream:** Whalebone keeps one `/whitelist` and `/blacklist` per family (`{domains:[…]}`, full "
        "replacement) with no per-member scope, so the list applies to everyone and only the family admin "
        "may change it; BEFE reads each list, applies the delta and writes the complete list back. The "
        "response states `appliesTo`."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The family, the acting member, and the domains to add or remove.",
                    "schema": {"$ref": "#/definitions/ListsWriteRequest"}}],
    "responses": dict(
        ok("The complete lists after the change", "ListsApiResponse", EX_LISTS),
        **errors(extra={"400": ("SH-40001", "Validation failed - malformed domain, or an unexpected field"),
                        "403": ("SH-40301", "Only the family admin may change the lists"),
                        "409": ("SH-40903", "Domain is already on the other list")}),
    )}}

# ================= 6. POST /v1/protection/device-pairing =================
EX_PAIR = ok_env({"memberId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
    "pairingToken": "wb-pair-7f3a9c2e-single-use", "expiresAt": "2026-12-10T11:45:00+05:30",
    "previousTokenInvalidated": True}, "Pairing token issued")

P["/v1/protection/device-pairing"] = {"post": {
    "tags": ["Protection - pairing"],
    "summary": "Issue or revoke the app pairing token",
    "operationId": "updateDevicePairing",
    "description": (
        "Pairs or unpairs the member's device with Whalebone.\n\n"
        "- `PAIR` calls `POST /management/devices/{msisdn}/pair-app` and returns the single-use "
        "`pairing_response.token` as `pairingToken`; the Whalebone API key never reaches the handset. A "
        "second `PAIR` invalidates the previous token.\n"
        "- `UNPAIR` calls `POST …/unpair-app`. On-device features then report as not enabled."),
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

# ---------- generic settings model ----------
D["SettingOption"] = {"type": "object", "title": "SettingOption",
    "description": "One choice for an `apps` multi-select setting.",
    "properties": {
        "key": s("string", "Stable id of the option.", example="tiktok"),
        "label": s("string", "Display label.", example="TikTok"),
        "iconUrl": s("string", "Optional icon URL.")},
    "required": ["key", "label"]}

D["SettingItem"] = {"type": "object", "title": "SettingItem",
    "description": ("One control. The UI renders it by `group`: `schedule` -> a list of time windows, "
                    "`apps` -> a multi-select driven by `options`, every other group -> a simple on/off "
                    "toggle."),
    "properties": {
        "key": s("string", "Stable id of the setting; what a write sends back.", example="malware"),
        "label": s("string", "Display label.", example="Malware"),
        "group": s("string", "Which control group this belongs to; drives how the UI renders it.",
                   enum=SETTING_GROUPS),
        "isEnabled": {"description": "Current state, by `group`: a toggle group -> boolean; `apps` -> array "
                                     "of selected option keys; `schedule` -> array of windows "
                                     "`{category, days:[MON..SUN], startTime:\"HH:00\", endTime:\"HH:00\"}` "
                                     "(Whalebone needs whole-hour start/end)."},
        "options": {"type": "array", "items": {"$ref": "#/definitions/SettingOption"},
                    "description": "Choices for the `apps` multi-select; null for toggles and schedules."}},
    "required": ["key", "label", "group", "isEnabled"]}

D["FeatureSettings"] = {"type": "object", "title": "FeatureSettings",
    "description": "One feature's state plus its generic settings list.",
    "properties": {
        "feature": s("string", "Which feature.", enum=FEATURES_ENUM),
        "label": s("string", "Display name of the feature.", example="Device Safety"),
        "enabled": s("boolean", "True when the feature is turned on."),
        "blockedCount": s("integer", "Blocks in the last 30 days, or null if not counted."),
        "settings": {"type": "array", "items": {"$ref": "#/definitions/SettingItem"},
                     "description": "The feature's controls; empty when the feature is off."}},
    "required": ["feature", "label", "enabled", "settings"]}

D["FeatureSummary"] = {"type": "object", "title": "FeatureSummary",
    "description": "Compact per-feature state for the dashboard.",
    "properties": {
        "feature": s("string", "Which feature.", enum=FEATURES_ENUM),
        "label": s("string", "Display name of the feature.", example="Device Safety"),
        "enabled": s("boolean", "True when the feature is turned on."),
        "blockedCount": s("integer", "Blocks in the last 30 days, or null if not counted.")},
    "required": ["feature", "label", "enabled"]}

# ---------- overview ----------
D["OverviewMember"] = {"type": "object", "title": "OverviewMember",
    "description": "One member on the dashboard.",
    "properties": {
        "memberId": s("string", "The member's id."),
        "name": s("string", "Member name from UCM."),
        "msisdn": s("string", "Member MSISDN, masked per PII policy."),
        "relationship": s("string", "Relationship to the family admin.", enum=RELATIONSHIP),
        "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureSummary"},
                     "description": "One summary per feature."}},
    "required": ["memberId", "name", "msisdn", "relationship", "features"]}

D["FamilyOverviewData"] = {"type": "object", "title": "FamilyOverviewData",
    "properties": {
        "familyId": s("string", "Whalebone subscription id for the family."),
        "source": s("string", "Which downstream path served this read.", enum=SOURCE),
        "members": {"type": "array", "items": {"$ref": "#/definitions/OverviewMember"},
                    "description": "One entry per family member."}},
    "required": ["familyId", "source", "members"]}
D["FamilyOverviewApiResponse"] = api_wrap("FamilyOverviewApiResponse", "FamilyOverviewData")

# ---------- member status ----------
D["MemberStatusMember"] = {"type": "object", "title": "MemberStatusMember",
    "description": "One member with that member's full per-feature settings.",
    "properties": {
        "memberId": s("string", "The member this status is for."),
        "msisdn": s("string", "Member MSISDN, masked per PII policy."),
        "relationship": s("string", "Relationship to the family admin.", enum=RELATIONSHIP),
        "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureSettings"},
                     "description": "One entry per feature requested."}},
    "required": ["memberId", "msisdn", "relationship", "features"]}

D["MemberStatusData"] = {"type": "object", "title": "MemberStatusData",
    "properties": {
        "familyId": s("string", "Whalebone subscription id for the family."),
        "source": s("string", "Which downstream path served this read.", enum=SOURCE),
        "members": {"type": "array", "items": {"$ref": "#/definitions/MemberStatusMember"},
                    "description": "The requested member (one entry)."}},
    "required": ["familyId", "source", "members"]}
D["MemberStatusApiResponse"] = api_wrap("MemberStatusApiResponse", "MemberStatusData")

# ---------- settings write ----------
D["SettingWrite"] = strict("SettingWrite",
    "One setting change: the setting's key and its new state.",
    {"key": s("string", "Setting key from the read's settings[].", example="social-media"),
     "isEnabled": {"description": "New state, matching the setting's group (boolean, array of option keys, "
                                  "or array of schedule windows)."}},
    ["key", "isEnabled"])

D["FeatureSettingsWrite"] = strict("FeatureSettingsWrite",
    "Changes to one feature: turn it on/off and/or change its settings.",
    {"featureName": s("string", "Which feature to change.", enum=FEATURES_ENUM),
     "enabled": s("boolean", "Turn the feature on (true) or off (false). Omit to leave it as is."),
     "settings": {"type": "array", "items": {"$ref": "#/definitions/SettingWrite"},
                  "description": "Setting changes; send only what changes. Omit to change nothing."}},
    ["featureName"])

D["MemberSettingsEntry"] = strict("MemberSettingsEntry",
    "One member and the feature changes to apply to them.",
    {"memberId": s("string", "The member to apply these changes to. The caller must manage them."),
     "features": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/FeatureSettingsWrite"},
                  "description": "Feature changes for this member; at least one."}},
    ["memberId", "features"])

D["MemberSettingsRequest"] = strict("MemberSettingsRequest",
    "Change settings for one or more members of a family in a single call.",
    {"familyId": s("string", "The family (circle) the members belong to."),
     "members": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/MemberSettingsEntry"},
                 "description": "Members and their changes; at least one."}},
    ["familyId", "members"])
D["MemberSettingsRequest"]["example"] = {
    "familyId": "FAM1024", "members": [
        {"memberId": "MEM-0002", "features": [
            {"featureName": "PARENTAL_CONTROL", "enabled": True, "settings": [
                {"key": "social-media", "isEnabled": True},
                {"key": "blocked-apps", "isEnabled": ["tiktok", "instagram"]},
                {"key": "schedule", "isEnabled": [
                    {"category": "games-and-streaming", "days": ["MON", "TUE", "WED", "THU", "FRI"],
                     "startTime": "20:00", "endTime": "23:00"}]}]}]}]}

D["WriteResult"] = {"type": "object", "title": "WriteResult", "properties": {
    "target": s("string", "What this outcome is about: a setting key, or FEATURE for the on/off change.",
                example="social-media"),
    "status": s("string", "APPLIED = changed; UNCHANGED = already in that state; FAILED = see errorCode.",
                enum=["APPLIED", "UNCHANGED", "FAILED"]),
    "message": s("string", "Human-readable outcome."),
    "errorCode": s("string", "Error code when status is FAILED, else null.")},
    "required": ["target", "status", "message"]}

D["MemberWriteOutcome"] = {"type": "object", "title": "MemberWriteOutcome", "properties": {
    "memberId": s("string", "The member this outcome is for."),
    "featureName": s("string", "The feature that was changed.", enum=FEATURES_ENUM),
    "enabled": s("boolean", "The feature's on/off state after the call."),
    "provisionedNow": s("boolean", "True when this call created the member's Whalebone device."),
    "billableNow": s("boolean", "Billing state after the call."),
    "results": {"type": "array", "items": {"$ref": "#/definitions/WriteResult"},
                "description": "One entry per change applied for this member and feature."}},
    "required": ["memberId", "featureName", "provisionedNow", "billableNow", "results"]}

D["MemberSettingsData"] = {"type": "object", "title": "MemberSettingsData", "properties": {
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberWriteOutcome"},
                "description": "One entry per member-and-feature changed in the request."}},
    "required": ["members"]}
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
D["MemberActivity"] = {"type": "object", "title": "MemberActivity", "properties": {
    "memberId": s("string", "The member this activity is for."),
    "counts": {"$ref": "#/definitions/ActivityCounts"},
    "events": {"type": "array", "items": {"$ref": "#/definitions/ActivityEvent"},
               "description": "The blocked events in range for this member."}},
    "required": ["memberId", "counts", "events"]}
D["ActivityData"] = {"type": "object", "properties": {
    "familyId": s("string", "Family this activity is for."),
    "source": s("string", "Which downstream path served this read.", enum=SOURCE),
    "range": {"$ref": "#/definitions/ActivityRange"},
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberActivity"},
                "description": "One entry per member in scope."},
    "nextCursor": s("string", "Cursor for the next page, or null when there is no more.")},
    "required": ["familyId", "source", "range", "members"]}
D["ActivityApiResponse"] = api_wrap("ActivityApiResponse", "ActivityData")

# ---------- website lists ----------
D["DomainToggle"] = strict("DomainToggle",
    "Desired list membership of one domain.",
    {"domain": s("string", "Bare domain, no scheme or path.", example="khanacademy.org"),
     "listed": s("boolean", "true puts it on the list, false takes it off.")},
    ["domain", "listed"])
D["ListsWriteRequest"] = strict("ListsWriteRequest",
    "Family allow/deny list changes; merged onto the current lists.",
    {"familyId": s("string", "The family (circle) whose lists are changing."),
     "memberId": s("string", "The member making the change (the family admin). Optional."),
     "allow": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
               "description": "Always-allowed domains to add or remove."},
     "deny": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
              "description": "Always-blocked domains to add or remove."}},
    ["familyId"])
D["ListEntry"] = {"type": "object", "properties": {
    "domain": s("string", "The listed domain."),
    "addedAt": s("string", "When the domain was added.", format="date-time"),
    "addedByMemberId": s("string", "Member who added the domain.")},
    "required": ["domain", "addedAt", "addedByMemberId"]}
D["ListsData"] = {"type": "object", "title": "ListsData", "properties": {
    "familyId": s("string", "The family the lists belong to."),
    "scope": s("string", "Always FAMILY (BEFE constant - Whalebone has no per-member list).", enum=["FAMILY"]),
    "appliesTo": s("string", "BEFE-generated statement of who the list applies to; no Whalebone field maps to it."),
    "allow": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
              "description": "Always-allowed domains."},
    "deny": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
             "description": "Always-blocked domains."}},
    "required": ["familyId", "scope", "appliesTo", "allow", "deny"]}
D["ListsApiResponse"] = api_wrap("ListsApiResponse", "ListsData")

# ---------- pairing ----------
D["PairingRequest"] = strict("PairingRequest",
    "Pair or unpair exactly one member's app.",
    {"memberId": s("string", "The member whose app is being paired."),
     "action": s("string", "PAIR issues a single-use token; UNPAIR revokes pairing.", enum=["PAIR", "UNPAIR"])},
    ["memberId", "action"])
D["PairingData"] = {"type": "object", "properties": {
    "memberId": s("string", "The member this result is for."),
    "action": s("string", "The action performed.", enum=["PAIR", "UNPAIR"]),
    "status": s("string", "ISSUED for a new token, REVOKED after unpair.", enum=["ISSUED", "REVOKED"]),
    "pairingToken": s("string", "Single-use, short-lived token for the app; null on UNPAIR."),
    "expiresAt": s("string", "When the token expires, or null.", format="date-time"),
    "previousTokenInvalidated": s("boolean", "True when an earlier token was superseded.")},
    "required": ["memberId", "action", "status"]}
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
