# Whalebone API collection — Airtel Family Safety

Every Whalebone call in the integration, as a **Postman collection** and an equivalent **curl script**,
organised by the 10 documented flows plus app pairing. **31 requests.**

| File | What |
|---|---|
| `Whalebone-Airtel-FamilySafety.postman_collection.json` | Postman v2.1 collection — import straight into Postman |
| `whalebone-curl.sh` | same calls as curl — `./whalebone-curl.sh 2.1`, `./whalebone-curl.sh list` |

## BEFE wiring

Every request description ends with a **`BEFE v2.0 ->`** line naming the BEFE Layer-3 operation that
makes that call, so the mapping is readable from either side. The six operations are:

| BEFE operation | Whalebone requests it drives |
|---|---|
| `GET /protection` | 5.1 *(or)* 5.2–5.5 · 8.1–8.2 for `include=LISTS` |
| `POST /protection` `services` | 1.1, 1.2, 2.1, 2.2, 3.1, 3.2 (enabled true) · 4.1, 4.2 (enabled false) |
| `POST /protection` `filter` / `apps` / `schedule` | 6.7+6.8 · 6.9+6.10 · 7.1+7.2 |
| `POST /protection/lists` | 8.1–8.4 |
| `GET /protection/activity` | 6.1, 6.4, 6.11, 6.11b |
| `POST /protection/consent` | *(no Whalebone call — BEFE state only)* |
| *(not Layer-3)* | 9.1 member removal — the only call that stops billing · 10.1 pack cancellation |
| `POST /protection/pairing` | 11.1, 11.2 |
| *(not Layer-3)* | 9.1 member removal — the only call that stops billing · 10.1 pack cancellation |

Contract: `../befe-swagger.json` (v3.0) · `../BEFE-Protection-API-Contract-Confluence.md`
Design: `../BEFE-Protection-HLD-LLD.md`

## Setup

Postman — set the collection variables:

| Variable | Value |
|---|---|
| `baseUrlDeviceMgmt` | `https://retail.apac-01.whalebone.io/3` |
| `baseUrlEvents` | `https://api.apac-01.whalebone.io/whalebone/2` |
| `wbAccessKey` / `wbSecretKey` | your keys |
| `familyId` / `msisdn` | the family and member under test |

curl:
```bash
export WB_ACCESS_KEY=... WB_SECRET_KEY=... FAMILY_ID=FAM1024 MSISDN=919812300002
./whalebone-curl.sh 1.1
```

## ⚠️ One thing to confirm before running

**The Device Management auth scheme is UNVERIFIED.** `Wb-Access-Key` + `Wb-Secret-Key` are confirmed for the
**Events / Content** API only; the same headers are assumed for Device Management because no other scheme was
documented in the material supplied. `https://apidocs.whalebone.io` is not reachable from the build environment,
so it could not be checked. **Confirm against <https://apidocs.whalebone.io/devicemanagement/> and, if it differs,
change it once** — in Postman at collection level, in curl in `auth_dm()`.

## Three traps the collection encodes

1. **Full replacement.** `PUT` on `/devices/{id}`, `/filter`, `/applications` and the allow/deny lists replaces the
   **whole object** — anything omitted is silently cleared. Omitting `name`/`friendly_name` on a device PUT clears
   them; omitting a content type un-blocks it, **including `advertisement` (ad blocking) and the device-safety
   threat types**. Always run the GET first. The Postman test scripts capture current state into
   `currentTags`, `currentName`, `currentFriendlyName`, `currentThreats`, `currentContents`, `currentApplications`.
2. **Billing.** A device is billable from **creation**, with or without tags. `tags: []` does **not** stop billing —
   only `DELETE /management/devices/{id}` (flow 9) does. "Disable all services" ≠ "remove member".
3. **404 is normal.** On the subscription and device GETs, `404` means *not provisioned yet* and is the signal to
   `POST`. The test scripts set `familyExists` / `deviceExists` accordingly and accept both 200 and 404.

## Flows

| Folder | Calls |
|---|---|
| 1. Admin buys the pack | GET + POST subscription — creates the **family only**, not billed |
| 2. First service on (no device) | GET + POST device — **billing starts**, `TOO_MANY_RECORDS` if full |
| 3. Turn a service ON | GET + PUT device (tag added) |
| 4. Turn a service OFF | GET + PUT device (tag removed) — settings **not** restored on re-enable |
| 5. Family view page | Summary API *(in development)* + fallback: devices + per-member filter/apps/schedule |
| 6. Feature details | events/search · urlevents/search · filter read+change · apps read+change · counts *(not available)* |
| 7. Content filter schedule | GET + PUT scheduled-filter — whole hours only |
| 8. Allow / deny lists | whitelist + blacklist, **family level only** |
| 9. Remove a member | DELETE device — **billing stops** |
| 10. Family unsubscribes | DELETE subscription — **irreversible**, curl prompts for confirmation |
| 11. App pairing | pair-app / unpair-app — single-use token, key never reaches the phone |

## Expected to fail today

| Step | Why |
|---|---|
| `5.1` Summary API | In development. Path `…/devices/protection-status` taken from the Summary API note — **confirm when delivered**. |
| `6.11` history · `6.12` counts | **Due Fri 18 Dec 2026** (Requirements No. 12) — specified, not yet live. The earlier discrepancy is resolved: 6.11 is `/content/search` (history), 6.12 is `/content/stats` (counts). Both take `timestamp_from`/`timestamp_to`, so a calendar month *is* expressible here, unlike `/events/search`. |
| `6.4` urlevents | `url-events-api.yaml` was never supplied; the request shape is from the flow table only. |

## Known API gaps these requests expose

- `/events/search` and `/urlevents/search` take **`days=N` only** — no `timestamp_from`/`timestamp_to`, so
  **"Blocked this month" (a calendar month) cannot be expressed**. `/content/search` *does* have the range.
- `/management/devices/{id}/applications` has **no documented response fields** — unknown whether app display
  names or icons come back, or only ids like `tiktok`.
- `whitelist`/`blacklist` have **no `device_id`** — per-member website lists are impossible, not merely awkward.
- No `enabled_at` / `enabled_by` anywhere — "Since 13 Oct" and "Turned on by Vaibhav" must be stored by BEFE.
- The family device limit behind `TOO_MANY_RECORDS` is undocumented.

See *Whalebone — Missing Params / Fields, API by API* for the full list.
