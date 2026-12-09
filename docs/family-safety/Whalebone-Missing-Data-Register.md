# Whalebone — Missing Data Register (what we have vs. what we do not)

| | |
|---|---|
| **Purpose** | One row per UI data point. Each is either **available from Whalebone** or **not** — no hedging. |
| **Companion** | *Whalebone ↔ Figma UI Data Gap Analysis* (the reasoning). This page is the register. |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 4 Dec 2026 |

## Status codes

| Code | Meaning | Who acts |
|---|---|---|
| ✅ **HAVE** | Field exists in a Whalebone API we have documented | nobody |
| 🕓 **HAVE (not shipped)** | Designed and agreed, but the API is not live yet | Whalebone — deliver |
| ❌ **MISSING — WHALEBONE** | Does not exist downstream; only Whalebone can add it | **Whalebone — ask** |
| 🔧 **MISSING — BEFE** | Does not exist downstream and never will; Airtel-side state | **Channel BE — build** |
| 🎨 **MISSING — PRODUCT** | No data problem; a scope or copy decision is unmade | **Product/Design — decide** |
| ❓ **UNKNOWN — NO SPEC** | Cannot be confirmed either way; the spec was never supplied | **Whalebone — send spec** |
| ⚪ **N/A — NOT WHALEBONE** | Correctly sourced from UCM / FSC / device contacts | nobody |

## Score

| Status | Count |
|---|---:|
| ✅ HAVE | 19 |
| 🕓 HAVE (not shipped) | 4 |
| ⚪ N/A — not Whalebone by design | 8 |
| ❌ MISSING — Whalebone | 3 |
| 🔧 MISSING — BEFE | 6 |
| 🎨 MISSING — Product | 4 |
| ❓ UNKNOWN — no spec | 3 |
| **Total data points audited** | **47** |

**Of the 47 points, 31 are fine (HAVE / shipping / by design) and 16 are not.** Of those 16, only **3 are genuinely Whalebone's to add** — the rest are ours to build or decide.

---

# A. ❌ MISSING — Whalebone must provide (the ask list)

Send this list to the Whalebone team. Three items.

| # | What we need | Why | Where it shows |
|---|---|---|---|
| **W-1** | **`url-events-api.yaml`** — the URL events API specification | It was promised as a file and never arrived. Until we see it we cannot confirm whether the **source channel** (SMS / WhatsApp / browser) is returned. Blocks the whole scam-link detail screen. | "Scam link **in SMS** · 19 Oct"; "Where it came from: **An SMS**" |
| **W-2** | **Response field list for `/events/search`** | The flow doc says "list of blocked dangerous websites" but gives no schema. It is in their public Swagger, but we need the confirmed field list to map `domain`, `timestamp`, `device_id`, threat classification. | Blocked-website rows and detail page |
| **W-3** | **The family device limit (the number)** | Exceeding it returns `TOO_MANY_RECORDS`, and we must show a real message. "You can add up to N" cannot be written without N. | Member add; `409 SH-40902` |
| **W-4** | **Create-on-conflict semantics for `POST /subscriptions` and `POST /devices`** | To drop the provisioning pre-flight (`GET` before `POST`), BEFE must know that creating an already-existing subscription or device returns a distinguishable "already exists" response rather than duplicating or erroring opaquely. Undocumented. Until confirmed, the first ENABLE keeps the `GET`-before-`POST` pre-flight — correct, one call heavier on the first enable only. | First ENABLE provisioning; `BEFE-Protection-Flow-and-API-Binding.md` §6 |

> Note what is **not** on this list: "since when", "turned on by", consent, and the narrative copy. Those are **not** Whalebone's to add — asking for them would waste a cycle. They are in sections B and C.

---

# B. 🔧 MISSING — BEFE must build (Airtel-side state)

Whalebone stores no Airtel lifecycle. These six exist in the Figma and nowhere downstream. **This is new persistence not currently in the Layer-3 design.**

| # | State BEFE must own | Drives this UI | Written when |
|---|---|---|---|
| **B-1** | `serviceEnabledAt` — per member, per service | "Mom · **Since 13 Oct**", "On for Dad **since 16 Oct**" | on every `ENABLE` |
| **B-2** | `enabledByMembershipId` — the actor | "Device Safety · **Turned on by Vaibhav**" | on every `ENABLE` |
| **B-3** | Consent state machine: `NOT_REQUESTED → PENDING → ACCEPTED → DECLINED` | "Riya · **Not turned on** · [Send request]"; "Each person accepts on their own phone" | on request / accept / decline |
| **B-4** | UI category ↔ Whalebone content-type map (§D-1) | the 7 content-filtering toggles | config, versioned |
| **B-5** | Threat narrative copy store | "**What it tried**: Charge her card for a fake parcel fee" | content-managed |
| **B-6** | Alert seen/read state | Alerts & history list | on view |

> **Structural consequence.** Layer-3 currently treats Whalebone as *the* system of record. That holds for **settings** but not for the **lifecycle**, so Layer-3 needs a small BEFE-owned store beside the Whalebone adapter. Without B-1 to B-3 the Device Safety screen cannot be rendered as designed even with every Whalebone API working perfectly.

---

# C. 🎨 MISSING — Product / Design decisions (no data problem)

| # | Decision | Options | Blocking? |
|---|---|---|---|
| **P-1** | **Per-member websites.** Figma shows "Blocked websites (3)" and "Always allowed (khanacademy.org)" **for Riya**. Whalebone lists are **family-level only** and apply to every device. BEFE cannot simulate per-member — there is one list downstream with no per-device dimension. | (a) move Websites to a family-level screen **(recommended)** · (b) keep on member screen with "applies to everyone" copy · (c) ~~simulate per member~~ **impossible** | **YES — P1 blocker** |
| **P-2** | **"What it tried" copy strategy.** No feed returns a narrative. | (a) template from threat+content type **(recommended default)** · (b) curate top ~50 campaigns on top · (c) drop the field | **YES** |
| **P-3** | **Ad blocking placement.** UI shows `Ad Blocking` *inside* Device Safety ("blocks scam links, dangerous websites **and ads**"); Whalebone has it as a separate `ad-blocking` tag; Layer-3 models it as a separate service. | (a) sub-feature of Device Safety — one toggle drives 2 tags · (b) its own service with its own toggle | changes `POST /protection/services` |
| **P-4** | **"Anything shared: No"** — no such field. Safe to hard-code "No" *because* the block happens before the page opens, but that must be signed off, not assumed. | (a) derive as always "No" · (b) remove the row | low |

---

# D. ⚠️ Mismatches — data exists, but shapes disagree

| # | Mismatch | Detail |
|---|---|---|
| **D-1** | **7 UI categories vs 20 Whalebone content types** | Mapping below. **Lossy**: toggling "Adult and violent" off clears 7 types at once — the group becomes the unit of truth. **5 types have no UI home at all.** |
| **D-2** | **"Malware and scam sites" is in the wrong screen** | It sits under Parental Control → Content filtering, but it is a **Device Safety threat type** (`/filter` `threats[]`). Turning it off there silently weakens Device Safety. **Recommend read-only on that screen.** |
| **D-3** | **Three time windows** | Alerts "Last 7 days only" · Device Safety "Blocked this month" · Whalebone retention **90 days**. On the 1st of a month "this month" is nearly empty. **No API change needed** — `/protection/activity` already takes `fromDate`/`toDate`. UI decision. |
| **D-4** | **Plan limit vs device limit** | "0 of **3** picked" is an **Airtel plan rule**. Whalebone's own device limit is a **different, unknown** number (W-3). Do not conflate them. |

### D-1 content-category mapping (needs sign-off)

| UI toggle | Whalebone `content_type`(s) | |
|---|---|---|
| Adult and violent | `porn`, `child-abuse`, `violence`, `racism`, `terrorism`, `weapons`, `drugs` | 7 → 1 **lossy** |
| Gambling | `gambling` | 1:1 |
| Social media | `social-networks` | 1:1 |
| Messaging | `chat`, `freemail` | 2 → 1 |
| Games | `games` | 1:1 |
| Downloads | `p2p` | 1:1 |
| Malware and scam sites | `coinminer` + threat types | **crosses into Device Safety (D-2)** |
| *(Ad Blocking service)* | `advertisement` | separate service |
| **NO UI HOME** | `audio-video`, `tracking`, `fakenews`, `doh`, `vpn-proxies` | **5 unreachable** |

---

# E. ❓ UNKNOWN — cannot classify until a spec arrives

| # | Field | Blocked on |
|---|---|---|
| **U-1** | "Where it came from" — SMS / WhatsApp / browser | W-1 (`url-events-api.yaml`) |
| **U-2** | Scam-link record schema (domain, timestamp, channel) | W-1 |
| **U-3** | Dangerous-website record schema | W-2 (`/events/search` fields) |

---

# F. ✅ NOT missing — confirmed available (so nobody re-opens these)

| Area | UI field | Whalebone source |
|---|---|---|
| Device Safety | On / Not turned on, per member | device `tags[]` contains `device-safety` |
| Device Safety | Turn on / Turn off | `POST`/`PUT /management/devices/{MSISDN}` (tags) |
| Device Safety | Dangerous websites / Scam links rows | Summary API `features[]` 🕓 |
| Device Safety | `[Working]` badge | Summary API `features[].status = active` 🕓 |
| Device Safety | Blocked domain + date | `/events/search`, `/content/search` `domain` + `timestamp` |
| Device Safety | Which member it was blocked on | `records[].device_id` |
| Device Safety | "Blocked from opening" | derived from `action = block` |
| Parental | Content-filter category toggles | `/filter` `contents[].blocked` |
| Parental | Threat-type switches | `/filter` `threats[].blocked` |
| Parental | App catalogue + blocked flags | `/applications` |
| Parental | Change blocked apps | `PUT /applications` |
| Parental | Schedules per content type, per day | `/scheduled-filter` `blocking_schedule` |
| Parental | "Not set up" state | Summary API `not-configured` 🕓 |
| Parental | Family allow / deny lists | `/subscriptions/{familyId}/whitelist`, `/blacklist` |
| Ad blocking | Advertisement blocked flag | `/filter` `contents[]` `advertisement` |
| Content/Ads | Blocked history | `/content/search` 🕓 *(live 18 Dec 2026)* |
| Content/Ads | Blocked counts per type / per app | `/content/stats` 🕓 *(live 18 Dec 2026)* |
| Cross-cutting | Is the member billable | device `billable` |
| Cross-cutting | Does a device exist yet | `GET device` 404 vs 200 → `deviceProvisioned` |
| Cross-cutting | App pairing token | `POST /pair-app` → `pairing_response.token` |

## ⚪ Correctly NOT from Whalebone (by design)

Member names · avatars · relationship · roles (admin / co-admin / member) · "Your Airtel family" · device contacts · invite + join/decline + 7-day validity · spam-call, phone-off, low-battery, check-in and SOS alerts — all **UCM / FSC / device**. Whalebone never sees them, and that is correct.

> **Ordering fact worth repeating:** adding a member to the circle creates **nothing** at Whalebone. The device appears only on the **first service enable**, which is also when **billing starts**. "Member added" ≠ "device exists" ≠ "billable".

---

# G. What to do this week

| Priority | Action | Owner |
|---|---|---|
| 1 | Send **W-1, W-2, W-3** to Whalebone | Channel BE → Whalebone |
| 2 | Decide **P-1** (per-member websites) — it is the only true blocker | Product + Design |
| 3 | Decide **P-2** ("What it tried" copy) and **P-3** (ad-blocking placement) | Product |
| 4 | Sign off the **D-1** category mapping; resolve **D-2** | Product |
| 5 | Add **B-1 … B-3** to the Layer-3 design (BEFE-owned store) | Channel BE |

**Bottom line: Whalebone is only short 3 things. The other 13 open items are ours — 6 to build, 4 to decide, 3 mismatches to reconcile.** Chasing Whalebone alone will not unblock the screens.

---

## Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 4 Dec 2026 | First register. 47 data points classified; separated the Whalebone ask list (3) from BEFE build work (6), product decisions (4), shape mismatches (4) and unknowns (3). |
