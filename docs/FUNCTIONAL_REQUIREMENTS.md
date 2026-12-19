# Functional requirements

Priority: **P0** = MVP/demo, **P1** = after first users validate, **P2** = later.

## FR-A Onboarding and intake
| ID | Requirement | P |
|---|---|---|
| FR-A1 | Founder signs up and creates one workspace per startup. | P0 |
| FR-A2 | Accept company domain, website URL and pitch deck (PDF/PPTX ≤ 25 MB). Reject a URL whose domain doesn't match the company domain unless confirmed. | P0 |
| FR-A3 | Crawl up to 10 same-domain pages; respect robots.txt; show which pages were read. | P0 |
| FR-A4 | Extract deck text per slide; send image-only slides to multimodal model. | P0 |
| FR-A5 | Accept optional inputs: customers, case study, competitors, do-not-contact list (CSV), goal, approval mode. | P0 |
| FR-A6 | Connect sender mailbox via Google or Microsoft OAuth; capture sender name and postal address. | P0 |

## FR-B Intent classification and questionnaire
| ID | Requirement | P |
|---|---|---|
| FR-B1 | Classify business_model, product_layer, vertical, sales_motion, buyer, pricing model, ACV band, stage, with confidence and evidence per field. | P0 |
| FR-B2 | Show the inferred profile; every field editable by the founder. | P0 |
| FR-B3 | Generate 5–10 follow-up questions chosen by intent and by low-confidence fields. | P0 |
| FR-B4 | Store answers as founder-sourced and merge into a versioned Context Packet. | P0 |
| FR-B5 | Any edit to the Context Packet marks downstream reports as stale and offers regeneration. | P1 |

## FR-C GTM strategy report
| ID | Requirement | P |
|---|---|---|
| FR-C1 | Generate strategy: summary, 2–3 ranked ICPs with reasons, personas, positioning, messaging, channel recommendation, 7-day plan, assumptions. | P0 |
| FR-C2 | Display in-app and export as branded PDF. | P0 |
| FR-C3 | Every factual claim links to its source (URL, slide or founder answer). | P0 |
| FR-C4 | Version history; compare two versions. | P2 |

## FR-D Prospect discovery
| ID | Requirement | P |
|---|---|---|
| FR-D1 | Generate search queries per ICP and return candidate companies with a fit reason and a dated, sourced signal. | P0 |
| FR-D2 | Find contacts by target role: name, title, LinkedIn URL, X URL, source URL. | P0 |
| FR-D3 | Obtain work email only from a licensed finder/verifier; store verification status. Never send to an LLM-generated address. | P0 |
| FR-D4 | CSV import with column mapping; bundled, clearly labelled sample dataset for demos. | P0 |
| FR-D5 | Dedup by company domain and email; apply workspace and global suppression lists. | P0 |
| FR-D6 | Show data origin and verification status on every lead. | P0 |

## FR-E Scoring
| ID | Requirement | P |
|---|---|---|
| FR-E1 | LLM returns 5 sub-scores with one-line evidence; code computes 0–100 total from fixed weights. | P0 |
| FR-E2 | Code-enforced caps (no verified email = not sendable; stale signal capped). | P0 |
| FR-E3 | Sort, filter and bulk-select by score, segment, signal type. | P0 |
| FR-E4 | Weights adjust from reply outcomes per segment. | P1 |

## FR-F Outreach on the startup's behalf
| ID | Requirement | P |
|---|---|---|
| FR-F1 | Generate a personalised 3-touch sequence per lead, editable before send. | P0 |
| FR-F2 | Approval modes: per email, per batch, auto-send (unlocked by rules in ARCHITECTURE S7). | P0 |
| FR-F3 | Send from the founder's mailbox via OAuth; respect per-mailbox daily caps and ramp. | P0 |
| FR-F4 | Every email has unsubscribe link, List-Unsubscribe header, sender identity and postal address. | P0 |
| FR-F5 | Check SPF/DKIM/DMARC before first send; block and explain if missing. | P0 |
| FR-F6 | Stop sequence on reply, bounce or unsubscribe. | P0 |
| FR-F7 | LinkedIn/X: generate message drafts for the founder to send manually; no automated sending on those networks. | P1 |

## FR-G Competitor intelligence report
| ID | Requirement | P |
|---|---|---|
| FR-G1 | Build competitor list from founder input plus discovered competitors; founder can remove/add. | P0 |
| FR-G2 | Collect dated, sourced signals: hiring surges by function, acquisitions, leadership/CEO change, funding, launches, pricing changes, new markets. | P0 |
| FR-G3 | Per competitor: overlap score, why they compete, signal timeline, implication, suggested counter-move. | P0 |
| FR-G4 | Drop any signal without URL and date. | P0 |
| FR-G5 | Display in-app and export as PDF. | P0 |
| FR-G6 | Weekly competitor change alerts via Lighthouse. | P1 |

## FR-H Tracking and learning
| ID | Requirement | P |
|---|---|---|
| FR-H1 | Ingest replies; classify into 7 classes. | P0 |
| FR-H2 | Draft response for interested replies; founder sends. | P0 |
| FR-H3 | Pipeline view: contacted, replied, meeting, customer. | P1 |
| FR-H4 | Feed outcomes into ICP ranking and messaging. | P1 |

## FR-I Lighthouse Protocol
| ID | Requirement | P |
|---|---|---|
| FR-I1 | Weekly scheduled run per workspace; founder can change day/time or pause. | P1 (demo as manual "Run now" in P0) |
| FR-I2 | Find new prospects and new signals; dedupe against 90-day contact history and suppressions. | P1 |
| FR-I3 | Respect approval mode; default weekly batch approval. | P1 |
| FR-I4 | Weekly digest email: new leads, signals, replies, meetings, spend. | P1 |
| FR-I5 | Auto-pause on bounce > 3%, complaint > 0.1%, or 14 days founder inactivity. | P1 |
| FR-I6 | Weekly send cap per workspace and per mailbox. | P1 |

## FR-J Admin, billing and compliance
| ID | Requirement | P |
|---|---|---|
| FR-J1 | Usage ledger: LLM tokens, searches, enrichment credits, emails per workspace. | P0 |
| FR-J2 | Plan limits and hard spend caps. | P1 |
| FR-J3 | Data subject request handling: find, export, delete a contact across workspaces; global suppression on request. | P1 |
| FR-J4 | Record lawful basis / legitimate-interest assessment per region; region-based send blocks (e.g. stricter EU rules). | P1 |
| FR-J5 | Audit log of every send and approval. | P0 |

## Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-1 | Intake to strategy report in under 3 minutes for a 20-slide deck and 10 pages. |
| NFR-2 | LLM output schema-valid ≥ 98% after one retry. |
| NFR-3 | Hard bounce rate < 3%; spam complaint rate < 0.1% (well under the 0.3% Gmail/Yahoo bulk-sender ceiling). |
| NFR-4 | OAuth tokens and contact data encrypted at rest; least-privilege mail scopes. |
| NFR-5 | Cost per strategy kit and per verified lead visible to the operator. |
| NFR-6 | Every generated claim traceable to a source. |
