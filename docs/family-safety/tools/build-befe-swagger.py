import json

import os
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "befe-swagger.json")

# ---------- envelope helpers (identical to L1/L2/L3 v1.0) ----------
def api_wrap(title, data_ref):
    return {"type": "object", "title": title, "description": "Standard BEFE response envelope", "properties": {
        "data": {"$ref": "#/definitions/" + data_ref},
        "traceId": {"type": "string", "description": "End-to-end trace id (echoes X-Request-Id)"},
        "status": {"type": "string", "enum": ["SUCCESS", "FAILURE", "PARTIAL"]},
        "message": {"type": "string"},
        "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"}, "description": "null on success"},
        "statusCode": {"type": "integer", "format": "int32"},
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
FEATURES   = ["DANGEROUS_WEBSITES", "SCAM_LINKS", "AD_BLOCKING", "CONTENT_FILTER", "APP_BLOCKING", "SCHEDULE"]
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

DESC = """App-facing BEFE (Guardian) APIs for **Device Safety**, **Parental Control** and
**Ad Blocking** - the protection domain only. **6 operations.**

    App  ->  BEFE (Guardian)  ->  Channel BE  ->  WHALEBONE Device Management + Events/Content APIs

## Scope

This spec covers **only** the three protection services. Everything in it is backed by Whalebone.

| In scope | Out of scope - separate specs |
|---|---|
| Device Safety - dangerous websites, scam links | `befe-layer1-swagger.json` - Home, member detail, history |
| Parental Control - content filter, app blocking, schedule | `befe-layer2-swagger.json` - Check-in, SOS |
| Ad Blocking | |
| Family allow / deny lists, blocked activity, app pairing | |

One deliberate overlap to be aware of, so nothing looks missing: Layer-1's `GET /home` and
`GET /members/{membershipId}` also return a **read-only protection roll-up** (which services are on
per member), so the Home and member screens need no call into this spec. Every protection **write**,
and every protection **detail** - filter, apps, schedule, lists, activity, pairing - is here.

## v2.0 - what changed and why

v1.0 had 12 operations. v2.0 has **6**, with every one of the ten documented Whalebone
flows still covered. Three real problems were fixed, not just an endpoint count:

| # | v1.0 problem | v2.0 fix |
|---|---|---|
| 1 | `GET /protection` advertised `include=FILTER\\|APPS\\|SCHEDULE` but the response had **no fields to carry them** - three of four enum values were silently ignored, and the app had to make 4 round-trips for one screen. | `MemberProtection` now carries real `filter`, `apps` and `schedule` sections. The member settings screen is **1 call, not 4**. |
| 2 | Saving content filter and app blocking were separate POSTs, so filter could save while apps failed - a half-applied screen with no transaction boundary. | One `POST /protection/settings` with a per-section `results[]` and `status: PARTIAL`. |
| 3 | Whalebone was treated as the system of record, but it stores **no Airtel lifecycle** - so "Since 13 Oct", "Turned on by Vaibhav" and the consent state were unrenderable. | `ServiceState` now carries `enabledAt`, `enabledBy` and `consent`, served from a **BEFE-owned store** (register items B-1, B-2, B-3). |

## What BEFE absorbs (the app never sees any of this)

1. **LAZY PROVISIONING** - Whalebone creates nothing at pack purchase. The first ENABLE runs
   ensure-subscription (`GET sub` -> 404 -> `POST sub`) then ensure-device (`GET device` -> 404 ->
   `POST device` with tags). A 404 downstream is a normal state, never an error to the app.
2. **FULL-REPLACEMENT PUTs** - every Whalebone PUT (device tags, `/filter`, `/applications`,
   `/scheduled-filter`, `/whitelist`, `/blacklist`) replaces the **whole object**, so anything omitted
   is silently cleared - including `advertisement`, which is ad blocking. BEFE always does
   **read-modify-write**, so the app sends only the delta and cannot wipe a sibling setting.
3. **UCM AUTHORISATION** - Whalebone does no actor authorisation at all. For a member target BEFE
   verifies in Airtel UCM that the caller may manage that member **before** any Whalebone call.
4. **ENUM NORMALISATION** - Whalebone uses open-ended kebab-case (`device-safety`, `not-configured`);
   BEFE exposes UPPER_SNAKE and maps any unrecognised downstream value to `UNKNOWN` rather than failing.
5. **CATEGORY MAPPING** - the UI's 7 content categories are a BEFE-owned, versioned map onto
   Whalebone's 20 content types (register item B-4). `catalogueVersion` tells the app when it changed.
6. **BILLING SEMANTICS** - a Whalebone device is billable from creation, with or without tags.
   `tags: []` stays billable; only `DELETE /management/devices/{msisdn}` stops it. So
   "disable all services" and "remove member" are different operations and BEFE keeps them apart.

## Envelope

Every response is `{ data, traceId, status, message, errors, statusCode }`, as Layer-1 and Layer-2.
`status` is `SUCCESS`, `FAILURE`, or `PARTIAL` when some sections of a multi-section write applied
and others did not. On failure `data` is null and `errors[]` carries `{code, message, field}`.

## Open decisions carried in this contract

- **P-1 (blocker)** - Whalebone allow/deny lists are **family-level only**; there is no `device_id`
  on `/whitelist` or `/blacklist`, so per-member website lists cannot be built *or simulated*.
  `POST /protection/lists` is therefore family-scoped and admin-only, and `ListsSection.appliesTo`
  states this in the payload so the UI cannot imply otherwise.
- **P-3** - ad blocking placement. `AD_BLOCKING` is modelled as its own service value, which supports
  both candidate designs with **no contract change**: as its own toggle, send one service; as a
  sub-feature of Device Safety, send `["DEVICE_SAFETY","AD_BLOCKING"]` in one call, which the unified
  multi-service write already handles atomically.
"""

spec = {
    "swagger": "2.0",
    "info": {"title": "Airtel Family Safety - BEFE (Guardian) Protection API",
             "version": "2.0", "description": DESC},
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
             {"feature": "DANGEROUS_WEBSITES", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 14},
             {"feature": "SCAM_LINKS", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 3},
         ]},
        {"service": "PARENTAL_CONTROL", "enabled": True, "enabledAt": "2026-10-16T18:02:00+05:30",
         "enabledBy": {"membershipId": "MEM-0001", "name": "Vaibhav"},
         "consent": {"status": "ACCEPTED", "requestedAt": "2026-10-16T18:00:00+05:30",
                     "respondedAt": "2026-10-16T18:02:00+05:30"},
         "features": [
             {"feature": "CONTENT_FILTER", "status": "ACTIVE", "inactivityReason": None, "blockedCount30d": 27},
             {"feature": "APP_BLOCKING", "status": "NOT_CONFIGURED",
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
             "features": [{"feature": "DANGEROUS_WEBSITES", "status": "ACTIVE",
                           "inactivityReason": None, "blockedCount30d": 8}]}]},
        {"membershipId": "MEM-0003", "name": "Aarav", "msisdn": "9198123XXXXX", "relationship": "SON",
         "provisioned": False, "billable": False, "services": [
            {"service": "DEVICE_SAFETY", "enabled": False, "enabledAt": None, "enabledBy": None,
             "consent": {"status": "PENDING", "requestedAt": "2026-12-06T10:00:00+05:30", "respondedAt": None},
             "features": [{"feature": "DANGEROUS_WEBSITES", "status": "DISABLED",
                           "inactivityReason": "CONSENT_PENDING", "blockedCount30d": 0}]}]},
    ]}, "Protection status fetched")

EX_MEMBER = ok_env({
    "familyId": "FAM1024", "membershipId": "MEM-0002", "scope": "MEMBER", "source": "DEVICE_APIS",
    "catalogueVersion": "2026-11-28", "generatedAt": "2026-12-07T11:04:00+05:30",
    "members": [EX_MEMBER_FULL]}, "Protection status fetched")

P["/protection"] = {"get": {
    "tags": ["Protection - read"],
    "summary": "One aggregate read behind every protection screen (family view, member detail, settings)",
    "operationId": "getProtection",
    "description": (
        "Replaces five v1.0 reads (`/protection`, `/filter`, `/apps`, `/schedule`, `/lists`). What comes "
        "back is controlled by `include`.\n\n"
        "**Family view page** - `GET /protection` (no params). Members, which services are on, and each "
        "feature's status. Served from the Whalebone **Summary API** in one downstream call when it is live "
        "(`source: SUMMARY_API`); until then from `GET /subscriptions/{familyId}/devices` plus per-member "
        "reads (`source: DEVICE_APIS`, 1+3n calls). **The contract does not change when the Summary API "
        "ships** - only `source` does.\n\n"
        "**Member settings screen** - `GET /protection?membershipId=MEM-0002&include=SERVICES,FILTER,APPS,SCHEDULE`. "
        "**One** app round-trip; BEFE fans out to Whalebone in parallel.\n\n"
        "**Guard.** `FILTER`, `APPS` and `SCHEDULE` are per-device downstream, so they **require "
        "`membershipId`**. Asking for them family-wide is `400 SH-40002`, which makes the 3n fan-out "
        "unrepresentable rather than merely discouraged.\n\n"
        "**Caching.** Responses carry a strong `ETag`. Send `If-None-Match` and get `304` when nothing "
        "changed - this matters because the app catalogue is ~18 KB and semi-static. `blockedOnly=true` "
        "returns the per-member flags without the catalogues, for the refresh after a save."),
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

# ================= 2. POST /protection/services =================
EX_SVC = ok_env({"familyId": "FAM1024", "results": [
    {"membershipId": "MEM-0002", "service": "DEVICE_SAFETY", "action": "ENABLE", "status": "APPLIED",
     "provisionedNow": True, "billableNow": True, "enabledAt": "2026-12-07T11:10:00+05:30",
     "consentStatus": "ACCEPTED", "message": "Device created at Whalebone and tagged device-safety"},
    {"membershipId": "MEM-0002", "service": "AD_BLOCKING", "action": "ENABLE", "status": "APPLIED",
     "provisionedNow": False, "billableNow": True, "enabledAt": "2026-12-07T11:10:00+05:30",
     "consentStatus": "ACCEPTED", "message": "Tag ad-blocking added"}]},
    "Services updated")

P["/protection/services"] = {"post": {
    "tags": ["Protection - write"],
    "summary": "Turn one or more services ON or OFF, for one member or the whole family",
    "operationId": "updateProtectionServices",
    "description": (
        "The single write behind every toggle in the journey: admin turning a service on for a member, a "
        "member turning their own off, and the 'disable all' sheet.\n\n"
        "**One call, many services.** `services: [\"DEVICE_SAFETY\",\"AD_BLOCKING\"]` is applied as one "
        "read-modify-write on the device tag array, so the two cannot drift apart. This is what makes "
        "open decision **P-3** a UI choice with no contract change.\n\n"
        "**ENABLE** runs ensure-subscription then ensure-device, adds the tags, and records `enabledAt` and "
        "`enabledBy` in the BEFE store. If the device does not exist it is **created, and billing starts** - "
        "`billableNow` says so explicitly.\n\n"
        "**DISABLE** removes the tags only. The device stays provisioned and **stays billable**; "
        "`billableNow` stays `true` and that is not a bug. Removing the member is `DELETE` on the member, "
        "a different operation. Whalebone also **deletes the schedule** when PARENTAL_CONTROL goes off and "
        "does **not** restore it on re-enable, so BEFE returns "
        "`message: \"schedule cleared downstream\"` for that case.\n\n"
        "**Partial application.** Multi-service and family-wide calls can part-succeed: `status` is "
        "`PARTIAL`, every entry in `results[]` carries its own `status`, and nothing is rolled back."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/ServicesActionRequest"}}],
    "responses": dict(
        ok("Services updated (see results[] for per-service outcome)", "ServicesActionApiResponse", EX_SVC),
        **errors(extra={"403": ("SH-40301", "Caller may not manage this member (UCM may-manage check failed)"),
                        "409": ("SH-40901", "Service is already in the requested state"),
                        "412": ("SH-41201", "Consent not accepted - member must accept on their own phone first")}),
    )}}
P["/protection/services"]["post"]["responses"]["409"] = {
    "description": "Conflict - service already in the requested state, or the family device limit is reached",
    "schema": {"$ref": "#/definitions/ErrorResponse"},
    "examples": {"application/json": err("SH-40902",
        "Family device limit reached (Whalebone TOO_MANY_RECORDS) - the limit itself is undocumented, "
        "register item W-3", 409, "membershipId")}}

# ================= 3. POST /protection/settings =================
EX_SET = {"data": {"membershipId": "MEM-0002", "results": [
    {"section": "FILTER", "status": "APPLIED", "message": "3 categories changed", "errorCode": None},
    {"section": "APPS", "status": "APPLIED", "message": "tiktok blocked, instagram unblocked", "errorCode": None},
    {"section": "SCHEDULE", "status": "FAILED",
     "message": "Whalebone rejected the schedule: start/end must be whole hours", "errorCode": "SH-50303"}],
    "catalogueVersion": "2026-11-28"},
    "traceId": "a1f2c3d4-5e6f", "status": "PARTIAL",
    "message": "2 of 3 sections applied", "errors": None, "statusCode": 200}

P["/protection/settings"] = {"post": {
    "tags": ["Protection - write"],
    "summary": "Save content filter, app blocking and schedule in one call - delta only",
    "operationId": "updateProtectionSettings",
    "description": (
        "Replaces the three v1.0 writes (`/filter`, `/apps`, `/schedule`). Send any combination of the "
        "three sections; omitted sections are untouched.\n\n"
        "**Send the delta, not the state.** Every Whalebone PUT here is a full replacement, so BEFE "
        "pre-reads the current object, merges the delta and writes the complete object back. The app sends "
        "`{\"categories\":[{\"category\":\"SOCIAL_MEDIA\",\"blocked\":true}]}` and cannot accidentally "
        "un-block `advertisement`, the device-safety threat types, or a sibling category - which is exactly "
        "what a naive pass-through would do.\n\n"
        "**Why one endpoint.** The settings screen saves filter and apps together. As two endpoints, filter "
        "could apply while apps failed, leaving the screen half-saved with nothing to report it. Here there "
        "is one `results[]` and one `status: PARTIAL`.\n\n"
        "**Categories, not content types.** The app sends the 7 UI categories; BEFE expands them through the "
        "versioned category map (register item B-4) onto Whalebone's 20 content types. `catalogueVersion` in "
        "the response tells the app whether its copy of the map is current.\n\n"
        "**Schedule.** Whole hours only (`HH:00`), and a schedule only bites on a category that is blocked in "
        "`filter` - BEFE validates both before calling downstream rather than letting Whalebone 400."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/SettingsUpdateRequest"}}],
    "responses": dict(
        ok("Settings applied (status PARTIAL when some sections failed)", "SettingsActionApiResponse", EX_SET),
        **errors(extra={"400": ("SH-40001", "Validation failed - unknown category, non-whole-hour schedule, "
                                            "or a schedule on a category that is not blocked"),
                        "404": ("SH-40402", "Member is not provisioned at Whalebone - enable a service first")}),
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
    "summary": "Add, remove or replace domains on the family allow / deny list (admin only)",
    "operationId": "updateProtectionLists",
    "description": (
        "**Family-scoped and admin-only, by downstream constraint.** Whalebone's `/whitelist` and "
        "`/blacklist` hang off the subscription and take **no `device_id`**. There is one list per family "
        "and it applies to every device in it.\n\n"
        "This is open decision **P-1**, the one hard blocker in the integration: the Figma shows "
        "'Blocked websites (3)' and 'Always allowed' *on Riya's member screen*. BEFE cannot deliver that "
        "and cannot fake it - there is no per-device dimension to simulate with. The response therefore "
        "always states `appliesTo` so the UI cannot imply otherwise. Resolving P-1 means moving Websites to "
        "a family-level screen, or keeping it per-member with explicit 'applies to everyone' copy.\n\n"
        "`ADD` and `REMOVE` are deltas, merged by BEFE onto the current list (read-modify-write again - a "
        "raw PUT would drop every other domain). `REPLACE` sets the list outright and is meant for a "
        "manage-list screen that holds the whole list in hand."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
                    "schema": {"$ref": "#/definitions/ListsUpdateRequest"}}],
    "responses": dict(
        ok("The complete lists after the change", "ListsApiResponse", EX_LISTS),
        **errors(extra={"403": ("SH-40301", "Only the family admin may change the allow / deny lists"),
                        "409": ("SH-40903", "Domain is already on the other list")}),
    )}}

# ================= 5. GET /protection/activity =================
EX_ACT = ok_env({"familyId": "FAM1024", "membershipId": "MEM-0002",
    "range": {"days": 30, "from": "2026-11-07T00:00:00+05:30", "to": "2026-12-07T11:30:00+05:30",
              "granularity": "ROLLING_DAYS"},
    "counts": {"total": 44, "threats": 14, "scamLinks": 3, "content": 27, "ads": 0},
    "events": [
        {"eventId": "ev-91023", "category": "THREATS", "occurredAt": "2026-12-06T19:44:00+05:30",
         "domain": "parcel-fee-refund.top", "threatType": "PHISHING", "contentCategory": None,
         "appId": None, "sourceChannel": None,
         "narrative": "Tried to charge her card for a fake parcel fee", "seen": False},
        {"eventId": "ev-91018", "category": "SCAM_LINKS", "occurredAt": "2026-12-05T13:02:00+05:30",
         "domain": "bit.ly/x9kd2", "threatType": "PHISHING", "contentCategory": None, "appId": None,
         "sourceChannel": "UNKNOWN", "narrative": None, "seen": True}],
    "nextCursor": "eyJvZmZzZXQiOjUwfQ=="}, "Activity fetched")

P["/protection/activity"] = {"get": {
    "tags": ["Protection - activity"],
    "summary": "Blocked activity and counts - threats, scam links, content and ads in one feed",
    "operationId": "getProtectionActivity",
    "description": (
        "One feed over four different downstream sources: `/events/search` (dangerous websites), "
        "`/urlevents/search` (scam links), and `/content/search` + `/content/stats` for content and ads. "
        "BEFE normalises them into one `ActivityEvent` shape so the app renders one list.\n\n"
        "`countsOnly=true` returns `counts` without `events` - for the badges on the view page.\n\n"
        "**Known downstream limits, surfaced honestly in `range`:**\n"
        "- `/events/search` and `/urlevents/search` accept **`days=N` only**. A calendar month "
        "('Blocked this month') is **not expressible**; `granularity` returns `ROLLING_DAYS` so the UI "
        "labels it 'last 30 days' rather than 'this month'. `/content/search` does take a real range, so "
        "`granularity` is `CALENDAR` when only content and ad data is requested.\n"
        "- `/urlevents/search` has no published spec (register item W-1), so `sourceChannel` - the SMS / "
        "WhatsApp / browser origin the Figma shows - returns `UNKNOWN` until it arrives. The field exists "
        "so no contract change is needed when it does.\n"
        "- `narrative` ('What it tried') comes from the **BEFE** copy store (register items B-5, P-2), not "
        "from Whalebone, and is null when no template matches.\n"
        "- `seen` is BEFE-owned alert read state (register item B-6)."),
    "parameters": [P_MEMBER_OPT,
        {"name": "category", "in": "query", "required": False, "type": "array",
         "collectionFormat": "multi", "items": {"type": "string", "enum": ACT_CAT},
         "description": "Filter by category. Omit for all four."},
        {"name": "days", "in": "query", "required": False, "type": "integer", "default": 30,
         "maximum": 90, "description": "Rolling window. Whalebone caps event history at 90 days."},
        {"name": "countsOnly", "in": "query", "required": False, "type": "boolean", "default": False,
         "description": "Return counts without the event list."},
        {"name": "limit", "in": "query", "required": False, "type": "integer", "default": 50, "maximum": 200},
        {"name": "cursor", "in": "query", "required": False, "type": "string",
         "description": "Opaque cursor from `nextCursor`; wraps Whalebone's `scroll`."},
        P_TRACE],
    "responses": dict(
        ok("Activity and counts", "ActivityApiResponse", EX_ACT),
        **errors(extra={"501": ("SH-50100", "Content and ad counts are not available yet - Whalebone "
                                            "/content/* is unreleased (Requirements No. 12)")}),
    )}}

# ================= 6. POST /protection/pairing =================
EX_PAIR = ok_env({"membershipId": "MEM-0002", "action": "PAIR", "status": "ISSUED",
    "pairingToken": "wb-pair-7f3a9c2e-single-use", "expiresAt": "2026-12-07T11:45:00+05:30",
    "previousTokenInvalidated": True}, "Pairing token issued")

P["/protection/pairing"] = {"post": {
    "tags": ["Protection - pairing"],
    "summary": "Issue (PAIR) or revoke (UNPAIR) the Whalebone app pairing token",
    "operationId": "updateProtectionPairing",
    "description": (
        "**The Whalebone API key must never reach the handset.** BEFE calls `pair-app` server-side and "
        "returns only the short-lived, single-use pairing token the app needs. A second `PAIR` invalidates "
        "the previous token - `previousTokenInvalidated` says so, so the UI can warn before reissuing to a "
        "device that may still be waiting.\n\n"
        "`UNPAIR` revokes at Whalebone. On-device features (`DNS_NOT_RUNNING`, `VPN_NOT_ALLOWED`, "
        "`ACCESSIBILITY_NOT_RUNNING`, `APP_NOT_PAIRED`) then report as inactive through "
        "`FeatureState.inactivityReason`, which is how the app knows to prompt for pairing rather than "
        "showing a broken toggle."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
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
    "code": s("string", "SH-xxxxx error code", example="SH-40301"),
    "message": s("string"), "field": s("string", "Offending field, when applicable")}}
D["ErrorResponse"] = {"type": "object", "properties": {
    "data": {"type": "object", "description": "null on failure"},
    "traceId": s("string"), "status": s("string", enum=["FAILURE"]), "message": s("string"),
    "errors": {"type": "array", "items": {"$ref": "#/definitions/ApiError"}},
    "statusCode": s("integer", format="int32")}}

D["Actor"] = {"type": "object", "description": "Who performed the action. BEFE-owned (register item B-2).",
              "properties": {"membershipId": s("string"), "name": s("string", "Display name from UCM")}}

D["Consent"] = {"type": "object", "description":
    "Consent state machine, BEFE-owned (register item B-3). Whalebone has no concept of consent. "
    "`NOT_REQUIRED` is the admin acting on their own device.",
    "properties": {"status": s("string", enum=CONSENT),
                   "requestedAt": s("string", format="date-time"),
                   "respondedAt": s("string", format="date-time")}}

D["FeatureState"] = {"type": "object", "properties": {
    "feature": s("string", enum=FEATURES),
    "status": s("string", "ACTIVE = working. BLOCKED = blocking right now. NOT_CONFIGURED = service on but "
                          "nothing selected. DISABLED = service off. UNKNOWN = downstream value we do not "
                          "recognise.", enum=FEAT_STATUS),
    "inactivityReason": s("string", "Why it is not ACTIVE. Null when ACTIVE. This is what tells the app to "
                                    "prompt for a permission or for app pairing instead of showing a broken "
                                    "toggle.", enum=INACTIVITY),
    "blockedCount30d": s("integer", "Rolling 30-day blocked count, or null where no counter exists yet")}}

D["ServiceState"] = {"type": "object", "properties": {
    "service": s("string", enum=SERVICES),
    "enabled": s("boolean", "Derived from the Whalebone device tag array"),
    "enabledAt": s("string", "When this service was turned on. BEFE-owned (register item B-1) - Whalebone "
                             "stores no timestamp. Drives 'Since 13 Oct'.", format="date-time"),
    "enabledBy": {"$ref": "#/definitions/Actor"},
    "consent": {"$ref": "#/definitions/Consent"},
    "features": {"type": "array", "items": {"$ref": "#/definitions/FeatureState"}}}}

D["ThreatSetting"] = {"type": "object", "properties": {
    "threatType": s("string", enum=THREAT_TYPES), "blocked": s("boolean")}}

D["CategorySetting"] = {"type": "object", "description":
    "A UI content category. `contentTypes` shows which Whalebone content types it expands to, through the "
    "versioned BEFE category map (register item B-4) - included so the mapping is auditable from the payload "
    "rather than buried in config.",
    "properties": {
        "category": s("string", enum=CATEGORIES), "label": s("string", "Display label"),
        "blocked": s("boolean"),
        "contentTypes": {"type": "array", "items": s("string", enum=CONTENT_TYPES)},
        "scheduled": s("boolean", "True when a schedule entry exists for this category")}}

D["FilterSection"] = {"type": "object", "properties": {
    "threats": {"type": "array", "items": {"$ref": "#/definitions/ThreatSetting"},
                "description": "Device-safety threat types. Note `MALWARE_AND_SCAM_SITES` appears under "
                               "Parental Control in the Figma but is a threat type downstream - mismatch D-2."},
    "categories": {"type": "array", "items": {"$ref": "#/definitions/CategorySetting"}}}}

D["AppSetting"] = {"type": "object", "properties": {
    "appId": s("string", "Whalebone application id", example="tiktok"),
    "name": s("string", "Display name. **Whalebone's /applications response fields are undocumented** "
                        "(register item E-2); BEFE falls back to a local catalogue when only ids come back."),
    "iconUrl": s("string", "From the BEFE catalogue - Whalebone returns no icons"),
    "blocked": s("boolean")}}
D["AppsSection"] = {"type": "object", "properties": {
    "catalogueVersion": s("string", "Changes when the catalogue changes; lets the app cache it"),
    "apps": {"type": "array", "items": {"$ref": "#/definitions/AppSetting"}}}}

D["ScheduleEntry"] = {"type": "object", "properties": {
    "category": s("string", enum=CATEGORIES),
    "days": {"type": "array", "items": s("string", enum=DAYS)},
    "startTime": s("string", "Whole hours only, `HH:00`", example="20:00"),
    "endTime": s("string", "Whole hours only, `HH:00`", example="23:00")}}
D["ScheduleSection"] = {"type": "object", "properties": {
    "entries": {"type": "array", "items": {"$ref": "#/definitions/ScheduleEntry"}}}}

D["ListEntry"] = {"type": "object", "properties": {
    "domain": s("string"),
    "addedAt": s("string", "BEFE-owned - Whalebone stores domains only", format="date-time"),
    "addedByMembershipId": s("string", "BEFE-owned")}}
D["ListsSection"] = {"type": "object", "properties": {
    "scope": s("string", enum=["FAMILY"], description="Always FAMILY - see P-1"),
    "appliesTo": s("string", "Human-readable scope statement the UI must surface"),
    "allow": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"}},
    "deny": {"type": "array", "items": {"$ref": "#/definitions/ListEntry"}}}}

D["MemberProtection"] = {"type": "object", "properties": {
    "membershipId": s("string"), "name": s("string", "From UCM"),
    "msisdn": s("string", "Masked per Airtel PII policy"),
    "relationship": s("string", enum=["SELF", "SPOUSE", "SON", "DAUGHTER", "PARENT", "OTHER"]),
    "provisioned": s("boolean", "A Whalebone device exists. False = nothing created yet (normal before the "
                                "first ENABLE); the app shows 'Not turned on'."),
    "billable": s("boolean", "Billable at Whalebone. Note a device with `tags: []` is **still billable** - "
                             "only removing the member stops it."),
    "services": {"type": "array", "items": {"$ref": "#/definitions/ServiceState"}},
    "filter": {"$ref": "#/definitions/FilterSection"},
    "apps": {"$ref": "#/definitions/AppsSection"},
    "schedule": {"$ref": "#/definitions/ScheduleSection"}}}

D["ProtectionData"] = {"type": "object", "properties": {
    "familyId": s("string", "Whalebone subscription_id"),
    "membershipId": s("string", "Echoed when the request was member-scoped"),
    "scope": s("string", enum=["FAMILY", "MEMBER"]),
    "source": s("string", "Which downstream path served this. SUMMARY_API = one Whalebone call. "
                          "DEVICE_APIS = the 1+3n fallback. The contract is identical either way.",
                enum=["SUMMARY_API", "DEVICE_APIS", "MIXED"]),
    "catalogueVersion": s("string"),
    "generatedAt": s("string", format="date-time"),
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberProtection"}},
    "lists": {"$ref": "#/definitions/ListsSection"}}}
D["ProtectionApiResponse"] = api_wrap("ProtectionApiResponse", "ProtectionData")

D["ServicesActionRequest"] = {"type": "object", "required": ["services", "action"], "properties": {
    "membershipId": s("string", "Target member. Omit to apply to every member of the family (the "
                                "'disable all' sheet). Caller must be allowed to manage each target."),
    "services": {"type": "array", "minItems": 1, "items": s("string", enum=SERVICES),
                 "description": "Applied as ONE read-modify-write on the device tags, so they cannot drift."},
    "action": s("string", enum=["ENABLE", "DISABLE"]),
    "requestConsent": s("boolean", "ENABLE only. True sends a consent request and returns "
                                   "`consentStatus: PENDING` without touching Whalebone, rather than "
                                   "enabling immediately.")}}
D["ServiceActionResult"] = {"type": "object", "properties": {
    "membershipId": s("string"), "service": s("string", enum=SERVICES),
    "action": s("string", enum=["ENABLE", "DISABLE"]),
    "status": s("string", enum=["APPLIED", "UNCHANGED", "PENDING_CONSENT", "FAILED"]),
    "provisionedNow": s("boolean", "True when this call created the Whalebone device"),
    "billableNow": s("boolean", "Billing state after the call. Stays true after DISABLE - by design."),
    "enabledAt": s("string", format="date-time"),
    "consentStatus": s("string", enum=CONSENT),
    "message": s("string", "Including side effects, e.g. 'schedule cleared downstream'"),
    "errorCode": s("string")}}
D["ServicesActionData"] = {"type": "object", "properties": {
    "familyId": s("string"),
    "results": {"type": "array", "items": {"$ref": "#/definitions/ServiceActionResult"}}}}
D["ServicesActionApiResponse"] = api_wrap("ServicesActionApiResponse", "ServicesActionData")

D["FilterDelta"] = {"type": "object", "description": "Only what changed.", "properties": {
    "threats": {"type": "array", "items": {"$ref": "#/definitions/ThreatSetting"}},
    "categories": {"type": "array", "items": {"type": "object",
        "required": ["category", "blocked"],
        "properties": {"category": s("string", enum=CATEGORIES), "blocked": s("boolean")}}}}}
D["AppsDelta"] = {"type": "object", "description": "Only what changed.", "properties": {
    "block": {"type": "array", "items": s("string"), "description": "App ids to block"},
    "unblock": {"type": "array", "items": s("string"), "description": "App ids to unblock"}}}
D["SettingsUpdateRequest"] = {"type": "object", "required": ["membershipId"], "properties": {
    "membershipId": s("string", "Required - all three sections are per-device downstream."),
    "filter": {"$ref": "#/definitions/FilterDelta"},
    "apps": {"$ref": "#/definitions/AppsDelta"},
    "schedule": {"$ref": "#/definitions/ScheduleSection",
                 "description": "Full set of entries for the categories named; an empty `entries` clears them."}}}
D["SectionResult"] = {"type": "object", "properties": {
    "section": s("string", enum=["FILTER", "APPS", "SCHEDULE"]),
    "status": s("string", enum=["APPLIED", "UNCHANGED", "FAILED"]),
    "message": s("string"), "errorCode": s("string")}}
D["SettingsActionData"] = {"type": "object", "properties": {
    "membershipId": s("string"), "catalogueVersion": s("string"),
    "results": {"type": "array", "items": {"$ref": "#/definitions/SectionResult"}}}}
D["SettingsActionApiResponse"] = api_wrap("SettingsActionApiResponse", "SettingsActionData")

D["ListsUpdateRequest"] = {"type": "object", "required": ["action", "list", "domains"], "properties": {
    "action": s("string", enum=["ADD", "REMOVE", "REPLACE"]),
    "list": s("string", enum=["ALLOW", "DENY"]),
    "domains": {"type": "array", "minItems": 1, "items": s("string", example="khanacademy.org")}}}
D["ListsApiResponse"] = api_wrap("ListsApiResponse", "ListsSection")

D["ActivityCounts"] = {"type": "object", "properties": {
    "total": s("integer"), "threats": s("integer"), "scamLinks": s("integer"),
    "content": s("integer"), "ads": s("integer",
        "From /content/stats, which is unreleased - null until then. Note Whalebone counts a record once "
        "per content type AND once in total, so per-type counts can exceed total.")}}
D["ActivityRange"] = {"type": "object", "properties": {
    "days": s("integer"), "from": s("string", format="date-time"), "to": s("string", format="date-time"),
    "granularity": s("string", "ROLLING_DAYS when the data came from /events or /urlevents, which accept "
                               "`days=N` only - a calendar month cannot be requested. CALENDAR when only "
                               "/content data was used.", enum=["ROLLING_DAYS", "CALENDAR"])}}
D["ActivityEvent"] = {"type": "object", "properties": {
    "eventId": s("string"), "category": s("string", enum=ACT_CAT),
    "occurredAt": s("string", format="date-time"), "domain": s("string"),
    "threatType": s("string", enum=THREAT_TYPES), "contentCategory": s("string", enum=CATEGORIES),
    "appId": s("string"),
    "sourceChannel": s("string", "Where a scam link arrived. UNKNOWN until the url-events spec arrives "
                                 "(register item W-1).", enum=["SMS", "WHATSAPP", "BROWSER", "EMAIL", "UNKNOWN"]),
    "narrative": s("string", "'What it tried'. From the BEFE copy store (B-5 / P-2), not Whalebone. "
                             "Null when no template matches."),
    "seen": s("boolean", "BEFE-owned alert read state (register item B-6)")}}
D["ActivityData"] = {"type": "object", "properties": {
    "familyId": s("string"), "membershipId": s("string"),
    "range": {"$ref": "#/definitions/ActivityRange"},
    "counts": {"$ref": "#/definitions/ActivityCounts"},
    "events": {"type": "array", "items": {"$ref": "#/definitions/ActivityEvent"}},
    "nextCursor": s("string", "Null when there is no more")}}
D["ActivityApiResponse"] = api_wrap("ActivityApiResponse", "ActivityData")

D["PairingRequest"] = {"type": "object", "required": ["membershipId", "action"], "properties": {
    "membershipId": s("string"), "action": s("string", enum=["PAIR", "UNPAIR"])}}
D["PairingData"] = {"type": "object", "properties": {
    "membershipId": s("string"), "action": s("string", enum=["PAIR", "UNPAIR"]),
    "status": s("string", enum=["ISSUED", "REVOKED"]),
    "pairingToken": s("string", "Single-use, short-lived. The Whalebone API key is never returned."),
    "expiresAt": s("string", format="date-time"),
    "previousTokenInvalidated": s("boolean", "True when an earlier token was superseded")}}
D["PairingApiResponse"] = api_wrap("PairingApiResponse", "PairingData")

json.dump(spec, open(OUT, "w"), indent=2, ensure_ascii=False)
ops = sum(len(v) for v in P.values())
print("paths:", len(P), "ops:", ops, "defs:", len(D))
print("wrote", OUT)
# integrity: every $ref resolves
import re
txt = open(OUT).read()
refs = set(re.findall(r'"#/definitions/([A-Za-z]+)"', txt))
missing = refs - set(D)
print("unresolved refs:", missing or "none")
