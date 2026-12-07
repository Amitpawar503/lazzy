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

## v3.0 - the write bodies, made one shape

v2.0 cut the operation count. v3.0 fixes what the **bodies** were like to consume. Four POST bodies
used four different idioms for the same idea - "set these flags on this member":

| v2.0 | Idiom |
|---|---|
| `/protection/services` | `{services:[...], action:"ENABLE"}` - subjects plus one shared verb |
| `/protection/settings` filter | `{categories:[{category, blocked:true}]}` - per-item boolean |
| `/protection/settings` apps | `{block:[...], unblock:[...]}` - two parallel arrays |
| `/protection/lists` | `{action:"ADD", list:"DENY", domains:[...]}` - verb plus which-list plus items |

v3.0 uses **one** idiom everywhere: an array of `{subject, desiredState}`.

```json
"services": [ { "service": "DEVICE_SAFETY",  "enabled": true  } ],
"apps":     [ { "appId":   "tiktok",         "blocked": true  } ],
"allow":    [ { "domain":  "khanacademy.org","listed":  true  } ]
```

The flag is named for what it does - `enabled` for a service, `blocked` for something you block,
`listed` for list membership - so one rule covers all of them with no false uniformity.

**Three things that idiom fixes, beyond looking tidier:**

1. **You can now enable one service and disable another in one call.** v2.0 had a single `action` for
   the whole `services` array, so turning Ad Blocking on while turning Parental Control off took two
   round-trips, and the two could interleave with a concurrent write.
2. **`block` and `unblock` containing the same app id was undefined.** The boolean form makes that
   state unrepresentable instead of leaving it to whoever implements the handler.
3. **`ENABLE` / `DISABLE` / `ADD` / `REMOVE` verbs are gone.** The desired state *is* the request, so
   there is no verb to disagree with the payload.

**The writes also merge.** `POST /protection/services` and `POST /protection/settings` become one
`POST /protection`, mirroring `GET /protection` - the same sections in, the same sections out. Beyond
symmetry this removes a sequencing trap: in v2.0, enabling Parental Control and setting the content
filter were two calls, and the second returned `404 SH-40402` if the first had not provisioned the
device yet, so the app had to order them and handle the race. One call now provisions and applies in
one pass, reporting per section.

**Scope is an explicit list of members.** In v2.0, *omitting* `membershipId` meant "apply to every
member of the family". A client that dropped the field - a null-stripping serialiser, an unset
variable - silently disabled protection for the whole family instead of failing. v3.0 takes
`membershipIds`, required with at least one entry.

There is deliberately **no `scope: FAMILY` flag.** It would be meaningful for `services` and
meaningless for the three per-device sections, producing a body that passes the schema and is then
rejected at runtime - the thing a schema is supposed to prevent. An explicit list keeps **every
section valid for every request**, and means a member added between the read and the write is never
silently swept in.

**Consent became its own operation.** v2.0 carried `requestConsent: true` beside `action: ENABLE` - a
boolean that changed the verb, and which made the meaningless `{action: DISABLE, requestConsent: true}`
a valid request. Requesting consent touches no settings, makes no Whalebone call and starts no billing,
so it is a different operation: `POST /protection/consent`. The write returns `412 SH-41201` to point
you at it.

**Schema strictness.** Every request object now declares `required` and
`additionalProperties: false`, every enum field has a description, and the whole-hour schedule
constraint is a `pattern` rather than prose. Before this, `{"categories":[{}]}` was schema-valid and a
`membershipID` typo was silently ignored; both are now `400`s the client can see at generation time.

**Breaking change, taken deliberately now.** Layer-3 is not built yet - the build order starts with
the BEFE store and `GET /protection`. Breaking the write bodies today costs nothing; breaking them in
integration week costs a release.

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

## Nullability

Swagger 2.0 has no `nullable` keyword. Several fields here are genuinely null in normal responses -
`errors` on success, `data` on failure, `inactivityReason` when a feature is ACTIVE, `errorCode` when
nothing failed, `sourceChannel` until the url-events spec arrives - and typing them `{"type":"string"}`
means a strictly-validating generated client rejects the very response the API sends.

Every such field carries **`x-nullable: true`**, the extension swagger-codegen, openapi-generator,
NSwag and swagger-ui all honour, so clients emit a nullable type. The markings are derived from the
response examples by the generator, not maintained by hand, so an example carrying a null cannot
silently drift from the schema.

This is the clearest remaining argument for moving to OpenAPI 3.0, where `nullable: true` is native
rather than an extension - a separate decision with its own toolchain cost.

## When is a feature ACTIVE? (Whalebone's rules, normalised)

`enabled` on a service comes from the device tag. `ACTIVE` on a feature is a different question, and
this is why a screen can show a service on and a feature not working:

| Feature | ACTIVE requires |
|---|---|
| `DANGEROUS_DOMAINS` | DNS protection enabled **and running on the phone**, and at least one threat type blocked |
| `SCAM_LINKS` | URL inspection on **and** DNS protection enabled and running, and at least one threat type blocked |
| `CONTENT_FILTER` | DNS protection running, and at least one content type **other than** `advertisement` blocked |
| `APPLICATION_BLOCKING` | DNS protection running, and at least one app blocked |
| `AD_BLOCKING` | DNS protection running, and `advertisement` blocked |

`SCAM_LINKS` needs **both layers**: DNS protection blocks known scam and phishing domains, URL
inspection checks the full link the user opens. If either is off the feature is not active, which is
worth saying in the UI rather than showing a single ambiguous toggle.

Status meanings, straight from Whalebone: `ACTIVE` working · `BLOCKED` enabled but the phone is not
set up (permissions not granted, accessibility service not running, VPN not allowed) · `NOT_CONFIGURED`
enabled and the phone is fine, but nothing has been selected to filter · `DISABLED` the whole service
is off.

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
             "version": "3.0", "description": DESC},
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
    "summary": "The single protection write - services, content filter, apps and schedule in one call",
    "operationId": "updateProtection",
    "description": (
        "Mirrors `GET /protection`: the same four sections go in that come out. Replaces the v2.0 "
        "`POST /protection/services` and `POST /protection/settings`.\n\n"
        "**One idiom.** Every section is an array of `{subject, desiredState}`. There is no "
        "`ENABLE`/`DISABLE`/`ADD`/`REMOVE` verb - the desired state *is* the request, so nothing can "
        "disagree with the payload, and you can enable one service while disabling another in the "
        "same call.\n\n"
        "**Send only what changes.** Every Whalebone PUT behind this endpoint is a full replacement, "
        "so BEFE pre-reads the current object, merges your change and writes the complete object "
        "back. Send `{\"categories\":[{\"category\":\"SOCIAL_MEDIA\",\"blocked\":true}]}` and the "
        "other nineteen content types are untouched. A naive pass-through would have marked them all "
        "*not blocked* - silently switching off adult-content filtering, the device-safety threat "
        "types and `advertisement`, which **is** ad blocking. One toggle, three services off.\n\n"
        "**`schedule` is the one exception: it replaces the whole schedule.** Whalebone schedule "
        "entries have no id, so there is nothing stable to merge on. `[]` clears it. This asymmetry is "
        "in the data, not a design choice, so it is named here rather than hidden.\n\n"
        "**Provisioning is handled.** If the member has no Whalebone device, enabling a service in "
        "this call creates it first - `provisionedNow` and `billableNow` say what happened. In v2.0 "
        "this was two calls and the second failed with `404` if the app got the order wrong.\n\n"
        "**Scope is an explicit list.** `membershipIds` is required with at least one entry. Apply "
        "one change to several members by listing them; 'turn everything off for the whole family' is "
        "that list with every member in it. There is deliberately no `scope: FAMILY` flag: it would "
        "be meaningful for `services` and meaningless for the three per-device sections, giving a body "
        "that passes the schema and then fails at runtime. And in v2.0, *omitting* `membershipId` "
        "meant the whole family, so a dropped field silently disabled protection for everyone.\n\n"
        "**Partial application.** Nothing is rolled back - Whalebone has no transaction - so `status` "
        "is `PARTIAL` and every entry in `results[]` names its own section, subject and outcome."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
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
        "Family device limit reached (Whalebone TOO_MANY_RECORDS) - the limit itself is undocumented, "
        "register item W-3", 409, "membershipIds")}}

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
    "summary": "Ask one or more members to consent to a service being turned on",
    "operationId": "requestProtectionConsent",
    "description": (
        "Sends the consent request to each member's own phone. **No Whalebone call is made** - nothing "
        "is enabled and nothing becomes billable until the member accepts. Whalebone has no concept of "
        "consent, so this is entirely BEFE state.\n\n"
        "This is a **separate operation, not a flag on the write**, which is the point. In v2.0 it was "
        "`requestConsent: true` sitting beside `action: ENABLE` - a boolean that changed the verb, and "
        "which also made the meaningless `{action: DISABLE, requestConsent: true}` a valid request. "
        "Requesting consent touches no settings, makes no downstream call and starts no billing, so it "
        "is a different operation and gets its own endpoint.\n\n"
        "Call it when `POST /protection` returns **`412 SH-41201`**. A member who has already accepted "
        "is returned as `ACCEPTED` with no request sent, so this is safe to call without checking "
        "first. Requests expire after 7 days; sending again to a `PENDING` member re-sends and resets "
        "the clock.\n\n"
        "Consent is not required for the admin's own device - that returns `NOT_REQUIRED`."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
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
    "summary": "Set domains on the family allow / deny list (admin only)",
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
        "**Same idiom as every other write:** `{domain, listed}`. `listed: true` puts a domain on the "
        "list, `false` takes it off, and BEFE merges onto the current list - a raw PUT would drop every "
        "other domain, since Whalebone replaces the whole list.\n\n"
        "v2.0 also had a `REPLACE` action. It is **removed**, not renamed. On a list shared by the whole "
        "family, replace is a lost update waiting to happen: the admin reads the list, another change "
        "lands, and the replace silently deletes it. The delta form is both simpler and safer, and a "
        "manage-list screen already holds the current list from the read, so it can send the difference."),
    "parameters": [P_IDEM, P_TRACE,
                   {"name": "body", "in": "body", "required": True,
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
        "- **`/content/search` and `/content/stats` are specified and due 2026-12-18.** Until then "
        "`category=CONTENT` and `category=ADS` return `501 SH-50100`; `THREATS` and `SCAM_LINKS` work "
        "now. Those two content endpoints *do* take `timestamp_from`/`timestamp_to`, so once live a "
        "calendar month is expressible for content and ads - `granularity` returns `CALENDAR` when a "
        "request is served from them alone.\n"
        "- `outcome: BYPASSED`, `blockedBy` and `isThreat` come from the content records "
        "(`action`, `blocked_by`, `threat`) and are only populated for CONTENT and ADS.\n"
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
    "feature": s("string", "Normalised from the Summary API's `name`: `dangerous-domains`, "
                           "`scam-links`, `content-filter`, `application-blocking`, `ad-blocking`. "
                           "`SCHEDULE` is BEFE-only - Whalebone reports no feature status for "
                           "schedules, so it is derived from whether any schedule entry exists.",
                 enum=FEATURES),
    "status": s("string", "ACTIVE = working. BLOCKED = blocking right now. NOT_CONFIGURED = service on but "
                          "nothing selected. DISABLED = service off. UNKNOWN = downstream value we do not "
                          "recognise.", enum=FEAT_STATUS),
    "inactivityReason": s("string",
        "Why it is not ACTIVE. Null when ACTIVE - Whalebone nulls or omits it in that case. This is "
        "what tells the app to prompt for a permission or for app pairing instead of showing a broken "
        "toggle.\n\n"
        "Only three values are **documented** by Whalebone: `INSUFFICIENT_PERMISSIONS`, "
        "`CONTENT_FILTER_NOT_CONFIGURED`, `APP_FILTER_NOT_CONFIGURED`. The rest are **inferred** from "
        "the prose describing the `blocked` status ('permissions were not granted, accessibility "
        "service not running, VPN not allowed') plus BEFE-owned states, and may never be emitted. "
        "The list is open-ended downstream, so anything unrecognised normalises to `UNKNOWN` rather "
        "than failing.", enum=INACTIVITY),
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

HOUR_PATTERN = "^([01][0-9]|2[0-3]):00$"
D["ScheduleEntry"] = {"type": "object", "title": "ScheduleEntry",
    "description": "One blocking window. Used in both directions.",
    "properties": {
        "category": s("string", "Which content category this window applies to.", enum=CATEGORIES),
        "days": {"type": "array", "minItems": 1, "items": s("string", "Day of week.", enum=DAYS),
                 "description": "Days the window applies on."},
        "startTime": s("string", "Whole hours only - the pattern enforces it, so a bad value fails in "
                                 "the client rather than as a 400 from Whalebone.",
                       example="20:00", pattern=HOUR_PATTERN),
        "endTime": s("string", "Whole hours only.", example="23:00", pattern=HOUR_PATTERN)},
    "required": ["category", "days", "startTime", "endTime"]}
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

# ---------- request bodies: one idiom, strict schemas ----------
# Every request object: `required` declared, additionalProperties false (so a typo is a 400, not a
# silent no-op), every enum described, every format constraint machine-checkable.

def strict(title, desc, props, required):
    return {"type": "object", "title": title, "description": desc, "properties": props,
            "required": required, "additionalProperties": False}

FLAG_RULE = ("The flag is named for what it does - `enabled` for a service, `blocked` for something "
             "you block, `listed` for list membership.")

D["ServiceToggle"] = strict("ServiceToggle",
    "Desired state of one service. " + FLAG_RULE,
    {"service": s("string", "Which service.", enum=SERVICES),
     "enabled": s("boolean", "true turns it on - provisioning the Whalebone device if needed, which "
                             "starts billing. false removes the tag; the device stays provisioned and "
                             "**stays billable**.")},
    ["service", "enabled"])

D["ThreatToggle"] = strict("ThreatToggle",
    "Desired state of one device-safety threat type.",
    {"threatType": s("string", "Which threat type. Whalebone's list is open-ended; an unrecognised "
                               "value is rejected rather than silently dropped.", enum=THREAT_TYPES),
     "blocked": s("boolean", "true blocks it.")},
    ["threatType", "blocked"])

D["CategoryToggle"] = strict("CategoryToggle",
    "Desired state of one content category. BEFE expands the category to Whalebone content types "
    "through the versioned category map, so the app never names a content type.",
    {"category": s("string", "Which of the 7 UI content categories.", enum=CATEGORIES),
     "blocked": s("boolean", "true blocks every content type the category maps to.")},
    ["category", "blocked"])

D["AppToggle"] = strict("AppToggle",
    "Desired state of one app. Replaces v2.0's `block[]` / `unblock[]` pair, where the same id in "
    "both arrays was undefined - here that state cannot be expressed.",
    {"appId": s("string", "App id from the catalogue returned by `GET /protection?include=APPS`.",
                example="tiktok"),
     "blocked": s("boolean", "true blocks it.")},
    ["appId", "blocked"])

D["FilterWrite"] = strict("FilterWrite",
    "Content filter and device-safety threat changes. Send only what changes; BEFE merges.",
    {"threats": {"type": "array", "minItems": 1,
                 "items": {"$ref": "#/definitions/ThreatToggle"},
                 "description": "Device-safety threat types."},
     "categories": {"type": "array", "minItems": 1,
                    "items": {"$ref": "#/definitions/CategoryToggle"},
                    "description": "Content categories."}},
    [])

D["ProtectionWriteRequest"] = strict("ProtectionWriteRequest",
    "The single protection write. Same four sections as `GET /protection` returns. Every section is "
    "an array of `{subject, desiredState}`; omitted sections are untouched. " + FLAG_RULE + "\n\n"
    "Scope is an explicit list of members, so **every section is valid for every request** - there is "
    "no field combination that passes the schema and then fails at runtime, and no missing field that "
    "means 'everyone'.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string"),
        "description": "Which members this write applies to. **Required, minimum one.** Apply the "
                       "same change to several members by listing them; 'turn everything off for the "
                       "whole family' is this list with every member in it, which the app already has "
                       "from `GET /protection`. Stating the members explicitly also means a member "
                       "added between the read and the write is never silently included. The caller "
                       "must be allowed to manage every member listed."},
     "services": {"type": "array", "minItems": 1,
                  "items": {"$ref": "#/definitions/ServiceToggle"},
                  "description": "Applied as ONE read-modify-write on the device tag array, so two "
                                 "services cannot drift apart. Mixing true and false in one call is "
                                 "allowed and atomic."},
     "filter": {"$ref": "#/definitions/FilterWrite"},
     "apps": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/AppToggle"},
              "description": "Merged onto the current blocked set."},
     "schedule": {"type": "array", "items": {"$ref": "#/definitions/ScheduleEntry"},
                  "description": "**REPLACES the whole schedule** - the one section that is not a "
                                 "merge, because Whalebone schedule entries carry no id to merge on. "
                                 "`[]` clears it. A schedule only bites on a category that is blocked "
                                 "in `filter`; BEFE validates that before writing."}},
    ["membershipIds"])

D["WriteResult"] = {"type": "object", "title": "WriteResult", "properties": {
    "section": s("string", "Which section this outcome belongs to.",
                 enum=["SERVICES", "FILTER", "APPS", "SCHEDULE"]),
    "subject": s("string", "The service, threat type, category or app id this outcome is about - the "
                           "same value you sent, so results can be matched back without positional "
                           "guessing.", example="DEVICE_SAFETY"),
    "status": s("string", "APPLIED = changed. UNCHANGED = already in that state, no downstream write. "
                          "FAILED = see message and errorCode.",
                enum=["APPLIED", "UNCHANGED", "FAILED"]),
    "message": s("string", "Including side effects, e.g. 'schedule cleared downstream' when "
                           "PARENTAL_CONTROL is turned off."),
    "errorCode": s("string", "SH-xxxxx when status is FAILED, else null.")}}

D["MemberWriteOutcome"] = {"type": "object", "title": "MemberWriteOutcome", "properties": {
    "membershipId": s("string"),
    "provisionedNow": s("boolean", "True when this call created the member's Whalebone device - the "
                                   "moment billing starts."),
    "billableNow": s("boolean", "Billing state after the call. Stays true after turning everything "
                                "off; only removing the member stops it."),
    "results": {"type": "array", "items": {"$ref": "#/definitions/WriteResult"},
                "description": "One entry per subject you sent, for this member."}}}

D["ProtectionWriteData"] = {"type": "object", "title": "ProtectionWriteData", "properties": {
    "catalogueVersion": s("string", "Tells the app whether its copy of the category and app "
                                    "catalogues is current."),
    "members": {"type": "array", "items": {"$ref": "#/definitions/MemberWriteOutcome"},
                "description": "One entry per member you listed - the same shape as the read's "
                               "`members[]`, so outcomes line up with status."}}}
D["ProtectionWriteApiResponse"] = api_wrap("ProtectionWriteApiResponse", "ProtectionWriteData")

D["ConsentRequest"] = strict("ConsentRequest",
    "Which members to ask, and for which services. Both required - there is no form of this request "
    "that means 'everyone' or 'everything'.",
    {"membershipIds": {"type": "array", "minItems": 1, "items": s("string"),
        "description": "Members to ask. The caller must be allowed to manage each one."},
     "services": {"type": "array", "minItems": 1, "items": s("string", "Service.", enum=SERVICES),
        "description": "Services to ask about. No `enabled` flag here: requesting consent has only "
                       "one direction, so a boolean would have nothing to express."}},
    ["membershipIds", "services"])

D["ConsentResult"] = {"type": "object", "title": "ConsentResult", "properties": {
    "membershipId": s("string"),
    "service": s("string", "Which service this consent covers.", enum=SERVICES),
    "consentStatus": s("string", "State after the call.", enum=CONSENT),
    "requestedAt": s("string", "When the request was sent, or null if none was needed.",
                     format="date-time"),
    "expiresAt": s("string", "Requests expire after 7 days.", format="date-time"),
    "message": s("string"),
    "errorCode": s("string", "SH-xxxxx when this entry failed, else null.")}}
D["ConsentData"] = {"type": "object", "title": "ConsentData", "properties": {
    "results": {"type": "array", "items": {"$ref": "#/definitions/ConsentResult"},
                "description": "One entry per member x service combination requested."}}}
D["ConsentApiResponse"] = api_wrap("ConsentApiResponse", "ConsentData")

D["DomainToggle"] = strict("DomainToggle",
    "Desired list membership of one domain. " + FLAG_RULE,
    {"domain": s("string", "Bare domain, no scheme or path.", example="khanacademy.org"),
     "listed": s("boolean", "true puts it on the list, false takes it off.")},
    ["domain", "listed"])

D["ListsWriteRequest"] = strict("ListsWriteRequest",
    "Family allow / deny list changes. Always family-scoped - the path says so, and Whalebone has no "
    "per-device list - so there is no `target`. Merged onto the current lists; v2.0's `REPLACE` is "
    "removed because replace on a family-shared list is a lost update waiting to happen.",
    {"allow": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
               "description": "Always-allowed domains."},
     "deny": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/DomainToggle"},
              "description": "Always-blocked domains."}},
    [])
D["ListsApiResponse"] = api_wrap("ListsApiResponse", "ListsSection")

D["CountByKey"] = {"type": "object", "title": "CountByKey", "properties": {
    "key": s("string", "Content category, or app id.", example="GAMBLING"),
    "count": s("integer")}}

D["ActivityCounts"] = {"type": "object", "properties": {
    "total": s("integer"), "threats": s("integer"), "scamLinks": s("integer"),
    "byCategory": {"type": "array", "items": {"$ref": "#/definitions/CountByKey"},
                   "description": "Per content category, highest first - from `/content/stats` "
                                  "`content_types[]`, mapped through the category map."},
    "byApp": {"type": "array", "items": {"$ref": "#/definitions/CountByKey"},
              "description": "Per app, highest first - from `/content/stats` `apps[]`. Lets the UI "
                             "show 'TikTok: 5 blocks' without a second call."},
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
    "outcome": s("string", "From the content record's `action`. BLOCKED = the request was stopped. "
                           "**BYPASSED = a blocked domain was let through** - Whalebone reports this as "
                           "`action: allow`, and it is the only signal that a block was circumvented, "
                           "so it is surfaced rather than filtered out.",
                 enum=["BLOCKED", "BYPASSED"]),
    "blockedBy": {"type": "array", "items": s("string", enum=["CONTENT_TYPE", "APP", "DENY_LIST"]),
                  "description": "What the domain matched: a blocked content type, a blocked app, or "
                                 "the family's deny list. Lets the UI say *why* something was "
                                 "blocked, and tells an admin when their own deny list caused it."},
    "isThreat": s("boolean", "From the content record's `threat`. True when the domain was **also** "
                             "blocked as a security threat, so one event can legitimately appear "
                             "under both Device Safety and Parental Control."),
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

D["PairingRequest"] = strict("PairingRequest",
    "Pairing is always for exactly one member, so it takes a single `membershipId` rather than the "
    "`membershipIds` list the protection write uses - there is no multi-member pairing.",
    {"membershipId": s("string", "The member whose app is being paired."),
     "action": s("string", "PAIR issues a single-use token. UNPAIR revokes at Whalebone.",
                 enum=["PAIR", "UNPAIR"])},
    ["membershipId", "action"])
D["PairingData"] = {"type": "object", "properties": {
    "membershipId": s("string"), "action": s("string", enum=["PAIR", "UNPAIR"]),
    "status": s("string", enum=["ISSUED", "REVOKED"]),
    "pairingToken": s("string", "Single-use, short-lived. The Whalebone API key is never returned."),
    "expiresAt": s("string", format="date-time"),
    "previousTokenInvalidated": s("boolean", "True when an earlier token was superseded")}}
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
