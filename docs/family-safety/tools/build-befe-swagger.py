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
SERVICES   = ["DEVICE_SAFETY", "PARENTAL_CONTROL", "AD_BLOCKING"]
# Normalised from the Summary API's own feature names: dangerous-domains, scam-links,
# content-filter, application-blocking, ad-blocking. SCHEDULE is BEFE-only - Whalebone reports no
# feature status for schedules.
FEATURES   = ["DANGEROUS_DOMAINS", "SCAM_LINKS", "AD_BLOCKING", "CONTENT_FILTER",
              "APPLICATION_BLOCKING", "SCHEDULE"]
FEAT_STATUS = ["ACTIVE", "BLOCKED", "NOT_CONFIGURED", "DISABLED", "UNKNOWN"]
INACTIVITY = ["INSUFFICIENT_PERMISSIONS", "CONTENT_FILTER_NOT_CONFIGURED", "APP_FILTER_NOT_CONFIGURED",
              "DNS_NOT_RUNNING", "VPN_NOT_ALLOWED", "ACCESSIBILITY_NOT_RUNNING", "APP_NOT_PAIRED",
              "SERVICE_DISABLED", "CONSENT_PENDING", "UNKNOWN"]
CATEGORIES = ["ADULT_CONTENT", "GAMBLING", "VIOLENCE_AND_WEAPONS", "DRUGS_AND_ALCOHOL",
              "SOCIAL_MEDIA", "GAMES_AND_STREAMING", "MALWARE_AND_SCAM_SITES"]
CONTENT_TYPES = ["porn", "child-abuse", "gambling", "violence", "terrorism", "racism", "weapons", "drugs",
                 "social-networks", "chat", "games", "audio-video", "advertisement", "tracking",
                 "fakenews", "coinminer", "p2p", "doh", "vpn-proxies", "freemail"]
THREAT_TYPES = ["MALWARE", "PHISHING", "C_AND_C", "SPAM", "BLACKLIST", "CRYPTOMINING", "DGA", "UNKNOWN"]
DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
CONSENT = ["NOT_REQUIRED", "NOT_REQUESTED", "PENDING", "ACCEPTED", "DECLINED", "EXPIRED"]
INCLUDE = ["SERVICES", "FILTER", "APPS", "SCHEDULE", "LISTS"]
ACT_CAT = ["THREATS", "SCAM_LINKS", "CONTENT", "ADS"]

spec = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Protection API",
             "version": "3.1"},
    "host": "guardian.airtel.com",
    "basePath": "/befe/fsc/v1",
    "schemes": ["https"],
    "consumes": ["application/json"],
    "produces": ["application/json"],
    "tags": [
        {"name": "Protection - read", "description": "One aggregate read behind every protection screen"},
        {"name": "Protection - write", "description": "Service toggles and settings writes"},
        {"name": "Protection - lists", "description": "Family allow / deny lists"},
        {"name": "Protection - activity", "description": "Blocked activity and counts"},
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
P_MEMBER_OPT = {"name": "membershipId", "in": "query", "required": False, "type": "string",
                "description": "Target member. Omit for the whole family (view page). Required when "
                               "`include` asks for FILTER, APPS or SCHEDULE."}
P_TRACE = {"name": "X-Request-Id", "in": "header", "required": False, "type": "string",
           "description": "Caller-supplied trace id; echoed back as `traceId`."}
P_IDEM = {"name": "X-Idempotency-Key", "in": "header", "required": False, "type": "string",
          "description": "Replay guard for writes. A repeat with the same key returns the first result "
                         "instead of re-applying it."}

# ================= 1. GET /protection =================
EX_MEMBER_FULL = {
    "membershipId": "MEM-0002", "name": "Riya", "msisdn": "9198123XXXXX",
    "relationship": "DAUGHTER", "provisioned": True, "billable": True,
    "services": [
        {"service": "DEVICE_SAFETY", "enabled": True, "enabledAt": "2026-10-13T09:14:00+05:30",
         "enabledBy": {"membershipId": "MEM-0001", "name": "Vaibhav"},
         "consent": {"status": "ACCEPTED", "requestedAt": "2026-10-13T09:10:00+05:30",
                     "respondedAt": "2026-10-13T09:14:00+05:30"},
         "features": [
             {"feature": "DANGEROUS_DOMAINS", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 14},
             {"feature": "SCAM_LINKS", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 3},
         ]},
        {"service": "PARENTAL_CONTROL", "enabled": True, "enabledAt": "2026-10-16T18:02:00+05:30",
         "enabledBy": {"membershipId": "MEM-0001", "name": "Vaibhav"},
         "consent": {"status": "ACCEPTED", "requestedAt": "2026-10-16T18:00:00+05:30",
                     "respondedAt": "2026-10-16T18:02:00+05:30"},
         "features": [
             {"feature": "CONTENT_FILTER", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 27},
             {"feature": "APPLICATION_BLOCKING", "status": "NOT_CONFIGURED",
              "inactivityReason": "APP_FILTER_NOT_CONFIGURED", "blockedCount30d": 0},
             {"feature": "SCHEDULE", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": None},
         ]},
        {"service": "AD_BLOCKING", "enabled": False, "enabledAt": None, "enabledBy": None,
         "consent": {"status": "NOT_REQUESTED", "requestedAt": None, "respondedAt": None},
         "features": [{"feature": "AD_BLOCKING", "status": "DISABLED",
                       "inactivityReason": "SERVICE_DISABLED", "blockedCount30d": 0}]},
    ],
    "filter": {
        "threats": [{"threatType": "MALWARE", "blocked": True}, {"threatType": "PHISHING", "blocked": True}],
        "categories": [
            {"category": "ADULT_CONTENT", "label": "Adult content", "blocked": True,
             "contentTypes": ["porn", "child-abuse"], "scheduled": False},
            {"category": "GAMES_AND_STREAMING", "label": "Games and streaming", "blocked": True,
             "contentTypes": ["games", "audio-video"], "scheduled": True},
            {"category": "SOCIAL_MEDIA", "label": "Social media", "blocked": False,
             "contentTypes": ["social-networks", "chat"], "scheduled": False},
        ]},
    "apps": {"catalogueVersion": "2026-11-28", "apps": [
        {"appId": "tiktok", "name": "TikTok", "iconUrl": "https://cdn.airtel.in/apps/tiktok.png", "blocked": True},
        {"appId": "instagram", "name": "Instagram", "iconUrl": "https://cdn.airtel.in/apps/instagram.png", "blocked": False},
    ]},
    "schedule": {"entries": [
        {"category": "GAMES_AND_STREAMING", "days": ["MON", "TUE", "WED", "THU", "FRI"],
         "startTime": "20:00", "endTime": "23:00"}]},
}

EX_FAMILY = ok_env({
    "familyId": "FAM1024", "scope": "FAMILY", "source": "SUMMARY_API",
    "catalogueVersion": "2026-11-28", "generatedAt": "2026-12-07T11:02:00+05:30",
    "members": [
        {"membershipId": "MEM-0001", "name": "Vaibhav", "msisdn": "9198123XXXXX", "relationship": "SELF",
         "provisioned": True, "billable": True, "services": [
            {"service": "DEVICE_SAFETY", "enabled": True, "enabledAt": "2026-10-13T09:14:00+05:30",
             "enabledBy": {"membershipId": "MEM-0001", "name": "Vaibhav"},
             "consent": {"status": "NOT_REQUIRED", "requestedAt": None, "respondedAt": None},
             "features": [{"feature": "DANGEROUS_DOMAINS", "status": "ACTIVE",
                           "inactivityReason": None, "blockedCount30d": 8}]}]},
        {"membershipId": "MEM-0003", "name": "Aarav", "msisdn": "9198123XXXXX", "relationship": "SON",
         "provisioned": False, "billable": False, "services": [
            {"service": "DEVICE_SAFETY", "enabled": False, "enabledAt": None, "enabledBy": None,
             "consent": {"status": "PENDING", "requestedAt": "2026-12-06T10:00:00+05:30", "respondedAt": None},
             "features": [{"feature": "DANGEROUS_DOMAINS", "status": "DISABLED",
                           "inactivityReason": "CONSENT_PENDING", "blockedCount30d": 0}]}]},
    ]}, "Protection status fetched")

EX_MEMBER = ok_env({
    "familyId": "FAM1024", "membershipId": "MEM-0002", "scope": "MEMBER", "source": "DEVICE_APIS",
    "catalogueVersion": "2026-11-28", "generatedAt": "2026-12-07T11:04:00+05:30",
    "members": [EX_MEMBER_FULL]}, "Protection status fetched")

P["/protection"] = {"get": {
    "tags": ["Protection - read"],
    "summary": "Read protection status for a member or the whole family",
    "operationId": "getProtection",
    "description": (
        "Returns protection status in one call; `include` selects which sections come back.\n\n"
        "- **Family view** - call with no `membershipId`: every member and which services are on.\n"
        "- **Member settings** - pass `membershipId` with `include=SERVICES,FILTER,APPS,SCHEDULE` for that "
        "member's services, content filter, apps and schedule.\n\n"
        "`FILTER`, `APPS` and `SCHEDULE` are per-member, so they require `membershipId` (otherwise "
        "`400 SH-40002`). Responses carry a strong `ETag`: send it back in `If-None-Match` to get `304` "
        "when nothing has changed."),
    "parameters": [P_MEMBER_OPT,
        {"name": "include", "in": "query", "required": False, "type": "array",
         "collectionFormat": "multi", "items": {"type": "string", "enum": INCLUDE},
         "description": "Sections to return. Default `SERVICES`. FILTER / APPS / SCHEDULE require "
                        "`membershipId`. LISTS is family-scoped and ignores `membershipId`."},
        {"name": "blockedOnly", "in": "query", "required": False, "type": "boolean", "default": False,
         "description": "Omit the app and content catalogues and return only what is blocked. Use for the "
                        "refresh after a save."},
        {"name": "If-None-Match", "in": "header", "required": False, "type": "string",
         "description": "ETag from a previous read; `304` if nothing changed."},
        P_TRACE],
    "responses": dict(
        ok("Protection status", "ProtectionApiResponse", EX_FAMILY,
           headers={"ETag": {"type": "string", "description": "Strong validator for If-None-Match"},
                    "Cache-Control": {"type": "string", "description": "private, max-age=30"}}),
        **{"304": {"description": "Not modified - the ETag still matches."}},
        **errors(extra={"400": ("SH-40002", "include=FILTER|APPS|SCHEDULE requires membershipId"),
                        "404": ("SH-40402", "Member is not provisioned at Whalebone yet")}),
    )}}
P["/protection"]["get"]["responses"]["200"]["examples"]["application/json (member, include=SERVICES,FILTER,APPS,SCHEDULE)"] = EX_MEMBER

# ================= 2. POST /protection (unified member write) =================
EX_WRITE = {"data": {"catalogueVersion": "2026-11-28", "members": [
    {"membershipId": "MEM-0002", "provisionedNow": True, "billableNow": True, "results": [
        {"section": "SERVICES", "subject": "DEVICE_SAFETY", "status": "APPLIED",
         "message": "Device created at Whalebone and tagged device-safety", "errorCode": None},
        {"section": "SERVICES", "subject": "AD_BLOCKING", "status": "APPLIED",
         "message": "Tag ad-blocking added", "errorCode": None},
        {"section": "FILTER", "subject": "SOCIAL_MEDIA", "status": "APPLIED",
         "message": "Expanded to social-networks, chat", "errorCode": None},
        {"section": "APPS", "subject": "tiktok", "status": "APPLIED", "message": "blocked", "errorCode": None},
        {"section": "SCHEDULE", "subject": "GAMES_AND_STREAMING", "status": "FAILED",
         "message": "Whalebone rejected the schedule: start/end must be whole hours",
         "errorCode": "SH-50303"}]}]},
    "traceId": "a1f2c3d4-5e6f", "status": "PARTIAL", "message": "4 of 5 changes applied",
    "errors": None, "statusCode": 200}

P["/protection"]["post"] = {
    "tags": ["Protection - write"],
    "summary": "Update a member's protection settings",
    "operationId": "updateProtection",
    "description": (
        "Writes the same four sections `GET /protection` returns: services, content filter, apps and "
        "schedule. Each section is an array of `{subject, desiredState}` - the desired state is the "
        "request, so one call can turn things on and off together.\n\n"
        "- **Send only what changes.** BEFE reads the current settings, merges your change and writes "
        "them back, so unsent items are left untouched. (`schedule` is the exception: it replaces the "
        "whole schedule; `[]` clears it.)\n"
        "- **`membershipIds`** lists the members to apply the change to, at least one.\n"
        "- **Provisioning is automatic.** If a member has no Whalebone device, enabling a service "
        "creates one first; `provisionedNow` and `billableNow` report what happened.\n"
        "- **Partial results.** When some changes fail, `status` is `PARTIAL` and each entry in "
        "`results[]` carries its own section, subject and outcome."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The members to apply to (`membershipIds`) and the sections to "
                                   "change: services, filter, apps and schedule.",
                    "schema": {"$ref": "#/definitions/ProtectionWriteRequest"}}],
    "responses": dict(
        ok("Applied. `status` is PARTIAL when some changes failed - read results[].",
           "ProtectionWriteApiResponse", EX_WRITE),
        **errors(extra={
            "400": ("SH-40001", "Validation failed - unknown subject, non-whole-hour schedule, a "
                                "schedule on a category that is not blocked, or an unexpected field"),
            "403": ("SH-40301", "Caller may not manage this member (UCM may-manage check failed)"),
            "404": ("SH-40402", "Member is not provisioned and the call enables nothing"),
            "412": ("SH-41201", "Consent not accepted - call POST /protection/consent, then retry once the member accepts")}),
    )}
P["/protection"]["post"]["responses"]["409"] = {
    "description": "Conflict - the family device limit is reached, or a concurrent write holds the device lock",
    "schema": {"$ref": "#/definitions/ErrorResponse"},
    "examples": {"application/json": err("SH-40902",
        "Family device limit reached", 409, "membershipIds")}}

# ================= 3. POST /protection/consent =================
EX_CONSENT = ok_env({"results": [
    {"membershipId": "MEM-0003", "service": "DEVICE_SAFETY", "consentStatus": "PENDING",
     "requestedAt": "2026-12-07T11:20:00+05:30", "expiresAt": "2026-12-14T11:20:00+05:30",
     "message": "Request sent to the member's phone", "errorCode": None},
    {"membershipId": "MEM-0002", "service": "DEVICE_SAFETY", "consentStatus": "ACCEPTED",
     "requestedAt": None, "expiresAt": None,
     "message": "Already accepted - no request sent", "errorCode": None}]},
    "Consent requests sent")

P["/protection/consent"] = {"post": {
    "tags": ["Protection - write"],
    "summary": "Request a member's consent to turn on a service",
    "operationId": "requestProtectionConsent",
    "description": (
        "Sends a consent request to each member's phone. Nothing is enabled and nothing becomes "
        "billable until the member accepts - no Whalebone call is made here.\n\n"
        "Call this when `POST /protection` returns `412 SH-41201`. A member who has already accepted "
        "returns `ACCEPTED` with no new request, and the admin's own device returns `NOT_REQUIRED`, so "
        "it is safe to call without checking first. Requests expire after 7 days; re-sending to a "
        "`PENDING` member resets the clock."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The members to ask and the service to request consent for.",
                    "schema": {"$ref": "#/definitions/ConsentRequest"}}],
    "responses": dict(
        ok("Per member and service: the consent state after the call", "ConsentApiResponse", EX_CONSENT),
        **errors(extra={"400": ("SH-40001", "Validation failed - unknown member or service, or an "
                                            "unexpected field"),
                        "403": ("SH-40301", "Caller may not manage one of these members")}),
    )}}

# ================= 4. POST /protection/lists =================
EX_LISTS = ok_env({"familyId": "FAM1024", "scope": "FAMILY",
    "appliesTo": "EVERY member of the family - Whalebone has no per-device list",
    "allow": [{"domain": "khanacademy.org", "addedAt": "2026-11-02T08:00:00+05:30",
               "addedByMembershipId": "MEM-0001"}],
    "deny": [{"domain": "teenpatti-gold.co", "addedAt": "2026-11-20T21:30:00+05:30",
              "addedByMembershipId": "MEM-0001"}]}, "Lists updated")

P["/protection/lists"] = {"post": {
    "tags": ["Protection - lists"],
    "summary": "Update the family allow / deny list (admin only)",
    "operationId": "updateProtectionLists",
    "description": (
        "Adds or removes domains on the family allow/deny list. Each entry is `{domain, listed}` - "
        "`listed: true` adds a domain, `false` removes it - and BEFE merges onto the current list "
        "rather than replacing it.\n\n"
        "The list is **family-wide**: Whalebone keeps one list per family with no per-member scope, so "
        "it applies to every member and the response always states `appliesTo`. Only the family admin "
        "may change it."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "Domains to add or remove, each as `{domain, listed}`.",
                    "schema": {"$ref": "#/definitions/ListsWriteRequest"}}],
    "responses": dict(
        ok("The complete lists after the change", "ListsApiResponse", EX_LISTS),
        **errors(extra={"400": ("SH-40001", "Validation failed - malformed domain, or an unexpected field"),
                        "403": ("SH-40301", "Only the family admin may change the allow / deny lists"),
                        "409": ("SH-40903", "Domain is already on the other list")}),
    )}}

# ================= 5. GET /protection/activity =================
EX_ACT = ok_env({"familyId": "FAM1024", "membershipId": "MEM-0002",
    "range": {"days": 30, "from": "2026-11-07T00:00:00+05:30", "to": "2026-12-07T11:30:00+05:30",
              "granularity": "ROLLING_DAYS"},
    "counts": {"total": 44, "threats": 14, "scamLinks": 3, "content": 27, "ads": 0,
               "byCategory": [{"key": "GAMBLING", "count": 18}, {"key": "SOCIAL_MEDIA", "count": 9}],
               "byApp": [{"key": "tiktok", "count": 5}]},
    "events": [
        {"eventId": "ev-91023", "category": "THREATS", "occurredAt": "2026-12-06T19:44:00+05:30",
         "domain": "parcel-fee-refund.top", "threatType": "PHISHING", "contentCategory": None,
         "appId": None, "sourceChannel": None, "outcome": "BLOCKED", "blockedBy": None,
         "isThreat": True,
         "narrative": "Tried to charge her card for a fake parcel fee", "seen": False},
        {"eventId": "ev-91031", "category": "CONTENT", "occurredAt": "2026-12-06T21:10:00+05:30",
         "domain": "casino.example", "threatType": None, "contentCategory": "GAMBLING",
         "appId": None, "sourceChannel": None, "outcome": "BYPASSED",
         "blockedBy": ["CONTENT_TYPE"], "isThreat": False,
         "narrative": None, "seen": False},
        {"eventId": "ev-91018", "category": "SCAM_LINKS", "occurredAt": "2026-12-05T13:02:00+05:30",
         "domain": "bit.ly/x9kd2", "threatType": "PHISHING", "contentCategory": None, "appId": None,
         "sourceChannel": "UNKNOWN", "outcome": "BLOCKED", "blockedBy": None, "isThreat": True,
         "narrative": None, "seen": True}],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ=="}, "Activity fetched")

P["/protection/activity"] = {"get": {
    "tags": ["Protection - activity"],
    "summary": "Read blocked activity and counts",
    "operationId": "getProtectionActivity",
    "description": (
        "One feed of blocked activity - threats, scam links, blocked content and blocked ads - with "
        "counts, for a member or the whole family. Use `category` to filter and `countsOnly=true` to "
        "get just the badge counts without the event list.\n\n"
        "`range` reports the window actually returned. Content and ad events (`category=CONTENT` or "
        "`ADS`) return `501 SH-50100` until the Whalebone content endpoints ship; `THREATS` and "
        "`SCAM_LINKS` work now."),
    "parameters": [P_MEMBER_OPT,
        {"name": "category", "in": "query", "required": False, "type": "array",
         "collectionFormat": "multi", "items": {"type": "string", "enum": ACT_CAT},
         "description": "Filter by category. Omit for all four."},
        {"name": "days", "in": "query", "required": False, "type": "integer", "default": 30,
         "maximum": 90, "description": "Rolling window. Whalebone caps event history at 90 days."},
        {"name": "countsOnly", "in": "query", "required": False, "type": "boolean", "default": False,
         "description": "Return counts without the event list."},
        {"name": "limit", "in": "query", "required": False, "type": "integer", "default": 50, "maximum": 200,
         "description": "Max events per page. Default 50, max 200."},
        {"name": "cursor", "in": "query", "required": False, "type": "string",
         "description": "Opaque cursor from `nextCursor`; wraps Whalebone's `scroll`."},
        P_TRACE],
    "responses": dict(
        ok("Activity and counts", "ActivityApiResponse", EX_ACT),
        **errors(extra={"501": ("SH-50100", "Content and ad data is not available yet - Whalebone "
                                            "/content/search and /content/stats are specified and due "
                                            "2026-12-18 (Requirements No. 12). Threats and scam links "
                                            "are unaffected.")}),
    )}}

# ================= 6. POST /protection/pairing =================
EX_PAIR = ok_env({"membershipId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
    "pairingToken": "wb-pair-7f3a9c2e-single-use", "expiresAt": "2026-12-07T11:45:00+05:30",
    "previousTokenInvalidated": True}, "Pairing token issued")

P["/protection/pairing"] = {"post": {
    "tags": ["Protection - pairing"],
    "summary": "Issue or revoke the app pairing token",
    "operationId": "updateProtectionPairing",
    "description": (
        "Pairs or unpairs the member's device with Whalebone.\n\n"
        "- `PAIR` returns a short-lived, single-use pairing token for the app. The Whalebone API key "
        "never reaches the handset. A second `PAIR` invalidates the previous token - "
        "`previousTokenInvalidated` says so.\n"
        "- `UNPAIR` revokes pairing at Whalebone. On-device features then report inactive via "
        "`inactivityReason`, so the app knows to prompt for pairing rather than show a broken toggle."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "description": "The member and whether to `PAIR` or `UNPAIR`.",
                    "schema": {"$ref": "#/definitions/PairingRequest"}}],
    "responses": dict(
        ok("Pairing token issued or revoked", "PairingApiResponse", EX_PAIR),
        **errors(extra={"404": ("SH-40402", "Member is not provisioned at Whalebone - enable a service first")}),
    )}}

# ================= definitions =================
def s(t, d=None, **kw):
    o = {"type": t}
    if d: o["description"] = d
    o.update(kw); return o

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
    "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"},
               "description": "One entry per error."},
    "statusCode": s("integer", "HTTP status code.", format="int32")},
    "required": ["status", "statusCode", "errors"]}

D["Actor"] = {"type": "object", "description": "Who performed the action.",
              "properties": {"membershipId": s("string", "The actor's membership id."),
                             "name": s("string", "Display name from UCM.")},
              "required": ["membershipId", "name"]}

D["Consent"] = {"type": "object", "description": "Consent state for one service.",
    "properties": {"status": s("string", "Current consent state.", enum=CONSENT),
                   "requestedAt": s("string", "When consent was requested, else null.", format="date-time"),
                   "respondedAt": s("string", "When the member responded, else null.", format="date-time")},
    "required": ["status"]}

D["FeatureState"] = {"type": "object", "properties": {
    "feature": s("string", "Which feature this status is for.", enum=FEATURES),
    "status": s("string", "Feature state: ACTIVE, BLOCKED, NOT_CONFIGURED, DISABLED or UNKNOWN.",
                enum=FEAT_STATUS),
    "inactivityReason": s("string", "Why the feature is not ACTIVE; null when ACTIVE.", enum=INACTIVITY),
    "blockedCount30d": s("integer", "Blocks in the last 30 days, or null if not counted.")},
    "required": ["feature", "status"]}

D["ServiceState"] = {"type": "object", "properties": {
    "service": s("string", "Which service this status is for.", enum=SERVICES),
    "enabled": s("boolean", "True when the service is turned on."),
    "enabledAt": s("string", "When the service was turned on, else null.", format="date-time"),
    "enabledBy": {"$ref": "#/definitions/Actor"},
    "consent": {"$ref": "#/definitions/Consent"},
    "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureState"},
                 "description": "Per-feature status within this service."}},
    "required": ["service", "enabled", "consent", "features"]}

D["ThreatSetting"] = {"type": "object", "properties": {
    "threatType": s("string", "Which device-safety threat type.", enum=THREAT_TYPES),
    "blocked": s("boolean", "True when this threat type is blocked.")},
    "required": ["threatType", "blocked"]}

D["CategorySetting"] = {"type": "object", "description": "One content category and its current state.",
    "properties": {
        "category": s("string", "Which content category.", enum=CATEGORIES),
        "label": s("string", "Display label for the category."),
        "blocked": s("boolean", "True when the category is blocked."),
        "contentTypes": {"type": "array", "items": s("string", "Whalebone content type.", enum=CONTENT_TYPES),
                         "description": "Whalebone content types this category maps to."},
        "scheduled": s("boolean", "True when a schedule entry exists for this category.")},
    "required": ["category", "label", "blocked", "contentTypes", "scheduled"]}

D["FilterSection"] = {"type": "object", "properties": {
    "threats": {"type": "array", "items": {"$ref": "#/definitions/ThreatSetting"},
                "description": "Device-safety threat types and whether each is blocked."},
    "categories": {"type": "array", "items": {"$ref": "#/definitions/CategorySetting"},
                   "description": "Content categories and whether each is blocked."}},
    "required": ["threats", "categories"]}

D["AppSetting"] = {"type": "object", "properties": {
    "appId": s("string", "App id.", example="tiktok"),
    "name": s("string", "Display name of the app."),
    "iconUrl": s("string", "App icon URL, or null if none."),
    "blocked": s("boolean", "True when the app is blocked.")},
    "required": ["appId", "name", "blocked"]}
D["AppsSection"] = {"type": "object", "properties": {
    "catalogueVersion": s("string", "Version of the app catalogue, so the app can cache it."),
    "apps": {"type": "array", "items": {"$ref": "#/definitions/AppSetting"},
             "description": "Apps and whether each is blocked."}},
    "required": ["catalogueVersion", "apps"]}

HOUR_PATTERN = "^([01][0-9]|2[0-3]):00$"
D["ScheduleEntry"] = {"type": "object", "title": "ScheduleEntry",
    "description": "One blocking window for a content category.",
    "properties": {
        "category": s("string", "Which content category this window applies to.", enum=CATEGORIES),
        "days": {"type": "array", "minItems": 1, "items": s("string", "Day of week.", enum=DAYS),
                 "description": "Days the window applies on."},
        "startTime": s("string", "Window start, whole hours only (HH:00).",
                       example="20:00", pattern=HOUR_PATTERN),
        "endTime": s("string", "Window end, whole hours only (HH:00).", example="23:00", pattern=HOUR_PATTERN)},
    "required": ["category", "days", "startTime", "endTime"]}
D["ScheduleSection"] = {"type": "object", "properties": {
    "entries": {"type": "array", "items": {"$ref": "#/definitions/ScheduleEntry"},
                "description": "The member's blocking windows."}},
    "required": ["entries"]}

D["ListEntry"] = {"type": "object", "properties": {
    "domain": s("string", "The listed domain."),
    "addedAt": s("string", "When the domain was added.", format="date-time"),
    "addedByMembershipId": s("string", "Member who added the domain.")},
    "required": ["domain", "addedAt", "addedByMembershipId"]}
D["ListsSection"] = {"type": "object", "properties": {
    "scope": s("string", "Always FAMILY - the list has no per-member scope.", enum=["FAMILY"]),
    "appliesTo": s("string", "Human-readable statement of who the list applies to."),
    "allow": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
              "description": "Always-allowed domains."},
    "deny": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"},
             "description": "Always-blocked domains."}},
    "required": ["scope", "appliesTo", "allow", "deny"]}

D["MemberProtection"] = {"type": "object", "properties": {
    "membershipId": s("string", "The member's membership id."),
    "name": s("string", "Member name from UCM."),
    "msisdn": s("string", "Member MSISDN, masked per PII policy."),
    "relationship": s("string", "Relationship to the family admin.",
                      enum=["SELF", "SPOUSE", "SON", "DAUGHTER", "PARENT", "OTHER"]),
    "provisioned": s("boolean", "True when a Whalebone device exists for the member."),
    "billable": s("boolean", "True when the member is billable at Whalebone."),
    "services": {"type": "array", "items": {"$ref": "#/definitions/ServiceState"},
                 "description": "Each service and its status."},
    "filter": {"$ref": "#/definitions/FilterSection"},
    "apps": {"$ref": "#/definitions/AppsSection"},
    "schedule": {"$ref": "#/definitions/ScheduleSection"}},
    "required": ["membershipId", "name", "msisdn", "relationship", "provisioned", "billable", "services"]}

D["ProtectionData"] = {"type": "object", "properties": {
    "familyId": s("string", "Whalebone subscription id for the family."),
    "membershipId": s("string", "Echoed when the request was member-scoped."),
    "scope": s("string", "Whether this response covers the family or one member.", enum=["FAMILY", "MEMBER"]),
    "source": s("string", "Which downstream path served this read.",
                enum=["SUMMARY_API", "DEVICE_APIS", "MIXED"]),
    "catalogueVersion": s("string", "Version of the category/app catalogues."),
    "generatedAt": s("string", "When this response was built.", format="date-time"),
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberProtection"},
                "description": "One entry per member in scope."},
    "lists": {"$ref": "#/definitions/ListsSection"}},
    "required": ["familyId", "scope", "source", "catalogueVersion", "generatedAt", "members"]}
D["ProtectionApiResponse"] = api_wrap("ProtectionApiResponse", "ProtectionData")

# ---------- request bodies: one idiom, strict schemas ----------
# Every request object: `required` declared, additionalProperties false (so a typo is a 400, not a
# silent no-op), every enum described, every format constraint machine-checkable.

def strict(title, desc, props, required):
    return {"type": "object", "title": title, "description": desc, "properties": props,
            "required": required, "additionalProperties": False}

D["ServiceToggle"] = strict("ServiceToggle",
    "Desired on/off state of one service.",
    {"service": s("string", "Which service to change.", enum=SERVICES),
     "enabled": s("boolean", "true turns the service on (provisioning and billing start if needed); "
                             "false turns it off.")},
    ["service", "enabled"])

D["ThreatToggle"] = strict("ThreatToggle",
    "Desired blocked state of one device-safety threat type.",
    {"threatType": s("string", "Which threat type to change.", enum=THREAT_TYPES),
     "blocked": s("boolean", "true blocks the threat type, false allows it.")},
    ["threatType", "blocked"])

D["CategoryToggle"] = strict("CategoryToggle",
    "Desired blocked state of one content category.",
    {"category": s("string", "Which content category to change.", enum=CATEGORIES),
     "blocked": s("boolean", "true blocks every content type the category maps to, false allows them.")},
    ["category", "blocked"])

D["AppToggle"] = strict("AppToggle",
    "Desired blocked state of one app.",
    {"appId": s("string", "App id from the catalogue.", example="tiktok"),
     "blocked": s("boolean", "true blocks the app, false allows it.")},
    ["appId", "blocked"])

D["FilterWrite"] = strict("FilterWrite",
    "Content filter and threat changes; send only what changes.",
    {"threats": {"type": "array", "minItems": 1,
                 "items": {"$ref": "#/definitions/ThreatToggle"},
                 "description": "Threat types to change."},
     "categories": {"type": "array", "minItems": 1,
                    "items": {"$ref": "#/definitions/CategoryToggle"},
                    "description": "Content categories to change."}},
    [])

D["ProtectionWriteRequest"] = strict("ProtectionWriteRequest",
    "A protection write: the members to apply to and any of the four sections to change. Omitted "
    "sections are left untouched.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string", "A member id."),
        "description": "Members to apply this write to; at least one. The caller must be allowed to "
                       "manage each."},
     "services": {"type": "array", "minItems": 1,
                  "items": {"$ref": "#/definitions/ServiceToggle"},
                  "description": "Services to turn on or off."},
     "filter": {"$ref": "#/definitions/FilterWrite"},
     "apps": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/AppToggle"},
              "description": "Apps to block or allow; merged onto the current set."},
     "schedule": {"type": "array", "items": {"$ref": "#/definitions/ScheduleEntry"},
                  "description": "Replaces the whole schedule; [] clears it."}},
    ["membershipIds"])

D["WriteResult"] = {"type": "object", "title": "WriteResult", "properties": {
    "section": s("string", "Which section this outcome belongs to.",
                 enum=["SERVICES", "FILTER", "APPS", "SCHEDULE"]),
    "subject": s("string", "The service, threat type, category or app id this outcome is about.",
                 example="DEVICE_SAFETY"),
    "status": s("string", "APPLIED = changed; UNCHANGED = already in that state; FAILED = see errorCode.",
                enum=["APPLIED", "UNCHANGED", "FAILED"]),
    "message": s("string", "Human-readable outcome, including any side effects."),
    "errorCode": s("string", "Error code when status is FAILED, else null.")},
    "required": ["section", "subject", "status", "message"]}

D["MemberWriteOutcome"] = {"type": "object", "title": "MemberWriteOutcome", "properties": {
    "membershipId": s("string", "The member this outcome is for."),
    "provisionedNow": s("boolean", "True when this call created the member's Whalebone device."),
    "billableNow": s("boolean", "Billing state after the call."),
    "results": {"type": "array", "items": {"$ref": "#/definitions/WriteResult"},
                "description": "One entry per subject sent for this member."}},
    "required": ["membershipId", "provisionedNow", "billableNow", "results"]}

D["ProtectionWriteData"] = {"type": "object", "title": "ProtectionWriteData", "properties": {
    "catalogueVersion": s("string", "Version of the category/app catalogues."),
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberWriteOutcome"},
                "description": "One entry per member listed in the request."}},
    "required": ["catalogueVersion", "members"]}
D["ProtectionWriteApiResponse"] = api_wrap("ProtectionWriteApiResponse", "ProtectionWriteData")

D["ConsentRequest"] = strict("ConsentRequest",
    "Which members to ask, and for which services.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string", "A member id."),
        "description": "Members to ask; at least one. The caller must be allowed to manage each."},
     "services": {"type": "array", "minItems": 1, "items": s("string", "A service.", enum=SERVICES),
        "description": "Services to request consent for; at least one."}},
    ["membershipIds", "services"])

D["ConsentResult"] = {"type": "object", "title": "ConsentResult", "properties": {
    "membershipId": s("string", "The member this result is for."),
    "service": s("string", "Which service this consent covers.", enum=SERVICES),
    "consentStatus": s("string", "Consent state after the call.", enum=CONSENT),
    "requestedAt": s("string", "When the request was sent, or null if none was needed.",
                     format="date-time"),
    "expiresAt": s("string", "When the request expires (7 days), or null.", format="date-time"),
    "message": s("string", "Human-readable outcome for this entry."),
    "errorCode": s("string", "Error code when this entry failed, else null.")},
    "required": ["membershipId", "service", "consentStatus", "message"]}
D["ConsentData"] = {"type": "object", "title": "ConsentData", "properties": {
    "results": {"type": "array", "items": {"$ref": "#/definitions/ConsentResult"},
                "description": "One entry per member x service requested."}},
    "required": ["results"]}
D["ConsentApiResponse"] = api_wrap("ConsentApiResponse", "ConsentData")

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
D["ListsApiResponse"] = api_wrap("ListsApiResponse", "ListsSection")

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

D["PairingRequest"] = strict("PairingRequest",
    "Pair or unpair exactly one member's app.",
    {"membershipId": s("string", "The member whose app is being paired."),
     "action": s("string", "PAIR issues a single-use token; UNPAIR revokes pairing.",
                 enum=["PAIR", "UNPAIR"])},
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
