#!/usr/bin/env bash
# =============================================================================
# Whalebone — Airtel Family Safety: every call in flows 1–11, as curl.
#
#   Usage:  export WB_ACCESS_KEY=... WB_SECRET_KEY=... FAMILY_ID=... MSISDN=...
#           ./whalebone-curl.sh <step>     e.g.  ./whalebone-curl.sh 1.1
#           ./whalebone-curl.sh list       to see all steps
#
#   AUTH: Wb-Access-Key + Wb-Secret-Key are CONFIRMED for the Events/Content
#   API. The Device Management auth scheme is UNVERIFIED — confirm against
#   https://apidocs.whalebone.io/devicemanagement/ and edit auth_dm() below.
#
#   THREE TRAPS THIS SCRIPT ENCODES
#   1. FULL REPLACEMENT — PUT on /devices/{id}, /filter, /applications and the
#      allow/deny lists replaces the WHOLE object. Anything omitted is silently
#      cleared. Always run the GET first and merge.
#   2. BILLING — a device is billable from creation, tags or not. tags:[] does
#      NOT stop billing; only DELETE /management/devices/{id} does.
#   3. 404 IS NORMAL — on the subscription/device GETs it means "not
#      provisioned yet", which is the signal to POST. Not an error.
# =============================================================================
set -uo pipefail

DM="${WB_DEVICE_MGMT_URL:-https://retail.apac-01.whalebone.io/3}"
EV="${WB_EVENTS_URL:-https://api.apac-01.whalebone.io/whalebone/2}"
AK="${WB_ACCESS_KEY:-REPLACE_ME}"
SK="${WB_SECRET_KEY:-REPLACE_ME}"
FAMILY_ID="${FAMILY_ID:-FAM1024}"
MSISDN="${MSISDN:-919812300002}"

auth_dm() { printf '%s' "-H Wb-Access-Key:${AK} -H Wb-Secret-Key:${SK}"; }   # UNVERIFIED
auth_ev() { printf '%s' "-H Wb-Access-Key:${AK} -H Wb-Secret-Key:${SK}"; }   # confirmed

call() { # call <METHOD> <URL> [JSON_BODY]
  local m="$1" u="$2" b="${3:-}"
  echo "--> $m $u"
  if [ -n "$b" ]; then
    echo "    body: $b"
    curl -sS -X "$m" "$u" \
      -H "Wb-Access-Key: ${AK}" -H "Wb-Secret-Key: ${SK}" \
      -H 'Content-Type: application/json' \
      -d "$b" -w '\n<-- HTTP %{http_code}\n'
  else
    curl -sS -X "$m" "$u" \
      -H "Wb-Access-Key: ${AK}" -H "Wb-Secret-Key: ${SK}" \
      -w '\n<-- HTTP %{http_code}\n'
  fi
}

case "${1:-list}" in

# ---- 1. Admin buys the pack (new family) --------------------------------
# Creates the FAMILY only. No devices, no tags. The family itself is NOT billed.
1.1) # 404 = family does not exist -> run 1.2.  200 = nothing more to do.
  call GET "$DM/management/subscriptions/$FAMILY_ID" ;;
1.2) # only if 1.1 returned 404
  call POST "$DM/management/subscriptions" "{\"subscription_id\":\"$FAMILY_ID\"}" ;;

# ---- 2. First service on (device does not exist yet) --------------------
# BILLING starts the moment the device is created. TOO_MANY_RECORDS if full.
# For a MEMBER, Airtel must first check in UCM that the admin may manage them.
2.1) # 404 = no device yet -> run 2.2.  200 = exists -> use flow 3.
  call GET "$DM/management/devices/$MSISDN" ;;
2.2) # only if 2.1 returned 404 — creates the device WITH the service on
  call POST "$DM/management/devices" \
    "{\"device_id\":\"$MSISDN\",\"subscription_id\":\"$FAMILY_ID\",\"tags\":[\"device-safety\"]}" ;;

# ---- 3. Turn a service ON (device already exists) -----------------------
3.1) # read tags, name, friendly_name — you MUST resend all of them in 3.2
  call GET "$DM/management/devices/$MSISDN" ;;
3.2) # everything from 3.1 WITH the new tag added
     # FULL REPLACEMENT: omitting name/friendly_name CLEARS them
  call PUT "$DM/management/devices/$MSISDN" \
    "{\"device_id\":\"$MSISDN\",\"subscription_id\":\"$FAMILY_ID\",\"tags\":[\"device-safety\",\"ad-blocking\"],\"name\":\"\",\"friendly_name\":\"\"}" ;;

# ---- 4. Turn a service OFF ----------------------------------------------
# device-safety removed  -> threat types not blocked
# parental-control removed -> schedule DELETED, content types except advertisement
#                             not blocked, apps not blocked
# ad-blocking removed    -> advertisement not blocked
# Settings are NOT restored when the service is turned on again.
4.1) call GET "$DM/management/devices/$MSISDN" ;;
4.2) # everything from 4.1 WITHOUT the removed tag; tags:[] if none left.
     # NOTE: tags:[] leaves the device provisioned and STILL BILLABLE.
  call PUT "$DM/management/devices/$MSISDN" \
    "{\"device_id\":\"$MSISDN\",\"subscription_id\":\"$FAMILY_ID\",\"tags\":[],\"name\":\"\",\"friendly_name\":\"\"}" ;;

# ---- 5. Family view page -------------------------------------------------
5.1) # Summary API — IN DEVELOPMENT, expect 404. Path to be confirmed.
  call GET "$DM/management/subscriptions/$FAMILY_ID/devices/protection-status" ;;
5.2) # fallback: members + tags (which services are ON). No feature status.
  call GET "$DM/management/subscriptions/$FAMILY_ID/devices" ;;
5.3) call GET "$DM/management/devices/$MSISDN/filter" ;;           # per member
5.4) call GET "$DM/management/devices/$MSISDN/applications" ;;     # per member
5.5) call GET "$DM/management/devices/$MSISDN/scheduled-filter" ;; # per member

# ---- 6. Feature details ---------------------------------------------------
6.1) # dangerous websites blocked. subscription_id=... for the whole family.
     # GAP: only days=N — no timestamp_from/to, so "blocked this month"
     # (a calendar month) cannot be expressed. Response schema undocumented.
  call GET "$EV/events/search?device_id=$MSISDN&days=30&scroll=true" ;;
6.4) # scam links blocked. Repeat device_id for up to 50 members. 90 days back.
     # GAP: url-events-api.yaml was never supplied — schema and the source
     # channel (SMS / WhatsApp / browser) are unconfirmed.
  call GET "$EV/urlevents/search?device_id=$MSISDN&days=30" ;;
6.7) # content filtering read — COMPLETE threat + content lists
  call GET "$DM/management/devices/$MSISDN/filter" ;;
6.8) # content filtering change — send the COMPLETE lists from 6.7.
     # FULL REPLACEMENT: anything omitted becomes NOT blocked, including the
     # device-safety threat types and `advertisement` (ad blocking).
  call PUT "$DM/management/devices/$MSISDN/filter" \
    '{"threats":[{"type":"malware","blocked":true},{"type":"phishing","blocked":true}],"contents":[{"content_type":"porn","blocked":true},{"content_type":"gambling","blocked":true},{"content_type":"advertisement","blocked":true},{"content_type":"games","blocked":false}]}' ;;
6.9) # app blocking read — whole catalogue with blocked status
     # GAP: response field list undocumented (names/icons vs ids?), no paging.
  call GET "$DM/management/devices/$MSISDN/applications" ;;
6.10) # app blocking change — send EVERY app that should be blocked.
      # Apps NOT listed become UNBLOCKED. IDs must exist in the catalogue.
  call PUT "$DM/management/devices/$MSISDN/applications" \
    '{"applications":["tiktok","instagram"]}' ;;
6.11) # blocked count & history — NOT AVAILABLE YET (Requirements No. 12).
      # DISCREPANCY: the latest flow table says only "New endpoint, not
      # available yet"; the earlier Content API tab specified /content/search
      # and /content/stats (live 18 Dec 2026). Built from the earlier spec.
  call GET "$EV/content/search?subscription_id=$FAMILY_ID&device_ids=$MSISDN&limit=50" ;;
6.11b)
  call GET "$EV/content/stats?subscription_id=$FAMILY_ID&device_ids=$MSISDN&content_types=advertisement" ;;

# ---- 7. Content filter schedule ------------------------------------------
7.1) call GET "$DM/management/devices/$MSISDN/scheduled-filter" ;;
7.2) # WHOLE HOURS ONLY. Applies only to content types switched on in /filter.
     # Turning Parental control off DELETES the schedules.
  call PUT "$DM/management/devices/$MSISDN/scheduled-filter" \
    '{"contents":[{"content_type":"games","blocking_schedule":{"mon":[{"start":"20:00","end":"23:00"}]}}]}' ;;

# ---- 8. Allow / deny lists — FAMILY LEVEL ONLY, not per device -----------
# When added they apply to EVERY device in the family. Per-device lists do
# not exist — there is no device_id parameter. Open decision: used at all?
8.1) call GET "$DM/management/subscriptions/$FAMILY_ID/whitelist" ;;
8.2) call GET "$DM/management/subscriptions/$FAMILY_ID/blacklist" ;;
8.3) # read 8.1 first and merge — this replaces the whole list
  call PUT "$DM/management/subscriptions/$FAMILY_ID/whitelist" \
    '{"domains":["khanacademy.org","school-forum.in"]}' ;;
8.4) # read 8.2 first and merge — this replaces the whole list
  call PUT "$DM/management/subscriptions/$FAMILY_ID/blacklist" \
    '{"domains":["teenpatti-gold.co","casino.example"]}' ;;

# ---- 9. Remove a member ---------------------------------------------------
9.1) # Removes the device and its settings. BILLING FOR THIS DEVICE STOPS.
     # This is the ONLY way to stop billing — flow 4 (tags:[]) does not.
  call DELETE "$DM/management/devices/$MSISDN" ;;

# ---- 10. Family unsubscribes — DESTRUCTIVE, IRREVERSIBLE -----------------
10.1) # Deletes the family AND all its data: every device, settings, allow and
      # deny lists, blocking history. Re-subscribing starts from scratch.
      # Never use this to "reset" a family.
  read -r -p "IRREVERSIBLE: delete family $FAMILY_ID and ALL its data? type DELETE: " c
  [ "$c" = "DELETE" ] || { echo "aborted"; exit 1; }
  call DELETE "$DM/management/subscriptions/$FAMILY_ID" ;;

# ---- 11. App pairing (Airtel backend only) --------------------------------
# Called server-side so the API key NEVER reaches the phone. Tokens single use.
11.1) call POST "$DM/management/devices/$MSISDN/pair-app" '{}' ;;
11.2) call POST "$DM/management/devices/$MSISDN/unpair-app" '{}' ;;

list|*)
  grep -oE '^[0-9]+\.[0-9]+b?\)' "$0" | tr -d ')' | while read -r s; do echo "  $s"; done
  echo
  echo "env: WB_ACCESS_KEY WB_SECRET_KEY FAMILY_ID MSISDN"
  echo "     WB_DEVICE_MGMT_URL (default $DM)"
  echo "     WB_EVENTS_URL      (default $EV)" ;;
esac
