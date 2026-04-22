# PRD — Curated Travel Concierge (Email-Native AI Agent)

**Owner:** Daniel Ben Yaacov
**Date:** 2026-04-22
**Status:** Draft

---

## 1. Problem & Vision

Affluent travelers don't want a cheapest-price aggregator. They want a **taste-curated shortlist**: the best place to stay (Michelin Keys properties) paired with a realistic flight, for a destination, within a budget ceiling they set.

The product is an **email-native AI concierge**. No app, no login flow, no dashboard. You email it like you'd email a travel agent friend, and it replies with a tight, curated answer.

---

## 2. Users & Use Cases

**Primary user:** Busy professional who travels a few times a year, values curation over hunting, trusts Michelin Keys as a quality signal.

**Two core jobs:**

### Job A — Ad-hoc Trip Request ("one-shot + iterate")
> "I want to go to Tokyo in June for 4 nights, budget cap $6k total for 2 adults."

Agent replies with 1-3 Michelin Keys hotel picks + a matching flight option, each within the cap. User can reply to narrow ("closer to Ginza", "not this one", "push dates a week later") and the agent iterates in the same thread.

### Job B — Standing Watch ("scheduled digest")
> "Every Monday, send me Michelin Keys stays in Europe under $4k for a long weekend in the next 60 days."

Agent runs the query on a schedule and emails a digest only when it has something worth sending (results that meet the criteria).

---

## 3. Product Experience

### 3.1 Onboarding (minimal)
- User emails `concierge@<domain>` from any address. First email = account created.
- Reply with a short welcome + 2 example prompts (one ad-hoc, one "watch"). No form.
- Optional profile refinement via email ("I prefer quiet properties, no resorts with kids' clubs") → stored as preference memory.

### 3.2 Ad-hoc request flow
1. User emails free-text request.
2. Agent parses intent; if anything critical is missing (destination, dates, budget, travelers), it asks **one** clarifying question max. Never multi-question interrogation.
3. Agent searches: Michelin Keys index (filtered by destination) × availability × flight options within cap.
4. Reply format (plain text + minimal HTML):
   - **Top pick** (hotel name, keys count, why it fits, nightly rate, total)
   - **Flight** (airline, times, cabin, price)
   - **Total** vs. cap
   - 1-2 **alternatives** in 1 line each
   - "Reply to refine" footer
5. User replies → thread context preserved → agent iterates.
6. When user confirms, agent sends booking links (hotel direct + airline) and a short summary. **v1 does not transact** — it hands off.

### 3.3 Scheduled watch flow
1. User emails something like "watch: …". Agent confirms parsed schedule ("I'll check every Monday 8am your time").
2. Agent runs on schedule. Sends digest only when results pass thresholds; otherwise silent (with an optional weekly "nothing matched" note, configurable).
3. Each digest has a "pause" / "stop" / "change" reply action (parsed by the agent, no links needed).

### 3.4 Tone & constraints
- Concise. No marketing fluff. Curator voice, not chatbot voice.
- Never invent properties outside the Michelin Keys list.
- If no Michelin Keys property fits the destination/budget, say so plainly and suggest the closest adjacent option (nearby city, or small budget bump needed).

---

## 4. Data Model

### 4.1 Source of truth
- `michelin_keys.json` — upstream curated hotel list (`name`, `city`, `country`, `keys`). Treated as immutable; refreshed manually when Michelin publishes updates.
- `michelin_keys.enriched.json` — derived layer (built by an enrichment script, checked in, loaded into Postgres at boot). The agent queries the enriched layer; the raw file is just the seed.

### 4.2 Enriched Hotel record

```ts
type Hotel = {
  // --- from upstream (michelin_keys.json) ---
  id: string;                 // stable slug: "post-ranch-inn"
  name: string;
  city: string;               // "California (Big Sur)"
  country: string;
  keys: 1 | 2 | 3;

  // --- geo (enrichment) ---
  lat: number;
  lng: number;
  region_cluster: string;     // "big-sur", "napa-valley", "tokyo-central"
  timezone: string;           // IANA, e.g. "America/Los_Angeles"

  // --- airport context (enrichment) ---
  airports: Array<{
    iata: string;             // "SFO"
    name: string;             // "San Francisco Intl"
    distance_km: number;
    transfer_minutes: number; // driving, realistic (not great-circle)
    transfer_mode: "car" | "train" | "ferry" | "helicopter" | "mixed";
    preference_rank: 1 | 2 | 3;  // 1 = default arrival airport
    notes?: string;           // "ferry from Naples, ~50min, seasonal"
  }>;

  // --- price (enrichment) ---
  price_band: "$" | "$$" | "$$$" | "$$$$" | "$$$$$";
  nightly_floor_usd: number;     // entry-level room, low season
  nightly_typical_usd: number;   // shoulder season, standard room
  nightly_peak_usd: number;      // high season / suite
  currency_native: string;       // "EUR", "JPY", "USD"
  rate_confidence: "verified" | "estimated";
  rates_last_checked: string;    // ISO date

  // --- seasonality (enrichment) ---
  seasonality: {
    peak: string[];    // months: ["jul", "aug"]
    shoulder: string[];
    low: string[];
    closed?: string[]; // some properties shut in off-season
  };

  // --- curator metadata (enrichment) ---
  property_type: "resort" | "urban" | "country-house" | "ryokan" | "villa" | "boutique";
  vibe_tags: string[];           // ["quiet", "adults-mostly", "sea-view", "wellness"]
  transfer_notes?: string;       // free-text caveats
  booking_url: string;           // direct booking, never OTA
};
```

### 4.3 Other entities
- **User**: email, timezone, preferences (free-text memory), created_at.
- **Thread**: email thread id, user, state (`awaiting_user` | `searching` | `closed`), parsed request (destination, dates, pax, budget, cabin, preferences), messages[].
- **Watch** (scheduled query): user, cron expression, parsed query, last_run_at, last_sent_at, status.
- **SearchResult**: hotel_ref, nightly_rate, total, flight_offer, score, sources[], timestamp.

### 4.4 Enrichment pipeline

One-time script (`scripts/enrich.ts`), rerun quarterly or when the upstream catalog changes:

1. **Geocode** each hotel (name + city) → `lat`/`lng` via Google Geocoding or Mapbox.
2. **Cluster** into `region_cluster` — partly automated (bbox grouping), partly hand-curated for named regions (Napa, Amalfi, Cotswolds).
3. **Airports** — for each `lat/lng`, find commercial airports within 300km from an OpenFlights-derived list; rank by `distance_km` + drive-time (Google Distance Matrix); hand-review rank 1 for edge cases (e.g. Post Ranch → MRY before SFO).
4. **Rates** — v1: scrape the hotel's own booking widget across sample dates (low/shoulder/peak) → derive floor/typical/peak. Mark `rate_confidence: "estimated"`. v1.5: overwrite with supplier feeds → `"verified"`.
5. **Seasonality** — derived from the rate scrape (months where floor rate jumps define peak) + manual override for destination norms.
6. **Vibe tags** — LLM-assisted draft from property descriptions, then hand-reviewed. This is where the "curated voice" earns its keep; do not fully automate.

Output is validated against a Zod schema and diffed against the previous enriched file before commit so changes are auditable.

---

## 5. System Architecture (Backend)

```
┌──────────────────┐      ┌────────────────────┐      ┌────────────────────┐
│  Inbound email   │─────▶│  Mail ingress      │─────▶│  Agent orchestrator│
│ (SES/Postmark)   │      │  (webhook → parse) │      │  (AI SDK)          │
└──────────────────┘      └────────────────────┘      └─────────┬──────────┘
                                                                │
               ┌────────────────────────────────────────────────┼─────────────────────┐
               ▼                                                ▼                     ▼
     ┌──────────────────┐                          ┌──────────────────────┐  ┌──────────────────┐
     │ Michelin catalog │                          │ Hotel availability   │  │ Flight search    │
     │ (JSON → indexed) │                          │ (supplier API / web) │  │ (Duffel/Amadeus) │
     └──────────────────┘                          └──────────────────────┘  └──────────────────┘
                                                                │
                                                                ▼
                                                    ┌──────────────────────┐
                                                    │  Postgres (threads,  │
                                                    │  users, watches)     │
                                                    └──────────────────────┘

                         ┌─────────────────────┐
                         │  Scheduler (cron)   │──▶ enqueues watch runs → orchestrator
                         └─────────────────────┘
```

### 5.1 Components

- **Mail ingress**: Postmark or SES inbound webhook. Parses MIME, extracts thread id (In-Reply-To/References headers), attaches user, enqueues to orchestrator.
- **Agent orchestrator**: Next.js route handler (Vercel). Uses the **Vercel AI SDK** with tool calls:
  - `resolveDestination(city|country)` → candidate Michelin Keys hotels
  - `searchHotelAvailability(hotelId, dateRange, pax)`
  - `searchFlights(origin, dest, dateRange, pax, cabin)`
  - `scoreAndRank(results, preferences, budget)`
  - `draftReply(thread, results)` — produces the curator-voice email
  - `createWatch(...)` / `updateWatch(...)` / `cancelWatch(...)`
- **Catalog service**: loads `michelin_keys.json` into Postgres + a lightweight text index (pg_trgm or a small vector index for fuzzy destination matching — "Napa" → "St. Helena", "Rutherford").
- **Hotel availability**: v1 — direct-booking URL + scraped/published rates where allowed; v1.5 — integrate a GDS or aggregator (Expedia TAAP, HotelBeds) scoped to the Michelin set.
- **Flight search**: Duffel (simplest) or Amadeus Self-Service. Cache offers briefly.
- **Scheduler**: **Vercel Cron Jobs** hitting `/api/watches/tick` every N minutes; tick fans out eligible watches to the orchestrator as background jobs.
- **Storage**: Postgres (Neon/Supabase). Object storage only if we start caching PDFs/itineraries.
- **Outbound mail**: same provider as ingress, with reply-to set to preserve threading.

### 5.2 Implementation notes (to verify at build time)
- **AI SDK** usage (streaming tool calls, multi-step agent loop) and **Vercel Cron Jobs** config both have APIs that move. Consult the bundled skills `vercel-plugin:ai-sdk` and `vercel-plugin:cron-jobs` before writing the orchestrator and scheduler — do not rely on memorized APIs.
- Model choice: Claude Sonnet 4.6 for orchestration (cost/latency), Opus 4.7 only for the final draft when a reply is ambiguous or high-stakes.
- Prompt caching on the system prompt + Michelin catalog summary (the catalog is large-ish and stable — perfect cache candidate).

---

## 6. Agent Behavior Spec

### 6.1 Parsing contract
Every inbound email is classified into one of:
- `new_request` — start a new thread
- `refine` — continuation of an existing thread (resolved by In-Reply-To)
- `watch_create` / `watch_update` / `watch_cancel`
- `profile_update` — preferences
- `unknown` — reply asking one clarifying question

### 6.2 Search contract
Hotel candidates are **always** drawn from `michelin_keys.json`. The model cannot fabricate properties. Tool output is the only source of truth fed back into the draft step.

### 6.3 Budget contract
- If ≥1 option fits under the cap → send top pick + alternatives.
- If nothing fits → explain honestly, offer (a) nearest city that fits, (b) smallest budget bump that unlocks an option, (c) adjacent dates.

### 6.4 Safety rails
- No links outside whitelisted domains (hotel direct sites, airline sites, booking partners).
- Never claim a rate is guaranteed; always "as of <timestamp>, subject to availability".
- PII: email addresses only; no passport/payment data in v1.

---

## 7. Milestones

| Phase | Scope | Exit criteria |
|---|---|---|
| **M0 — Skeleton** | Inbound/outbound email roundtrip, Postgres schema, catalog loaded | Can reply "hello" in a thread |
| **M1 — Ad-hoc** | Full Job A with Duffel flights + direct-booking hotel links | 10 real requests → curated replies, manual QA |
| **M2 — Watch** | Job B with Vercel Cron + digest formatting | 3 watches run for a week without incident |
| **M3 — Polish** | Preferences memory, clarifying-question quality, reply formatting | Qualitative test with 5 friendly users |
| **M4 — Beta** | Rate limits, abuse protection, opt-out, basic metrics | Public beta invite |

---

## 8. Open Questions

1. **Monetization**: referral fees from hotel/airline partners, or flat subscription? Affects whether we ever transact vs. stay a hand-off.
2. **Flight scope**: economy only for v1, or include premium/business? Budget math changes a lot.
3. **Catalog refresh**: who owns quarterly updates to `michelin_keys.json`?
4. **Multi-destination trips**: out of scope for v1 — confirm?
5. **Group size cap**: hard-limit at 2 adults + 2 kids for v1 to simplify availability calls?

---

## 9. Non-Goals (v1)

- Mobile app, web dashboard, or chat UI.
- Cheapest-price optimization or fare alerts.
- Non-Michelin-Keys hotels.
- In-product payment / booking confirmation.
- Multi-leg or open-jaw itineraries.
