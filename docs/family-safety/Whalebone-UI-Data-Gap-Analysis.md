# Whalebone ↔ Figma UI — Data Gap Analysis (Device Safety · Parental Control · History/Content · Member Add)

| | |
|---|---|
| **Question** | For every field the Figma screens show, is the data actually available from the Whalebone APIs we have? |
| **Sources** | Figma deck `Task_results` (160 screens) · Whalebone Device Management (`retail.apac-01.whalebone.io/3`) · Events / URL events / Content APIs (`api.apac-01.whalebone.io/whalebone/2`) · Summary API spec (in development) |
| **Owner** | Amit Pawar, Channel BE / Family Safety Orchestrator |
| **Page version** | 1.0 · **Last updated** 4 Dec 2026 |
| **Verdict** | **No — roughly 70% of the Device Safety screen data is available. 6 blocking gaps and 1 direct contract conflict must be resolved before build.** |

---

## 1. Verdict by screen

| Screen | Fields | From Whalebone | Gap / mismatch |
|---|---|---|---|
| Device Safety — circle list | 6 | 3 | **3** (enabled-since, consent state, actor) |
| Device Safety — per member | 6 | 4 | **2** (enabled-since, channel) |
| Blocked website detail | 6 | 2 | **4** (narrative, channel, shared-flag, time) |
| Parental — Content filtering | 9 | 9* | **1 mismatch** (*category grouping is lossy) |
| Parental — Websites (allow/deny) | 2 | 0 | **1 CONFLICT** (per-member vs family-only) |
| Parental — Apps / Schedules | 6 | 6 | none |
| Alerts & history | 5 | 2 | **2** (window mismatch, non-Whalebone events) |
| Member add | 7 | 0 | none — UCM/contacts by design |

---

## 2. Device Safety

### 2.1 Circle screen — "In your circle"

> Figma: `Mom · Since 13 Oct · [On]` · `Dad · Since 16 Oct · [On]` · `Riya · Not turned on · [Send request]` · `Blocked this month → Scam links` · *"Each person accepts on their own phone."*

| UI field | Whalebone source | Status |
|---|---|---|
| Member name, avatar | — (UCM / contacts) | ✅ by design |
| `On` / `Not turned on` | device `tags` contains `device-safety` | ✅ |
| **"Since 13 Oct"** | — **no per-tag timestamp exists on the device object** | ❌ **GAP-1** |
| **"Not turned on" → "Send request"** | — **no consent/request API** | ❌ **GAP-2** |
| **"Each person accepts on their own phone"** | — consent is an Airtel concept | ❌ **GAP-2** |
| "Blocked this month → Scam links" | `/events/search`, `/urlevents/search` | ⚠️ window (see §5) |

### 2.2 Per-member screen

> Figma: `Device Safety · On for Dad since 16 Oct` · Protections: `Dangerous websites [Working]`, `Scam links [Working]`, (+ `Ad Blocking [Working]` on the member's own view) · Blocked this month: `kyc-update-airtel.co · Blocked · Scam link in SMS · 19 Oct` · `Turn off Device Safety for Dad`

| UI field | Whalebone source | Status |
|---|---|---|
| `[Working]` badge | Summary API `features[].status = active` | ⚠️ **Summary API still in development** |
| Dangerous websites / Scam links | features `dangerous-domains` / `scam-links` | ✅ |
| **"Turned on by Vaibhav"** (member's own view) | — **no actor recorded** | ❌ **GAP-3** |
| Blocked domain + date | `/events/search`, `/urlevents/search` | ✅ |
| **"Scam link in SMS"** — the channel | **unknown — `url-events-api.yaml` was never supplied** | ❌ **GAP-4** |

### 2.3 Blocked-website detail — the weakest screen

> Figma: `indiapost-parcel.info` · *Blocked on Mom's phone · 14 Oct, 10:25 am* · **What it tried** "Charge her card for a fake parcel fee" · **Where it came from** "An SMS" · **Status** "Blocked from opening" · **Anything shared** "No"

| UI field | Whalebone source | Status |
|---|---|---|
| Domain | `records[].domain` | ✅ |
| Member + timestamp | `device_id` + `timestamp` | ✅ |
| Status "Blocked from opening" | derive from `action = block` | ✅ derived |
| **"What it tried"** — a human narrative, different per domain | **nothing like it exists.** Whalebone returns `threat: true/false` + content types — a classification, not a sentence | ❌ **GAP-5 (worst)** |
| **"Where it came from"** — "An SMS" / "A WhatsApp message" | Content API has `apps[]`, but scam links come from the **URL events API whose spec we do not have** | ❌ **GAP-4** |
| **"Anything shared" — "No"** | no such field; safe to derive as "No" *because* the block happened pre-open | ⚠️ derived — needs product sign-off that it is always "No" |

**On GAP-5.** Three real examples from the deck — *"Charge her card for a fake parcel fee"*, *"Steal her bank login with fake reward points"*, *"Take a payment for gold that doesn't exist"* — are campaign-specific copy. No threat feed returns this. Three options:

| Option | Cost | Quality |
|---|---|---|
| **(a)** Template from threat type + content type → "A fake payment page", "A fake bank login page" | low | generic, loses the Figma warmth |
| **(b)** Curated copy keyed by threat campaign, maintained by Airtel | ongoing editorial | matches Figma, does not scale to the long tail |
| **(c)** Drop the field | zero | loses the screen's main value |

**Recommendation: (a) as the shipping default, with (b) layered on the top ~50 campaigns.** The field should never be blank — a generic sentence beats an empty row.

---

## 3. Parental Control

### 3.1 Content filtering — category grouping is lossy

> Figma `Content filtering · For Riya` — CATEGORIES: Adult and violent · Gambling · Social media · Messaging · Games · Downloads · Malware and scam sites

The UI shows **7 friendly toggles**; Whalebone has **20 content types**. The mapping does not exist anywhere yet and must be written down before build:

| UI toggle | Whalebone `content_type`(s) | Note |
|---|---|---|
| Adult and violent | `porn`, `child-abuse`, `violence`, `racism`, `terrorism`, `weapons`, `drugs` | **7 → 1**, lossy |
| Gambling | `gambling` | 1:1 |
| Social media | `social-networks` | 1:1 |
| Messaging | `chat`, `freemail` | 2 → 1 |
| Games | `games` | 1:1 |
| Downloads | `p2p` | 1:1 |
| Malware and scam sites | `coinminer` + **threat types** from `/filter` `threats[]` | ⚠️ **crosses into Device Safety** |
| *(not in the UI)* | `advertisement` | owned by the Ad Blocking service |
| **No UI home** | `audio-video`, `tracking`, `fakenews`, `doh`, `vpn-proxies` | ❌ **GAP-6** — permanently unreachable |

Two consequences the team must accept or fix:

1. **Toggling "Adult and violent" off clears 7 Whalebone types at once.** Combined with the full-replacement `PUT`, a user who had only `porn` blocked and flips the group on then off ends with all 7 off. BEFE's read-modify-write protects *sibling* categories but cannot preserve intent *inside* a group. The group is the unit of truth — that must be a conscious decision.
2. **"Malware and scam sites" sits in Parental Control but is a Device Safety threat type.** Turning it off here would weaken device safety. Recommend it be **read-only in Parental Control** (reflecting the device-safety state) or removed from this screen.

### 3.2 Websites (allow/deny) — ⛔ direct contract conflict

> Figma: `Blocked websites · 3` and `Always allowed websites · khanacademy.org`, both shown **per member ("For Riya")**.

**Whalebone allow/deny lists exist only at subscription (family) level.** The Whalebone notes say it outright: *"Not able to keep it for device ID… it will work for all devices."*

| | Figma | Whalebone |
|---|---|---|
| Scope | per member | per family |
| Effect of adding `khanacademy.org` for Riya | Riya only | **every device in the family** |

This cannot be built as designed. **❌ GAP-7 — the one true blocker.** Options:

| Option | Trade-off |
|---|---|
| **(a)** Move the Websites section out of the per-member screen to a family-level "Circle websites" screen | honest, matches the API, needs a Figma change |
| **(b)** Keep it on the member screen with explicit copy "applies to everyone in your circle" | no Figma restructure, but a per-member screen doing a family-wide thing invites mistakes |
| **(c)** BEFE simulates per-member lists | **not possible** — one list downstream, no per-device dimension to filter on |

**Recommendation: (a).** (c) is not an option and should be ruled out now rather than discovered in build.

### 3.3 Apps and Schedules — clean

| UI | Whalebone | Status |
|---|---|---|
| Apps "Choose apps to block" / `Not set up` | `/applications` + status `not-configured` | ✅ |
| Schedules "Set times for blocks" / `Not set up` | `/scheduled-filter` + `not-configured` | ✅ |
| Per-day time ranges (09:00 picker) | `blocking_schedule.mon[{start,end}]` | ✅ whole hours only |

---

## 4. Ad Blocking — service grouping mismatch

> Figma circle screen: *"Device Safety — blocks scam links, dangerous websites **and ads**"*, and on the member's own view `Ad Blocking [Working]` sits **inside** the Device Safety protections list.

**The UI treats ad blocking as part of Device Safety. Whalebone treats it as a separate tag (`ad-blocking`), and Layer-3 models it as a separate service.** ⚠️ **GAP-8.**

Consequence: turning Device Safety off in the UI should probably also remove `ad-blocking`, and the Device Safety "Working" badge should aggregate three features, not two. Needs a product ruling: **is ad blocking a sub-feature of Device Safety, or its own service with its own toggle?** The Whalebone tag model supports either — but BEFE must know which, because it changes what `POST /protection/services` sends.

---

## 5. History and Content — three different time windows

| Surface | Window shown | Backing retention |
|---|---|---|
| "Alerts and history" | **"Last 7 days only"** | FSC history |
| Device Safety "Blocked this month" | **calendar month** | Events 90 days |
| Content / ads history | — | Content API **90 days** |

⚠️ **GAP-9.** "This month" on the 1st of a month shows almost nothing, and "last 7 days" discards data we hold for 90. These are presentation choices, but BEFE must expose enough range for all three — `GET /protection/activity` already takes `fromDate`/`toDate`, so **no API change is needed; this is a UI copy/behaviour decision.**

Also: **Content API (content filtering + ad counts) is not live until 18 Dec 2026**, so any "blocked this month" count for *content/ads* returns `available:false` until then. Scam links and threats work now.

**Alerts and history is mostly NOT Whalebone.** Of the alert types in the deck — spam call, phone off, low battery, check-in reply, SOS, device-safety block — **only the last is Whalebone**. The rest are FSC/Network. Device-safety blocks must be merged into the history timeline from a different source with a different retention. BEFE owns that merge.

---

## 6. Member add — no gap, but note the ordering

> Figma: `Add your family · 0 of 3 picked` · "Your Airtel family" (Mom, Dad) · Contacts list · search · `Continue`

| UI field | Source | Status |
|---|---|---|
| "Your Airtel family", contacts, names, numbers | UCM + device contacts | ✅ not Whalebone, by design |
| **"0 of 3 picked"** — the plan limit | **Airtel plan rule**, not Whalebone | ⚠️ Whalebone's own limit (`TOO_MANY_RECORDS`) is a *different* number we still don't have |
| Invite / join / decline, "valid for 7 days" | FSC / UCM | ✅ |

**Important ordering fact:** adding a member to the circle creates **nothing** at Whalebone. The Whalebone device is created only on the **first service enable** (lazy provisioning), and that is also when **billing starts**. So "member added" ≠ "device billable" — the two lists can legitimately differ, and the view page must not assume a Whalebone device exists for every circle member (`deviceProvisioned: false` covers this).

---

## 7. What BEFE must store itself

Whalebone keeps no Airtel-side state. These exist in the Figma and nowhere downstream, so **BEFE owns them** — this is new persistence, not currently in the Layer-3 design:

| State | Drives | Gap |
|---|---|---|
| `serviceEnabledAt` per member per service | "Since 13 Oct", "On for Dad since 16 Oct" | GAP-1 |
| `enabledByMembershipId` | "Turned on by Vaibhav" | GAP-3 |
| Consent/request lifecycle (`NOT_REQUESTED → PENDING → ACCEPTED → DECLINED`) | "Not turned on / Send request", "Each person accepts on their own phone" | GAP-2 |
| UI category ↔ Whalebone content-type map | Content filtering toggles | GAP-6 |
| Threat narrative copy | "What it tried" | GAP-5 |
| Alert seen/read state | Alerts list | — |

**This is the main structural finding.** The current Layer-3 design treats Whalebone as the system of record for protection — true for *settings*, but **false for the Airtel-side lifecycle** the UI actually shows. Layer-3 needs a small BEFE-owned store alongside the Whalebone adapter.

---

## 8. Gap register

| # | Gap | Severity | Owner | Resolution |
|---|---|---|---|---|
| **GAP-7** | Allow/deny shown per member; Whalebone is family-only | **P1 blocker** | Product + Design | Move Websites to a family-level screen (§3.2a) |
| **GAP-5** | "What it tried" narrative has no source | **P1** | Product + Content | Template from threat/content type; curate top campaigns |
| **GAP-4** | "Where it came from" (SMS/WhatsApp/browser) unverifiable | **P1** | **Whalebone — send `url-events-api.yaml`** | Blocked until the spec arrives |
| **GAP-2** | Consent / "Send request" flow has no downstream | **P2** | Channel BE | BEFE-owned consent state machine + notification |
| **GAP-1** | "Since <date>" not stored anywhere | **P2** | Channel BE | BEFE records `serviceEnabledAt` on every toggle |
| **GAP-3** | "Turned on by" actor not recorded | **P2** | Channel BE | BEFE records actor on every toggle |
| **GAP-6** | 7 UI categories vs 20 Whalebone types; 5 unreachable | **P2** | Product | Sign off the mapping table in §3.1 |
| **GAP-8** | Ad blocking: UI sub-feature vs Whalebone separate tag | **P2** | Product | Rule one way; Layer-3 follows |
| **GAP-9** | Three time windows (7d / month / 90d) | **P3** | Design | No API change needed |
| — | Summary API still in development | **P2** | Whalebone | `[Working]` badges show `UNKNOWN` until delivered |
| — | Content API live 18 Dec 2026 | **P3** | Whalebone | `available:false` path already built |
| — | Whalebone family device limit unknown | **P3** | Whalebone | Needed for the `409 SH-40902` message |

---

## 9. Answering the question directly

**Are we getting all the data from Whalebone? No.**

- **Settings data** — what is on/off, which categories and apps are blocked, schedules — **yes, fully covered.**
- **Live protection status** — the `[Working]` badges — **yes, but only once the Summary API ships.** Until then the honest answer is `UNKNOWN`, not "off".
- **Blocked-activity lists** — domain, member, timestamp — **yes.** The *narrative* and *channel* around them — **no.**
- **The Airtel lifecycle the UI is built around** — since-when, by-whom, consent, per-member websites — **no, and most of it never will be.** It belongs to BEFE.

Three items block the build and are worth chasing this week: **the `url-events-api.yaml` spec from Whalebone (GAP-4)**, **the per-member-websites decision (GAP-7)**, and **the "What it tried" copy strategy (GAP-5)**.

---

## 10. Change log

| Version | Date | Change |
|---|---|---|
| 1.0 | 4 Dec 2026 | First analysis. Screen-by-screen field audit of the Figma deck against the Whalebone APIs; 9 gaps registered; BEFE-owned state identified; category mapping table proposed. |
