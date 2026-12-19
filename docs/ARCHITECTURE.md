# Architecture and workflow

## 1. System at a glance

```
 FOUNDER (admin)
   │  domain · website URL · pitch deck (PDF/PPTX) · optional docs · sender mailbox
   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ S1 INTAKE  ── file store (deck) ── web fetcher (site, /pricing, /about, /blog) │
└──────────────┬───────────────────────────────────────────────────────────────┘
               ▼
┌──────────────────────────────┐   low-confidence fields   ┌────────────────────┐
│ S2 INTENT CLASSIFIER (LLM-1) │ ────────────────────────► │ S3 ADAPTIVE Q&A    │
│ B2B/B2C · layer · vertical · │ ◄──────────────────────── │ (LLM-2 writes Qs,  │
│ motion · ACV · stage + proof │      founder answers      │  founder answers)  │
└──────────────┬───────────────┘                           └────────────────────┘
               ▼   CONTEXT PACKET (one versioned JSON: profile + answers + deck + site)
┌──────────────────────────────────────────────────────────────────────────────┐
│ S4 GTM STRATEGY (LLM-3) ─► in-app view + PDF download                         │
└──────────────┬───────────────────────────────────────────────┬───────────────┘
               ▼                                               ▼
┌──────────────────────────────┐                ┌──────────────────────────────┐
│ S5 PROSPECT DISCOVERY        │                │ S8 COMPETITOR INTEL (LLM-6)  │
│ LLM-4 + search grounding     │                │ signals: hiring surges, M&A, │
│ + enrichment API (emails)    │                │ CEO change, funding, launches│
│ + CSV fallback               │                │ ─► in-app view + PDF         │
└──────────────┬───────────────┘                └──────────────────────────────┘
               ▼
 S6 SCORE (LLM sub-scores + deterministic code) ─► S7 WRITE & SEND (LLM-5, founder's
 mailbox via OAuth, approval gate, opt-out list) ─► S9 TRACK (reply classifier LLM-7)
               ▲                                                   │
               └──────────── S10 LIGHTHOUSE PROTOCOL (weekly cron) ◄┘
                  re-runs S5→S7 for new prospects, dedupes, weekly digest
```

## 2. Workflow, stage by stage

### S1 Intake
- **Inputs (required):** company domain, website URL, pitch deck (PDF or PPTX, ≤ 25 MB), sender mailbox connection, sender name, physical postal address.
- **Inputs (optional):** one-pager, case study, 3 current customers, known competitors, do-not-contact list, goal ("20 meetings in 30 days"), approval mode.
- Site crawler fetches the home page plus up to 10 same-domain pages (pricing, about, product, customers, careers, blog). Deck is parsed to text per slide; image-only slides go to the multimodal model.
- Output: `raw_sources` stored with URL/slide reference so every later claim can cite its origin.

### S2 Intent classification (LLM-1)
One structured-output call over site text + deck text. Returns `startup_profile` ([schema](../schemas/startup_profile.json)):

| Field | Example values |
|---|---|
| business_model | B2B, B2C, B2B2C, D2C, marketplace, B2G |
| product_layer | vertical SaaS, horizontal SaaS, API/devtool, data/infra, fintech infra, hardware+software, services-led, marketplace |
| vertical | healthcare, logistics, edtech… |
| sales_motion | product-led, sales-led, hybrid, partner/channel |
| buyer & user | economic buyer role, end-user role |
| pricing_model & ACV band | per seat, usage, flat; <$1k, $1–10k, $10–50k, >$50k |
| stage & traction | idea, pre-revenue, early revenue; logos, users |
| pain, value, proof | each with source citation |

Every field carries `confidence` (0–1) and `evidence` (URL or slide number). Fields under 0.7 or missing feed S3.

### S3 Adaptive questionnaire (LLM-2)
- LLM-2 receives the profile and a question bank keyed by intent (B2B SaaS → ACV, buyer title, sales cycle, integration dependencies; B2C → CAC tolerance, channels, purchase frequency; marketplace → which side is supply-constrained).
- Generates 5–10 questions, each mapped to the profile field it fills. Types: single choice, multi-choice, short text, number.
- Founder answers; answers overwrite inferred values and are marked `source: founder`. Founder can also edit any inferred field directly.
- Result: the **Context Packet**, a single versioned JSON that every later stage reads. Nothing downstream re-reads the deck or site directly.

### S4 GTM strategy report (LLM-3)
Generated from the Context Packet. Sections: product summary, 2–3 ranked ICP segments with reasons (urgency, reachability, budget, triggers), buyer personas, positioning and messaging, channel recommendation (warm intros, communities, partners, cold email), 7-day action plan, assumptions to test. Rendered in the app and exported as PDF (server-side HTML→PDF). Every factual claim keeps its citation.

### S5 Prospect discovery (LLM-4 + search + enrichment)
- The same Context Packet is routed to LLM-4 with web search grounding. It turns each ICP segment into search queries and returns candidate **companies** with the public signal that makes them a fit now (hiring for X, raised funding, launched Y, new leader).
- For each company: target roles from the persona → contact name and title from public pages; **LinkedIn and X profile URLs** stored as links only.
- **Work emails come from a licensed enrichment/verification provider, not from the LLM.** LLM-guessed emails are never sent to. Each email has a verification status (valid, catch-all, unknown, invalid).
- Fallback and demo path: CSV upload with the same schema.
- Dedup against existing leads, the do-not-contact list and the global suppression list.

### S6 Scoring
LLM returns sub-scores with a one-line evidence note each; plain code computes the total so it is reproducible ([schema](../schemas/lead_score.json)):

| Sub-score | Weight |
|---|---|
| ICP fit (industry, size, region) | 30 |
| Persona fit (role, seniority) | 20 |
| Timing signal (recency and strength of trigger) | 25 |
| Pain match (evidence the problem exists) | 15 |
| Reachability (verified email, public profile) | 10 |

Rules in code: no verified email → cannot be sent to; signal older than 180 days → timing capped at 30% of its weight; total < 50 → hidden by default.

### S7 Write and send on the startup's behalf (LLM-5)
- One personalised email per lead from the Context Packet + the lead's own cited facts; 3-touch sequence (day 0, 3, 7). No invented proof or metrics.
- Sent **from the founder's own mailbox** via Gmail API or Microsoft Graph OAuth (not a shared platform domain), so replies land with the founder.
- Pre-send checks: SPF/DKIM/DMARC present, daily cap per mailbox (start 20–30/day, ramp), unsubscribe link and List-Unsubscribe header, physical address in footer, suppression list.
- Approval modes: review each, approve batch, or auto-send (auto-send unlocks only after the founder has approved 2 batches and bounce rate < 3%).

### S8 Competitor intelligence report (LLM-6)
- Input: founder-named competitors plus competitors LLM-6 finds from the Context Packet.
- For each competitor, collects dated, cited signals: hiring surges by function (e.g. 15 sales roles in 30 days → moving upmarket), acquisitions, CEO/leadership changes, funding, launches, pricing changes, new markets.
- Output per competitor: overlap score with the startup, "why they compete" (shared ICP, pain, channel), signal timeline, what it means for the startup, suggested counter-move. Shown in app and downloadable as PDF.
- Signals without a source URL and date are dropped, not shown.

### S9 Track
Reply ingestion via the mailbox API. LLM-7 classifies: interested, meeting request, not now, wrong person (with referral), unsubscribe, bounce, out-of-office. Unsubscribe and bounce stop the sequence automatically. Interested replies get a drafted response for the founder; the app never auto-replies in a live conversation. Outcomes feed back into the ICP and messaging.

### S10 Lighthouse Protocol (weekly)
- Weekly scheduled job per active workspace (default Monday 09:00 workspace time).
- Re-runs S5 with the latest Context Packet plus last week's learning (which segments replied), finds **new** prospects and fresh signals on old ones, dedupes, scores, drafts.
- Sending follows the workspace approval mode; default is "approve weekly batch", with a weekly digest email to the founder (new leads, signals, replies, meetings).
- Guardrails: weekly send cap, stop if bounce > 3% or spam complaints > 0.1%, pause if the founder hasn't logged in for 14 days, never re-contact anyone who opted out or was contacted in the last 90 days.

## 3. LLM call contracts

| Call | Input | Output | Notes |
|---|---|---|---|
| LLM-1 Intent | site text, deck text/images | `startup_profile` | structured JSON, confidence + evidence per field |
| LLM-2 Questions | profile, intent question bank | `question_set` | max 10 Qs, each mapped to a field |
| LLM-3 Strategy | Context Packet | strategy sections | citations required |
| LLM-4 Discovery | Context Packet, ICP | candidate companies + contacts | search-grounded; no emails generated |
| LLM-5 Writer | Context Packet, lead facts | email sequence | banned: invented metrics, fake familiarity |
| LLM-6 Competitor | Context Packet, competitor list | `competitor_signal[]` | search-grounded; dated + sourced only |
| LLM-7 Reply | email thread | class + draft | never auto-sends a reply |

All calls: JSON schema-enforced output, schema validation in code, one retry on invalid JSON, token and cost logged per workspace.

## 4. Data model (core tables)

`workspace` · `user` · `source_document` · `context_packet` (versioned) · `strategy_report` · `icp_segment` · `persona` · `company` · `contact` (email, verification_status, linkedin_url, x_url, source) · `signal` (type, date, url) · `lead_score` · `sequence` · `message` · `reply` · `suppression` (global + workspace) · `competitor` · `competitor_signal` · `lighthouse_run` · `usage_ledger`.

## 5. Reference stack

| Layer | Choice |
|---|---|
| Frontend | Next.js |
| API | Python Django (session auth, PostgreSQL) serving the Angular dashboard |
| LLM | Gemini (structured output; Google Search grounding for S5 and S8) |
| Jobs and scheduler | queue workers + Cloud Scheduler (Lighthouse cron) |
| DB / files | Postgres, object storage for decks and PDFs |
| Parsing | PDF/PPTX text extraction; multimodal model for image slides |
| PDF reports | HTML templates → headless Chrome |
| Email | Gmail API / Microsoft Graph OAuth; licensed email finder + verifier |
| Observability | per-call cost, latency, schema-failure rate; deliverability dashboard |
