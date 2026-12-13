# Learning loop, earned autonomy, warm paths, early signals (ADR-111 to ADR-115)

Written 2026-12-13 after reading the code and checking what outside sources allow. Five ideas, five slices. Each is a separate PR, ordered by dependency. Principle unchanged: **a model proposes, deterministic code verifies, a person approves.**

## What already exists (so we extend, not rebuild)

| Idea | Already in the repo | Missing |
|---|---|---|
| 1. Outcome learning | `lead_outcomes` (silence is censored, never negative), `experiments` + `funnel()` by arm, `edit_insights` (edited vs unedited reply rate, floor of 5) | No record of *which evidence, angle and claim* each sent email used, so nothing can be attributed |
| 2. Learn from edits | `drafts.derived_from_id` pairs, `domain/edits.describe` (arithmetic, no model), `draft_lessons` (propose, person approves, then into prompt) | No edit-rate over time, no per-segment edit rate, no style profile, "edits shrink" is not shown |
| 3. Earned autonomy | `approval_mode` locked to `review_all` (validator in `domain/campaign.py`), send guard in `mail/smtp.py` | Everything. This **contradicts a locked product rule**, so it is built dark, owner-only, and `needs-human` |
| 4. Warm paths | `connections` (LinkedIn export, no emails stored), `referrals/finder` (rule-built note, no model), `saved_people`, graph `entities/edges` | Only company-match on connections. No alumni, no shared GitHub, no investor portfolio, no forwardable blurb |
| 5. Pre-posting signals | `watchlist`, `signal_events` (kinds hiring/news/launch/funding), poll of ATS boards, careers-page watch | Only postings produce signals. Funding, new leader, team-page change, commit burst are absent |

## Research findings that shaped the design

- **Reply rates are 2 to 8 percent**, so a per-variant test needs on the order of 100 replies to be conclusive. A solo user will never reach that per claim. Therefore: **no automatic winner-picking.** We show counts with a Wilson interval and a floor below which no rate is printed (the repo's `_FLOOR = 5` precedent), and let a person decide. Learning is a *proposal*, same as `draft_lessons`.
- Judge by **positive reply rate**, not raw reply rate: unsubscribes and "wrong person" inflate the headline. `outcome.py` already separates these.
- Vendor claims that trigger-based outreach beats generic are vendor data. We measure it on the user's own sends (signal-triggered vs not) rather than assume it.
- **Bandits** (Thompson sampling) suit low volume, but they hide the evidence. The repo already holds back 20 percent exploration (`EXPLORATION_SHARE`). We keep fixed weights and a person in the loop; allocation by posterior is a later, opt-in step.
- **GitHub REST**: unauthenticated is 60 requests/hour per IP; authenticated 5,000/hour. `GET /orgs/{org}/events` and repo `commits` are public. We use an optional token (a free resource the owner already has), conditional requests (ETag), and a small cap per run. Respect hard rule 8: one token, no rotation.
- **Funding news**: Entrackr, Inc42 and StartupTalky publish funding stories but no licence for reuse was found, and `terms.py` is the repo's rule that a source is polled only after its terms were read. So **no scraping of news sites.** Funding signals come from (a) the owner's own supervised Claude in Chrome saving a cited note (the ADR-106 pattern), (b) a search-chain query the app already has providers for, and (c) a manual "add funding signal" with a source URL. Each carries its URL as evidence.
- **LinkedIn**: hard rule 4 stands. Alumni and mutual-connection data come only from the owner's exported file or the owner's own supervised browser session.

## Slice 1: attribution, the data everything else needs (ADR-111)

New table `message_features` (one row per sent first email; migration, additive):
`message_id, draft_id, lead_id, campaign_id, org_id, evidence_kinds[] (research_hook | persona_proof | signal | referral), angle (enum: proof, stack_match, signal_trigger, referral, generic), role_family, segment_key, claim_ids[], word_count, has_ask, subject_style, created_at`.

- Computed by **pure code from the draft's own `claims`** (already evidence-mapped), never a model. A draft with no mapped claims is `generic`.
- `segment_key` = `campaign_kind:role_family:warmth` (warmth = cold | referral | signal).
- Backfill from existing drafts/messages, read-only, idempotent.
- `GET /insights/what-works`: for each dimension (angle, evidence kind, claim id, role family, signal-triggered) returns sent, settled (non-censored), positive, Wilson 80 percent interval; **rate is null below the floor** and the text says "not enough yet". Joins `lead_outcomes` only.
- Proposals, not actions: when one angle leads another with non-overlapping intervals, create a `proposed` item (reuses `draft_lessons` states: proposed, approved, dismissed) that, once approved, adds one line to the drafting prompt. Never auto-applied.
- Dashboard: "What works" card on Insights. Claim-level test: individual proof ids are the unit ("I built X" vs "I know your stack"), which the persona already models.

## Slice 2: learn from edits, make it visible (ADR-112)

- `draft_edit_stats` computed (no new table needed first; a view-like query): per approval, **edit distance ratio** (token-level, `difflib`) between model draft and approved text, word delta, sentences removed/added.
- `GET /insights/edit-trend`: rolling edit ratio over the last N approvals, per segment, with counts. This is the "edits shrink" proof.
- **Style profile** from approved human edits only (arithmetic: average sentence length, greeting and sign-off the human keeps typing, phrases removed 3+ times, contractions). Surfaces as proposed lessons in the existing `draft_lessons` flow, with draft ids as evidence. Kicks in at 30 edits as a visible progress meter ("12 of 30 edits learned from"), below that it says so.
- Reuse `lessons` injection already in `generate_draft`. Add a cap of 8 approved lessons so the prompt cannot grow without bound.

## Slice 3: earned autonomy, offered, never assumed (ADR-113) — `needs-human`

This changes sending behaviour and a locked rule, so: **dark by default, owner-only, per segment, revocable, and PR labelled `needs-human` (not auto-merged).**

- Table `autonomy_grants (org_id, segment_key, state offered|granted|revoked, offered_at, granted_by, granted_at, revoked_at, basis jsonb)`.
- **Eligibility is computed in `domain/autonomy.py` (pure):** at least 30 approvals in the segment, median edit ratio under 5 percent across the last 20, **zero** validation failures and zero unsubscribe/complaint-class replies in the last 30 sends, mailbox health green, send mode not `disabled`. Any miss means not eligible, with the reason shown.
- Offer appears as a card; only the owner can grant. Grant never covers replies (replies stay `review_all`, ADR for replies unchanged), never follow-ups beyond the first, never a lead with any claim that failed the claim check.
- **Auto-approval still passes through the same single send guard** (`effective_send_mode`) and the same window, caps and suppression checks. It only replaces the human click on a draft that already passed `validate_draft` plus the claim check. LLM output still cannot trigger a send directly; code approves a verified draft under a person's standing grant.
- Automatic **revocation**: a bounce spike, a complaint, a failed claim check, or the edit ratio rising above 15 percent revokes the grant and raises an alert. A banner shows "auto-sending N segments" with a one-click Revoke all.
- Every auto-approval writes an `events` row naming the grant id, so the audit trail says "approved by grant X", not by a person.
- `domain/campaign.py` keeps `review_all` as the campaign default; the grant is a separate layer, so the validator test stays meaningful. A structural test asserts only one function reads grants.

## Slice 4: warm-path finder (ADR-114)

- `domain/warmpath.py` (pure): ranks routes to a target person/company: `1st-degree at company` > `1st-degree who worked there` > `alumni of the same school at company` > `shared GitHub repo/org` > `investor portfolio overlap` > `cold`. Score = route strength × the user's own `connections.strength` rating (never inferred, ADR-072).
- Data, all from sources the rules allow: connections export (already), new `education` column parsed from the export when present plus user-entered school in `profile_facts`; alumni match by normalised school name; GitHub via public API for org members/contributors of repos the user also touched (optional token); investor portfolio from a hand-curated `data/portfolios/*.json` the owner maintains and cites, plus the graph.
- Output per target: `route`, `why` (every hop cited), and **two messages built by rules, no model** (ADR-042 precedent, because the user sends them under their name): (1) the ask to the connection, (2) a short forwardable blurb ≤ 70 words using only confirmed `profile_facts` ids. Both are text and a link the user opens; nothing is sent.
- Cold email becomes the fallback: the lead page shows "Warm route available" and the drafter is not run until the user chooses, configurable per campaign (`prefer_warm`, default off).
- MCP tool `get_warm_paths` (read-only) so the owner's Claude can use it.

## Slice 5: earlier signals (ADR-115)

Extend `SIGNAL_KINDS` with `leadership`, `team_change`, `commit_burst` (funding exists). Migration alters the check constraint only.
- `commit_burst`: GitHub public events for the org's GitHub login, 7-day commit count vs prior 28-day median, flagged at 3× and ≥ 10 commits. Small cap per run, ETag, optional token.
- `team_change`: generalises the existing careers-page watch to a configured `team`/`about` URL: content hash change plus a **diff of names** (a new person is a lead, shown, not created).
- `leadership`: detected from the team-page diff (new title matching engineering/CTO/head of) and from owner-captured notes.
- `funding`: owner-added or captured with a required source URL; fund-closed and partner-wrote-about-your-area are saved as `news` with the citation. No scraping of news sites.
- Each signal has a **freshness window and a "why this matters" line**, rule-written. A signal proposes; it never creates a lead or a draft (ADR-049 holds). Acting on one marks the outreach `warmth=signal`, which feeds slice 1 so we measure whether early outreach actually works.

## Order, risk, rollback

| # | PR | Migration | Risk | Merge |
|---|---|---|---|---|
| 1 | attribution + what-works | additive table | low | auto after CI |
| 2 | edit trend + style lessons | none | low | auto after CI |
| 5 | signals | constraint widen | low | auto after CI |
| 4 | warm paths | additive column | low, no sending | auto after CI |
| 3 | earned autonomy | additive table | **changes sending behaviour** | `needs-human`, not merged by me |

Rollback for each migration is its downgrade; slice 3 is also disabled by `DELETE` of grants or one setting.

## Honest limits

- A single user's volume will not make claim-level results statistically significant for months. The product says so on the screen instead of showing a confident rate.
- Silence stays censored, never a loss.
- Edit-based learning learns the user's taste, not what recipients prefer; the two are shown side by side so they are not confused.

## What was built, and where it differs from the plan (2026-12-13)

| Slice | PR | Differences from the plan |
|---|---|---|
| 1 What works | #249 merged | No `message_features` table: attribution is computed on read from `drafts.claims` and `lead_outcomes`, so there is nothing to backfill. Hints only; no `draft_lessons` proposals yet. |
| 2 Edit trend and style | #250 merged | As planned. Style lessons are greeting, sign-off, contractions and sentence length. The 8-lesson prompt cap is not built yet. |
| 5 Early signals | #251 | No news scraping, no team-page name diff (ADR-054 keeps only a hash). GitHub bursts counted in pushes, unauthenticated. Funding and leadership are saved by a person with a source page. |
| 4 Warm paths | #252 | Routes: same company, or an investor from an owner-written, cited portfolio file. Shared GitHub and alumni of the target person are not built (no data). `prefer_warm` per campaign is not built. |
| 3 Earned autonomy | #253 `needs-human` | Segment is a campaign. Revocation inputs are opt-outs/hostile replies, bounces, edit trend and validation failures; the mailbox-health input is not used (the send guard and mailbox pauses already stop sends). |

Later, if the numbers justify it: persist what-works hints as approvable lessons, a team-page diff decision, per-campaign `prefer_warm`, and Thompson-sampling allocation (opt-in).
