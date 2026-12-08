#!/usr/bin/env python3
"""Bring BEFE Layer-1 and Layer-2 onto FSC swagger v2.2.

Run from docs/family-safety:  python3 -I tools/apply-fsc-v22.py

Idempotent: re-running on an already-patched spec is a no-op. Every assumption
about the input is asserted, so a surprise in either spec fails the run instead
of producing a quietly wrong contract.

WHAT CHANGED DOWNSTREAM (FSC v2.1 -> v2.2), and what each change costs BEFE:

1. Every array field was de-pluralised.
      familyMemberPojos        -> familyMembers
      memberPojos              -> members
      deviceStatusInfos        -> deviceStatusInfo
      historyInfos             -> historyInfo
      responseCheckinDatas     -> responseCheckinData
      responseCheckinInfos     -> responseCheckinInfo
      responseSosDatas         -> responseSosData
      sosAcknowledgementDatas  -> sosAcknowledgementData
   This breaks every BEFE downstream parser. It does NOT change BEFE's own
   app-facing field names: Layer-1 still returns `historyInfos`, because
   renaming an app-facing field breaks shipped builds for no gain. The rename
   is absorbed in the FSC client, which is the whole point of having a BEFE.

2. Device status was regrouped: the flat batteryStatus / ringerStatus /
   networkStrength / networkType / lastSeenOnNetworkTime / unreachability
   fields moved into deviceBattery{}, deviceRinger{}, deviceNetwork{}, each
   carrying its own capturedAt; permissions became a typed array; location and
   networkLastLocation became typed DeviceLocation objects.

   The trap: FSC's `batteryStatus` used to be the percentage and is now a
   COARSE ENUM (CRITICAL..FULL/CHARGING/UNKNOWN), with the number moved to
   deviceBattery.batteryPercent. Layer-1 also has a `batteryStatus`, holding
   the percentage as a string ("82"). Same name, different meaning, no type
   error on either side - a pass-through would put "LOW" where the app parses
   a number, and nothing would fail loudly. Layer-1's batteryStatus therefore
   reads deviceBattery.batteryPercent, and the new enum is exposed separately
   as `batteryLevel`.

3. Members now carry services[{service, available, working}], which is the
   source Layer-1's ServiceStatus has been waiting for since v1.0.

4. GET /device/status/fetch accepts `properties` to fetch a subset of fields.

5. Fraud alert APIs were added. They are deliberately NOT wired into Layer-1
   or Layer-2 - see befe-fraud-swagger.json and FSC-v2.2-BEFE-Impact-Analysis.md
   for why. Layer-1's existing activeAlert/FRAUD_SPAM roll-up is the handoff.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swagger_html import write_html

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    return json.load(io.open(os.path.join(HERE, name), encoding="utf-8"))


def save(spec, name, title):
    io.open(os.path.join(HERE, name), "w", encoding="utf-8").write(
        json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    write_html(spec, os.path.join(HERE, name.replace(".json", ".html")), title)


def s(t, desc, **kw):
    out = {"type": t, "description": desc}
    out.update(kw)
    return out


# --- the enum maps FSC v2.2 forces on us -------------------------------------
# Kept here, in code, because each one loses information and the loss should be
# reviewable rather than buried in a service class.

STRENGTH_MAP = {           # FSC 6 buckets -> the 4 the app already switches on
    "NO_SIGNAL": "NONE", "POOR": "WEAK", "MODERATE": "MODERATE",
    "GOOD": "STRONG", "EXCELLENT": "STRONG", "UNKNOWN": "UNKNOWN",
}
REACH_MAP = {              # FSC vocabulary -> Layer-1 vocabulary
    "REACHABLE": None,
    "UNREACHABLE_SWITCHED_OFF": "SWITCHED_OFF",
    "UNREACHABLE_NO_NETWORK": "NO_COVERAGE",
    "UNREACHABLE_AIRPLANE_MODE": "SWITCHED_OFF_OR_FLIGHT",
    "UNREACHABLE_UNKNOWN": "UNKNOWN",
    "UNKNOWN": "UNKNOWN",
}
SERVICE_MAP = {            # FSC service name -> Layer-1 ServiceStatus.service
    "Check_ins": "CHECKIN", "SOS": "SOS",
    "Fraud_Alert": "FRAUD_SPAM", "Device_Signal": "REACHABILITY",
}

STRENGTH_NOTE = ("Mapped from FSC `deviceNetwork.networkStrength`: "
                 + ", ".join("%s->%s" % kv for kv in sorted(STRENGTH_MAP.items()))
                 + ". GOOD and EXCELLENT both arrive as STRONG - the app has no "
                   "fifth bar to show, so the distinction is dropped here rather "
                   "than in the UI.")
REACH_NOTE = ("Mapped from FSC `deviceNetwork.unreachability`: "
              + ", ".join("%s->%s" % (k, v or "null") for k, v in sorted(REACH_MAP.items()))
              + ". BATTERY_DEAD and INACTIVE_NUMBER have NO source in FSC v2.2 - "
                "they came from the Network reachability API and are never "
                "returned until that binding is confirmed (see open item N-1).")


# ============================ LAYER 1 =========================================

def patch_layer1():
    spec = load("befe-layer1-swagger.json")
    assert spec["swagger"] == "2.0"
    if spec["info"]["version"] == "1.4":
        print("  layer-1 already at v1.4")
        return spec
    assert spec["info"]["version"] == "1.3", spec["info"]["version"]
    D = spec["definitions"]

    # --- DeviceStatus: absorb the regrouped signals -------------------------
    dsp = D["DeviceStatus"]["properties"]
    assert set(dsp) == {"batteryStatus", "ringerStatus", "networkStrength",
                        "lastSeenOnNetworkTime", "unreachability", "permissions",
                        "location", "networkLastLocation"}, sorted(dsp)

    dsp["batteryStatus"]["description"] = (
        "Battery % as a string, e.g. '82' (null if unknown). Sourced from FSC "
        "`deviceBattery.batteryPercent`, NOT from FSC's own `batteryStatus`, "
        "which is a coarse enum of the same name - see `batteryLevel`.")
    dsp["ringerStatus"]["enum"] = ["NORMAL", "VIBRATE", "SILENT", "DND", "UNKNOWN"]
    dsp["ringerStatus"]["description"] = (
        "Ringer mode. DND is new in v1.4 and matters: a phone on DND does not "
        "ring for a check-in or an SOS, so it is a safety signal, not cosmetic.")
    dsp["networkStrength"]["enum"] = ["STRONG", "MODERATE", "WEAK", "NONE", "UNKNOWN"]
    dsp["networkStrength"]["description"] = STRENGTH_NOTE
    dsp["unreachability"]["enum"] = ["SWITCHED_OFF", "NO_COVERAGE",
                                     "SWITCHED_OFF_OR_FLIGHT", "BATTERY_DEAD",
                                     "INACTIVE_NUMBER", "UNKNOWN"]
    dsp["unreachability"]["description"] = "Why unreachable; null = reachable. " + REACH_NOTE
    dsp["permissions"]["description"] = (
        "Roll-up of the OS permissions that safety features need: ENABLED (all "
        "granted), PARTIAL (at least one denied), DISABLED (none granted). "
        "Derived by BEFE from FSC `permissions[]`; `permissionDetail` carries "
        "which ones.")
    dsp["location"]["description"] = (
        "Whether a device (GPS) fix is available: 'Available' / null. FSC v2.2 "
        "returns full coordinates here; the aggregate deliberately reduces them "
        "to availability. Home shows presence, not position, and coordinates on "
        "a family-wide screen are a privacy exposure nobody asked for. The live "
        "fix is served per-SOS by Layer-2 GET /sos.")
    dsp["networkLastLocation"]["description"] = (
        "Whether a network (LBS) fix is available: 'Available' / null. Reduced "
        "from coordinates for the same reason as `location`.")

    # new fields, all additive
    dsp["batteryLevel"] = s("string",
        "Coarse battery bucket from FSC `deviceBattery.batteryStatus`. New in "
        "v1.4 - lets the app colour the battery pill without parsing the "
        "percentage, and is the only battery signal present when the percentage "
        "is not reported.",
        enum=["CRITICAL", "LOW", "MEDIUM", "HIGH", "FULL", "CHARGING", "UNKNOWN"])
    dsp["charging"] = s("boolean",
        "True when `batteryLevel` is CHARGING. Hoisted to its own field because "
        "'charging' and 'how full' are two different questions and the enum can "
        "only answer one at a time.")
    dsp["networkType"] = s("string",
        "Radio / bearer the device is on. New in v1.4 - FSC has always had it, "
        "Layer-1 never exposed it; the member page needs it to explain a weak "
        "signal.",
        enum=["5G", "4G", "LTE", "3G", "2G", "WIFI", "NONE", "UNKNOWN"])
    dsp["permissionDetail"] = {
        "type": "array", "items": {"$ref": "#/definitions/DevicePermission"},
        "description": "Per-permission grant state from FSC `permissions[]`. "
                       "This is what turns 'SOS is not working' into 'SOS needs "
                       "location permission'."}
    for fld, grp in (("batteryCapturedAt", "deviceBattery"),
                     ("ringerCapturedAt", "deviceRinger"),
                     ("networkCapturedAt", "deviceNetwork"),
                     ("locationCapturedAt", "location")):
        dsp[fld] = s("string",
            "When this signal was captured, from FSC `%s.capturedAt`. New in "
            "v1.4: each signal now carries its own age, so the UI can say which "
            "reading is stale instead of applying one timestamp to all of them."
            % grp, format="date-time")
    D["DeviceStatus"]["description"] = (
        "Per-member device + network status. Flat by design: FSC v2.2 groups "
        "these into deviceBattery / deviceRinger / deviceNetwork, and BEFE "
        "flattens them back out, because the grouping is a downstream detail "
        "and the app's screens read one signal at a time.")

    D["DevicePermission"] = {
        "type": "object", "title": "DevicePermission",
        "description": "One OS-permission state for a member's device (FSC v2.2).",
        "properties": {
            "permissionType": s("string", "The permission being reported.",
                                enum=["LOCATION", "BACKGROUND_LOCATION", "NOTIFICATION",
                                      "MOTION_FITNESS", "BATTERY_OPTIMISATION",
                                      "PRECISE_LOCATION"]),
            "status": s("string", "Grant state.",
                        enum=["GRANTED", "DENIED", "RESTRICTED", "NOT_REQUESTED", "UNKNOWN"]),
        },
        "required": ["permissionType", "status"]}

    # --- ServiceStatus: no longer source-pending ---------------------------
    ss = D["ServiceStatus"]
    ss["description"] = (
        "Per-service availability / health for one member. SOURCE BOUND in v1.4: "
        "FSC v2.2 returns services[{service, available, working}] on both "
        "family/get and member/get. " +
        "; ".join("FSC %s -> %s" % (k, v) for k, v in sorted(SERVICE_MAP.items())) +
        ". DEVICE_SAFETY and PARENTAL_CONTROLS come from Whalebone instead (see "
        "`protectionSummary` / `protection`). SAFE_TRIP still has no source and "
        "is never returned - open item N-2.")
    ss["properties"]["status"]["description"] = (
        "Derived by BEFE, not sent by FSC: NOT_AVAILABLE when available=false; "
        "WORKING when available && working; MISSING_PERMISSION when "
        "available && !working and `permissionDetail` explains why; NOT_WORKING "
        "when available && !working for any other reason. NOT_SUBSCRIBED is "
        "reserved for pack state and is not derivable from FSC v2.2.")
    ss["properties"]["missingPermission"]["description"] = (
        "The first DENIED / NOT_REQUESTED entry in `permissionDetail`, e.g. "
        "LOCATION when SOS is not working. Convenience only - the full list is "
        "in `deviceStatus.permissionDetail`.")

    # --- Member: carry services on the home cards --------------------------
    mp = D["Member"]["properties"]
    assert "services" not in mp
    mp["services"] = {"type": "array", "items": {"$ref": "#/definitions/ServiceStatus"},
                      "description": "Active-service availability / health. New in "
                                     "v1.4: FSC family/get now returns services per "
                                     "member, so the home cards get this without a "
                                     "second call."}

    # --- examples -----------------------------------------------------------
    home = spec["paths"]["/home"]["get"]["responses"]["200"]["examples"]["application/json"]

    def enrich(dev, **over):
        dev["batteryLevel"] = over.get("batteryLevel", "HIGH")
        dev["charging"] = over.get("charging", False)
        dev["networkType"] = over.get("networkType", "4G")
        dev["permissionDetail"] = over.get("permissionDetail", [
            {"permissionType": "LOCATION", "status": "GRANTED"},
            {"permissionType": "BACKGROUND_LOCATION", "status": "GRANTED"},
            {"permissionType": "NOTIFICATION", "status": "GRANTED"}])
        for k in ("batteryCapturedAt", "ringerCapturedAt", "networkCapturedAt"):
            dev[k] = over.get(k, dev["lastSeenOnNetworkTime"])
        dev["locationCapturedAt"] = over.get("locationCapturedAt", dev["lastSeenOnNetworkTime"])

    SERVICES_OK = [
        {"service": "CHECKIN", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None},
        {"service": "SOS", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None},
        {"service": "FRAUD_SPAM", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None},
        {"service": "REACHABILITY", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None}]

    enrich(home["currentMember"]["deviceStatus"], batteryLevel="HIGH")
    home["currentMember"]["services"] = SERVICES_OK

    dad = home["members"][0]
    enrich(dad["deviceStatus"], batteryLevel="CRITICAL", networkType="NONE",
           permissionDetail=[{"permissionType": "LOCATION", "status": "DENIED"},
                             {"permissionType": "BACKGROUND_LOCATION", "status": "DENIED"},
                             {"permissionType": "NOTIFICATION", "status": "GRANTED"}])
    dad["deviceStatus"]["permissions"] = "PARTIAL"
    dad["services"] = [
        {"service": "CHECKIN", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None},
        {"service": "SOS", "available": True, "working": False,
         "status": "MISSING_PERMISSION", "missingPermission": "LOCATION"},
        {"service": "FRAUD_SPAM", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None},
        {"service": "REACHABILITY", "available": True, "working": True, "status": "WORKING",
         "missingPermission": None}]

    mem = spec["paths"]["/members/{membershipId}"]["get"]["responses"]["200"]["examples"]["application/json"]
    if "member" in mem and isinstance(mem["member"], dict) and "deviceStatus" in mem["member"]:
        enrich(mem["member"]["deviceStatus"])
    mem["services"] = SERVICES_OK

    # --- description --------------------------------------------------------
    spec["info"]["version"] = "1.4"
    spec["info"]["description"] = spec["info"]["description"].replace(
        "SOURCE-PENDING fields (kept in the contract as placeholders, no "
        "confirmed downstream yet): `services`, `latestCheckIn`, `deviceSafety`, "
        "`parentalControl`.",
        "SOURCE-PENDING fields (kept in the contract as placeholders, no "
        "confirmed downstream yet): `latestCheckIn`, and ServiceStatus "
        "SAFE_TRIP. `services` stopped being pending in v1.4; `deviceSafety` / "
        "`parentalControl` were replaced by `protection` in v1.3.")
    spec["info"]["description"] += (
        "\n\nv1.4 (8 Dec 2026) - FSC SWAGGER v2.2 BOUND:\n"
        " * `services` (Member + MemberDetailResponse) is no longer source-pending: "
        "FSC v2.2 returns services[{service, available, working}] on family/get and "
        "member/get. CHECKIN, SOS, FRAUD_SPAM and REACHABILITY are bound; SAFE_TRIP "
        "still has no source; DEVICE_SAFETY / PARENTAL_CONTROLS come from Whalebone.\n"
        " * DeviceStatus absorbs the regrouped FSC signals. NEW: `batteryLevel`, "
        "`charging`, `networkType`, `permissionDetail[]`, and a capturedAt per signal "
        "group (`batteryCapturedAt`, `ringerCapturedAt`, `networkCapturedAt`, "
        "`locationCapturedAt`) so each reading carries its own age.\n"
        " * `ringerStatus` gains DND and UNKNOWN. DND is a safety signal: a phone on "
        "DND does not ring for a check-in or an SOS.\n"
        " * `networkStrength` gains UNKNOWN; FSC's six buckets collapse into the app's "
        "four (GOOD and EXCELLENT both become STRONG).\n"
        " * `unreachability` gains UNKNOWN and is remapped onto FSC's new vocabulary. "
        "BATTERY_DEAD and INACTIVE_NUMBER have no source in v2.2 and are not returned.\n"
        " * CAUTION, no type error to catch it: FSC's `batteryStatus` changed from the "
        "percentage to a coarse enum. Layer-1's `batteryStatus` still carries the "
        "percentage ('82'), now read from FSC `deviceBattery.batteryPercent`; FSC's "
        "enum is exposed as `batteryLevel`.\n"
        " * `location` / `networkLastLocation` stay availability-only ('Available' / "
        "null) although FSC v2.2 now returns coordinates. Home shows presence, not "
        "position; the live fix is served per-SOS by Layer-2 GET /sos.\n"
        " * Downstream array fields were all de-pluralised (deviceStatusInfos -> "
        "deviceStatusInfo, memberPojos -> members, historyInfos -> historyInfo, ...). "
        "BEFE's own field names are UNCHANGED - `historyInfos` stays `historyInfos`, "
        "because renaming an app-facing field breaks shipped builds for no gain.\n"
        " * FSC GET /device/status/fetch now takes `properties`: BEFE requests only "
        "the signals a screen needs (/home: battery, ringer, network; member page: "
        "all), instead of the whole object every time.\n"
        " * Fraud alerts are NOT served here. FSC v2.2 added fraud APIs; they are "
        "wired into a separate BEFE (befe-fraud-swagger.json) so live call state never "
        "enters this cached aggregate. The handoff is the existing "
        "`activeAlert.alertType = FRAUD_SPAM` + `alertId`.")
    return spec


# ============================ LAYER 2 =========================================

def patch_layer2():
    spec = load("befe-layer2-swagger.json")
    assert spec["swagger"] == "2.0"
    if spec["info"]["version"] == "1.5":
        print("  layer-2 already at v1.5")
        return spec
    assert spec["info"]["version"] == "1.4", spec["info"]["version"]
    D = spec["definitions"]

    # --- check-in: the schedule-time pattern FSC now publishes --------------
    for defname in ("CheckinActionRequest", "CheckinInfo"):
        p = D[defname]["properties"]
        if "scheduleTime" in p:
            p["scheduleTime"]["pattern"] = "^([01][0-9]|2[0-3]):[0-5][0-9]$"
            p["scheduleTime"]["description"] = (
                "Time of day, HH:mm local, one check-in per day. Pattern taken from "
                "FSC v2.2, which publishes it on RequestTriggerCheckinPojo - so an "
                "invalid time is now rejected here instead of downstream.")

    # --- check-in list: the date range FSC now accepts ----------------------
    params = spec["paths"]["/checkins"]["get"]["parameters"]
    have = {q["name"] for q in params}
    for name, desc in (("fromDate", "Start of range (inclusive, yyyy-MM-dd)."),
                       ("toDate", "End of range (inclusive, yyyy-MM-dd).")):
        if name not in have:
            params.append({"name": name, "in": "query", "required": False,
                           "type": "string", "format": "date",
                           "description": desc + " List only. New in v1.5: FSC v2.2 "
                           "added fromDate/toDate to /trigger/checkin/status/check, so "
                           "the hub can page history by date instead of pulling it all."})

    # --- SOS: signals remapped, and a typed location fix -------------------
    sp = D["SosInfo"]["properties"]
    sp["networkStrength"]["enum"] = ["STRONG", "MODERATE", "WEAK", "NONE", "UNKNOWN"]
    sp["networkStrength"]["description"] = "From FSC device/status/fetch. " + STRENGTH_NOTE
    sp["ringerMode"]["enum"] = ["NORMAL", "VIBRATE", "SILENT", "DND", "UNKNOWN"]
    sp["ringerMode"]["description"] = (
        "From FSC device/status/fetch. DND and UNKNOWN are new in v1.5. On an SOS "
        "this is the difference between 'the phone rang and nobody picked up' and "
        "'the phone never rang'.")
    sp["batteryPercent"]["description"] = (
        "0-100; null if unknown. From FSC `deviceBattery.batteryPercent` - note FSC's "
        "`batteryStatus` is now a coarse enum, not the number.")
    sp["locationSource"]["enum"] = ["GPS", "NETWORK_LBS", "WIFI", "CELL", "UNKNOWN", "NONE"]
    sp["locationSource"]["description"] = (
        "How the fix was obtained. Widened in v1.5 to FSC v2.2's vocabulary: LBS is "
        "now spelled NETWORK_LBS, and WIFI / CELL / UNKNOWN are new. NONE is kept for "
        "'no fix at all', which FSC expresses as an absent object.")
    sp["location"]["description"] = (
        "DEPRECATED, kept for shipped builds: the fix as the string 'lat,long'. Read "
        "`locationFix` instead - it carries accuracy, address and capture time, none "
        "of which survive the string. FSC v2.2 returns a typed object, so this field "
        "is now BEFE throwing information away on purpose.")
    sp["locationFix"] = {"$ref": "#/definitions/LocationFix"}
    D["LocationFix"] = {
        "type": "object", "title": "LocationFix",
        "description": "One location fix, typed. Added in v1.5 because FSC v2.2 "
                       "returns coordinates as an object and the old `location` string "
                       "could carry neither accuracy nor age - on an SOS, a fix with "
                       "a 2 km radius and one from 40 minutes ago look identical in "
                       "'19.0760,72.8777'.",
        "properties": {
            "latitude": s("number", "Decimal degrees.", format="double"),
            "longitude": s("number", "Decimal degrees.", format="double"),
            "accuracyMeters": s("integer", "Horizontal accuracy radius in metres. A "
                                "responder needs this to know whether the pin means a "
                                "doorway or a neighbourhood.", format="int32"),
            "address": s("string", "Reverse-geocoded address, if resolved; else null."),
            "source": s("string", "How the fix was obtained.",
                        enum=["GPS", "NETWORK_LBS", "WIFI", "CELL", "UNKNOWN"]),
            "capturedAt": s("string", "When the fix was taken - not when it was "
                            "fetched.", format="date-time"),
        },
        "required": ["latitude", "longitude"]}

    # LOCATION action has no downstream in v2.2 - say so where it is declared
    ar = D["SosActionRequest"]["properties"]["action"]
    ar["description"] = (
        "Operation to perform. CREATE / ACKNOWLEDGE / RESOLVE map to FSC "
        "`triggerSosAction`. DISSOLVE maps to DELETE /trigger/sos/cancel plus POST "
        "/alarm/sos/kill. LOCATION has NO downstream in FSC v2.2 - its "
        "`triggerSosAction` enum is CREATE|ACKNOWLEDGE|RESOLVE only - so a location "
        "ping is held in BEFE and served to readers, but is not persisted "
        "downstream. See open item N-3.")
    lp = D["SosActionRequest"]["properties"]["location"]
    lp["description"] = (
        "[CREATE, LOCATION] 'lat,long'. CREATE absent -> Network LBS fallback. Sending "
        "`locationFix` instead is preferred: the string loses accuracy and capture "
        "time, which is exactly what a responder needs.")
    D["SosActionRequest"]["properties"]["locationFix"] = {
        "$ref": "#/definitions/LocationFix",
        "description": "[CREATE, LOCATION] The fix, typed. Preferred over `location`."}

    # --- examples -----------------------------------------------------------
    sosex = spec["paths"]["/sos"]["get"]["responses"]["200"]["examples"]["application/json"]
    ev = sosex["data"]["sosEvents"][0]
    ev["locationSource"] = "GPS"
    ev["locationFix"] = {"latitude": 19.0760, "longitude": 72.8777,
                         "accuracyMeters": 18, "address": "Dadar TT Circle, Mumbai",
                         "source": "GPS", "capturedAt": "2026-11-26T21:14:02Z"}

    spec["info"]["version"] = "1.5"
    spec["info"]["description"] += (
        "\n\nv1.5 (8 Dec 2026) - FSC SWAGGER v2.2 BOUND:\n"
        " * `SosInfo.locationFix` (NEW, LocationFix) - the fix as a typed object with "
        "accuracy, address, source and capture time. `SosInfo.location` (the string "
        "'lat,long') is DEPRECATED but still returned, so shipped builds keep working. "
        "FSC v2.2 returns a typed object; the string was BEFE discarding accuracy and "
        "age, which on an SOS is the information a responder needs most.\n"
        " * `SosActionRequest.locationFix` (NEW) accepted on CREATE and LOCATION, "
        "alongside the existing `location` string.\n"
        " * `ringerMode` gains DND and UNKNOWN; `networkStrength` gains UNKNOWN and "
        "collapses FSC's six buckets into four; `locationSource` is widened to FSC's "
        "GPS|NETWORK_LBS|WIFI|CELL|UNKNOWN (LBS was renamed NETWORK_LBS).\n"
        " * `scheduleTime` now carries FSC's published pattern, so a bad time is "
        "rejected at the edge instead of downstream.\n"
        " * GET /checkins accepts fromDate / toDate, which FSC v2.2 added to "
        "/trigger/checkin/status/check.\n"
        " * UNCHANGED on purpose: downstream array fields were de-pluralised in v2.2 "
        "(responseCheckinInfos -> responseCheckinInfo, sosAcknowledgementDatas -> "
        "sosAcknowledgementData, ...). That is absorbed in the FSC client; no "
        "app-facing field is renamed.\n"
        " * STILL UNSOURCED: the SOS LOCATION action (no FSC endpoint), "
        "`SosResponder.status = Responding`, and `escalatedToCircle` - all three are "
        "BEFE-held state. Fraud alerts are served by a separate BEFE "
        "(befe-fraud-swagger.json), not from here.")
    return spec


# ===================== nullability (both specs) ===============================
# Swagger 2.0 has no `nullable`, so a field an example shows as null violates its
# own declared type and a strictly generated client rejects the real response.
# Layer-1 and Layer-2 have carried that defect since v1.0: every error example
# sends `data: null`, every success sends `errors: null`. The Protection spec was
# fixed with a derived x-nullable pass; this is the same pass, applied here.
# Derived from the examples rather than hand-maintained, so it cannot drift.

def mark_nullable(sch, inst, defs, trail=""):
    hits = []
    if "$ref" in sch:
        return mark_nullable(defs[sch["$ref"].split("/")[-1]], inst, defs, trail)
    if sch.get("type") == "object" or "properties" in sch:
        for k, v in (inst or {}).items():
            prop = sch.get("properties", {}).get(k)
            if prop is None:
                continue
            if v is None:
                target = defs[prop["$ref"].split("/")[-1]] if "$ref" in prop else prop
                if not target.get("x-nullable"):
                    target["x-nullable"] = True
                    hits.append(trail + "." + k)
            else:
                hits += mark_nullable(prop, v, defs, trail + "." + k)
    elif sch.get("type") == "array" and isinstance(inst, list):
        for i, v in enumerate(inst):
            hits += mark_nullable(sch["items"], v, defs, "%s[%d]" % (trail, i))
    return hits


def apply_nullability(spec):
    """Walk every response example; anything null gets x-nullable on its schema."""
    marked = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method not in ("get", "post", "put", "delete", "patch"):
                continue
            for code, resp in op["responses"].items():
                ex = resp.get("examples", {}).get("application/json")
                ref = (resp.get("schema") or {}).get("$ref")
                if ex is None or not ref:
                    continue
                marked += mark_nullable({"$ref": ref}, ex, spec["definitions"],
                                        "%s %s %s" % (method, path, code))
    return sorted(set(marked))


if __name__ == "__main__":
    print("applying FSC v2.2 to the BEFE specs")
    l1 = patch_layer1()
    print("  layer-1 x-nullable on %d field paths" % len(apply_nullability(l1)))
    save(l1, "befe-layer1-swagger.json", "Family Safety - BEFE Layer-1 - Swagger UI")
    print("  layer-1 -> v%s  %d paths %d defs"
          % (l1["info"]["version"], len(l1["paths"]), len(l1["definitions"])))
    l2 = patch_layer2()
    print("  layer-2 x-nullable on %d field paths" % len(apply_nullability(l2)))
    save(l2, "befe-layer2-swagger.json", "Family Safety - BEFE Layer-2 - Swagger UI")
    print("  layer-2 -> v%s  %d paths %d defs"
          % (l2["info"]["version"], len(l2["paths"]), len(l2["definitions"])))
