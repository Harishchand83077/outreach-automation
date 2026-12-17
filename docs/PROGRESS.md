# Progress

Updated 2026-11-22 (restructured; full history in `docs/archive/`). Read this with `CLAUDE.md` at the start of every session.

## Handoff note (rewrite at the end of every session)

**S57 - market to matches - 2026-12-18.** ADR-126. Market items are ranked by your profile facts and the best are researched by the worker: it finds the company site, its careers page and any Greenhouse/Lever/Ashby board, and watches the board, so postings are scored on Matches like any other. A Research button does one by hand; saved people are ranked the same way. Needs confirmed facts under Your profile. LinkedIn is not fetched by the server. No migration. Redeploy API and dashboard.

**S56 - keys are verified before "connected" - 2026-12-17.** ADR-125. Saving an Apollo, Hunter or Snov key now asks the provider first (free calls) and refuses one it does not recognise; verify uses the same free check; the screen shows verified / not checked / not working. Keys you already saved are checked when the card appears. No migration. Redeploy API and dashboard.

**S55 - hunt mode that works - 2026-12-17.** ADR-124. Found by looking at the live site: the first selectors matched nothing. Reader rewritten for LinkedIn's current feed markup and checked live (6 posts seen, 5 hiring, 2 with an email). The worker now runs the hunt, with a page Stop box, an icon badge, and "My plan" (saved search pages opened in background tabs). **Reload the extension in chrome://extensions, then Run my plan.** Jobs search is not read (no per-job links without clicking).

**S50-S51 - hunt autopilot starts - 2026-12-17. `needs-human` (rule 4 amended, extension behaviour).** ADR-120, plan `docs/plans/hunt-autopilot.md`. Owner instructed Hunt mode: the extension scrolls and refreshes the page you are on and saves hiring posts and job cards (`POST /ext/v1/hunt/ingest`, server-side classifier `domain/hunt.py`). Read-only, capped, started and stopped by a press. LinkedIn selectors are written from knowledge of its markup and **have not been checked against the live site**; do that in Claude in Chrome before trusting the yield. Next: S52 stage triggers (interview booked -> prep pack, offer -> company brief), S53 compensation, S54 daily connectors (need sign-ups). No migration. Reload the unpacked extension and redeploy the API.
**S54 - daily market feeds - 2026-12-17. `needs-human` (migration).** ADR-123. A daily `poll_market` job reads public funding feeds (Inc42, YourStory, ET, TechCrunch) and the Hacker News hiring thread into `market_events`; a Market tab under Discover lets you watch or dismiss; India hiring posts are scored onto Matches. Migration `a7c3e9d15b48`, rollback `alembic downgrade f6b8d2e04c35`. Stacked on S53. Keyed providers (Tracxn, Apollo, Crunchbase) wait for you to sign up and give a key.

**S53 - what should this pay - 2026-12-17.** ADR-122. `POST /compensation/estimate` and a "What should this pay?" panel on an opportunity from in-conversation onward: a band from stated ranges in saved postings (same role and level) plus benchmarks you paste with a source; no number below 3 ranges, no conversion, no model. Stacked on S52 (#264). No migration. Redeploy API and dashboard.

**S52 - stage triggers - 2026-12-17.** ADR-121. Moving an opportunity to in conversation or interviewing creates the interview, queues the prep pack and adds a task; offer adds a "check the brief and pay range" task. The status route now also returns `interview_id`. No migration. Redeploy the API.

**S49 - add jobs where matches are - 2026-12-17.** ADR-119. Postings and boards moved from Profile to the foot of Matches; Profile is "Your profile"; the Pipeline galaxy is opt-in. UI only, no migration. Redeploy the dashboard.

**S48 - one pipeline, in order - 2026-12-17.** ADR-118. Cockpit, Opportunities and Shortlist were three views of one funnel; now Matches (was Shortlist) feeds Pipeline (Board and List tabs), and both sidebars follow the order the work happens. Opportunities lost its duplicate board. No migration, no API change. Redeploy the dashboard. #259 and #233 merged; #256 (framer-motion 15) and #240 (cryptography 51, mypy error in `research/net.py`) are still open.

**S47 - two worlds and an engine room - 2026-12-17.** ADR-117, plan in `docs/plans/product-restructure.md`. #257 (earned autonomy) and #258 (live UI) merged. Sidebar is now a world switch (Outreach / Job hunt) over five and four hubs plus one System entry; hubs show their screens as a tab strip; page explanations clamp to two lines with More; Home draws the pipeline as a flow river; the top bar shows a live drafts-to-review chip. Every URL, route, API and guard is unchanged. No migration. Redeploy the dashboard. **CI note:** the `image and deploy config` job on `main` fails at `docker/setup-buildx-action` with 'authentication required' (Docker Hub / credentials, not code); look at it before the next deploy.

**S46 - a live room and interactive screens - 2026-12-17.** ADR-116. A WebGL shader background (flowing field that bends around the cursor and ripples on click; 2D fallback; 30 fps, pauses when hidden, still under reduced motion), pointer spotlight on cards/rows, tilt on stat tiles, magnetic and ripple primary buttons, a sticky command-deck toolbar on Review, glass Leads toolbar, hero Next-best-action on Overview. Decoration and interaction only. No migration. Redeploy the dashboard. Dev-only `/?preview` fakes a session and API for looking at signed-in screens. The activity chart (Overview, Campaign) now answers the pointer. **Viewed in the preview:** Overview, Review, Leads, Campaigns, Campaign detail, Inbox, Cockpit, Setup. **Not viewed:** the shader was only seen on a software-rendered machine, so check frame rate on a real laptop.

**S45 - earned autonomy - 2026-12-13. `needs-human` (migration, sending behaviour).** ADR-113, slice 3. A campaign with 30 clean approvals and barely-edited drafts is offered standing approval of its first emails; only the owner can turn it on, anyone with admin can turn it off, and code switches it off when opt-outs, bounces or edits rise. Off for everyone until you do. Needs your review because it amends the locked rule that a person approves every first email. Run the migration (`deploy.sh`); rollback `alembic downgrade e5a7c1d93b24`.

**S44 - warm paths - 2026-12-13.** ADR-114, slice 4. A lead's screen shows who you know at the company or at an investor that lists it, with a message to them and a short note they can forward. Add investor pages as files in `data/investor_portfolios/` (each needs its source page). No migration. Redeploy API and dashboard.

**S43 - earlier signals - 2026-12-13. Migration `e5a7c1d93b24` (additive).** ADR-115, slice 5. Watch a company's public GitHub organisation for a burst of pushes, and save funding rounds, new leaders or team changes you saw, each with its source page. The Signals screen shows why each one is worth a look. Redeploy API and dashboard and run the migration (`deploy.sh`).

**S42 - edit trend and style lessons - 2026-12-13.** ADR-112, slice 2. Overview shows 'Drafts learning your voice': edits learned from out of 30, and whether the edit ratio is shrinking. Greeting, sign-off, contraction and sentence-length habits now become proposed lessons you approve. No migration. Redeploy API and dashboard.

**S41 - what works - 2026-12-13.** ADR-111, slice 1 of `docs/plans/learning-loop-and-warm-paths.md` (five ideas: outcome learning, edit learning, earned autonomy, warm paths, early signals). Overview shows positive replies by angle, evidence kind and single claim, with floors and no false winners. No migration. Redeploy API and dashboard. Next: S42 edit trend and style lessons, then early signals, warm paths, and earned autonomy last (`needs-human`).

**S39 - free voice, phase B - 2026-12-10.** ADR-110. Voice answers are recorded in the browser (any modern browser), transcribed through Groq's free Whisper using the existing GROQ_API_KEY, audio never stored. Falls back to the browser recogniser without a key. Stacked on phase A (#246). No migration. Redeploy API and dashboard.

**S38 - Interview Room v2, phase A - 2026-12-10.** ADR-109, plan in `docs/plans/interview-room-v2.md`. Scoring now runs in the request with the failure reason shown (queue is the fallback), quick metrics appear at once, an active session can be resumed after a refresh. Next: phase B, free voice via Groq Whisper. No migration. Redeploy API and dashboard.

**S37 - a session that never gets scored - 2026-12-10.** Owner saw 'Scoring your session' for minutes. `score_session` needs a primary-tier model; when none can serve (cooling down, capped or unconfigured) the job waited. It may now fall back to a fast-tier entry (`TASK_FALLBACK_TIER`; quotes are still verified by code). The report endpoint also returns the scoring job's status and last error, and the screen has a Score again button (`POST /mock-sessions/{id}/rescore`). Root cause on production not confirmed from logs: check the `score_session` job's `last_error`. No migration. Redeploy API and dashboard.

**S36 - link a posting, stop stale pack - 2026-12-10.** An interview can attach a saved job posting (picker on Add and Edit; `job_post_id` on POST/PATCH, org-checked) so the posting text feeds the pack. The detail screen kept polling only once while 'preparing' (the effect did not re-run); it now polls until the status changes. No migration. Redeploy API and dashboard.

**S35 - remove a company's saved passages - 2026-12-10.** Owner-only `DELETE /interview-knowledge?company_domain=` and a Remove button per company on the Interviews screen (two clicks). Role-general passages are never touched. No migration. Redeploy API and dashboard.

**S34 - interview MCP tools - 2026-12-09.** ADR-108. Your own Claude can now list interviews, read a prep pack with its capture checklist, and search the saved knowledge (read-only, wrapped as untrusted, no write tool). No migration. Redeploy the API; PR #241 also still needs a redeploy.

**S33 - personas and speech - 2026-12-08.** ADR-107. The mock interviewer is briefed from stored, cited material about the company and the named interviewer (empty when nothing is known); the company's stressed competencies are asked first; spoken turns wait 0.9 s for the model and speak sentence by sentence with an on-device voice. No migration. Not built: model token streaming, a paid realtime voice.

**S32 - lenses and capture checklist - 2026-12-07.** ADR-106. The report shows how a hiring manager, a bar-raiser and a recruiter would weigh the same quoted scores (arithmetic, no extra model call). `GET /interviews/{id}/capture-checklist` lists pages worth reading for a company before an interview. Hard rule 4 narrowed on the owner's instruction: owner-supervised, one page at a time, LinkedIn included for the knowledge base; the app and worker still fetch nothing. No migration; seed batch in `data/interview_knowledge/`.

**S31 - interview knowledge base - 2026-12-07. `needs-human` (migration).** ADR-105. Cited passages (`interview_knowledge`, migration `d49b2c6f8e13`, rollback `alembic downgrade c38f5a1e7d92`) feed the prep pack and the mock's plan; owner-only form on the Interviews screen; no crawler, LinkedIn refused, contact details redacted. The model's polish of a spoken line now has a 1.6 s budget. **The base starts empty: it is only as good as what you save into it** (one page at a time, with its address). Next: evaluation lenses, interviewer personas from the stored passages, sentence-by-sentence speech. Redeploy API and dashboard and run the migration.

**S30 - owner-only persona editing - 2026-12-02.** ADR-104. Campaign screen has an Edit persona form (owner only); the API refuses persona changes from admins (booking link alone stays admin, ADR-097). No migration. Redeploy API and dashboard.

**S29 - free browser voice - 2026-11-29.** ADR-103. The Interview Room can be spoken: browser speech recognition and synthesis drive the existing text mock, hands-free, with answer timings so pace is computed. No key, no spend, no migration. Paid realtime voice is researched in ADR-103 and not built; it needs your key and ceiling. **Dashboard redeploy needed; API redeploy for the timing fields.**

**S28 - Interview Room, the text-first brain - 2026-11-29. `needs-human` (migration, privacy text).** ADR-102, from `docs/Arkvane - Interview Prep Voice Agent Plan.md`. Built: `domain/interview.py` (playbooks for four role families, plan builder, app-owned follow-up ladder, quote verification, delivery metrics, rewrite check, sensitive-attribute filter), eight additive tables (migration `c38f5a1e7d92`, rollback `alembic downgrade b27e4d9c1a63`), the cited prep pack, interviewer cards from pasted text only, a text mock session, a scorer that stores a score only with quotes code finds in the candidate's words, drills, progress, `/api/v1/interviews*` and `/mock-sessions*`, two job kinds (`build_prep_pack`, `score_session`), and a `VoiceProvider` seam with a fake and spend caps. **Voice is off (`VOICE_ENABLED=false`) and has no real provider: hard rule 5 still stands and choosing one needs a measured spike and your yes.** Not built yet: the `/prep` dashboard page and Interview Room screen, the two read-only MCP tools, booking/status triggers, retention-sweep coverage of the new tables (PRIVACY.md says so), interviewer web research beyond pasted text. **Redeploy and run the migration (`deploy.sh`).**

**S27 - alerts that close themselves - 2026-11-29. `needs-human` (migration).** ADR-098, slice 4 of the Setup control tower. `alerts.resolved_at/resolved_reason` (migration `b27e4d9c1a63`, additive); `ops.resolve_alerts` closes expiry alerts when a grant is renewed and worker alerts when a task recovers; Operations lists only open alerts with a 'Closed by themselves' history; the header shows N critical. Deploy runs the migration (`deploy.sh`); rollback is `alembic downgrade a15d3c7e9b20`. **Owner to review and merge.**

**S26 - 'When would this send?' - 2026-11-29.** ADR-097, slice 3. `GET /setup/send-forecast` (read-only) answers from `domain/forecast.py`, which wraps `domain/scheduling` (window, send days, warm-up cap) so the forecast cannot drift from the sender; Setup gets a simulator with a draggable approval time, a week ribbon, and gates as doors. It never reads or decides the send mode (the screen shows it from the existing `/admin/sending-config`), enqueues nothing and imports no I/O (tests assert it). **Redeploy needed for the route.** Slice 4 (alerts that close themselves) is a migration and is `needs-human`.

**S25 - Setup constellation - 2026-11-29.** ADR-097, slice 2. Setup gains a goal switch (Both / Outreach / Job switch), a List / Map toggle (list is the default; both remembered in this browser only), an SVG constellation of connections in their real states (verified / configured / attention / off / unknown) with a readiness ring and an unlock lens, a per-step drawer with the evidence and a free 'Check again', a mission log once everything is set up, and two palette actions (Verify setup, Go to the next unfinished setup step). Pure logic is in `setupSteps.js` with tests. No new dependency; reduced motion supported.

**S24 - Setup truth model - 2026-11-29.** ADR-097, slice 1 of `docs/plans/setup-control-tower.md`. `GET /setup/health` derives per-step state (attention / verified / configured / off / unknown), last-worked time and open problems from stored rows only (no provider, no DNS, no SMTP, no send-mode decision; a source test enforces it). Setup now shows problems instead of Done for a mailbox with an open expiry alert, names a campaign booking link that books nothing, shows dead jobs, and adds job-hunt steps (resume, boards, threshold, basics, connections, extension, worker, pipeline). Without the route (API not redeployed) Setup behaves as before. Alerts still have no resolved_at: open = unacknowledged and raised within 3 days until the needs-human migration (slice 4). **Redeploy needed for the new route.**

**S23 - job-hunt autopilot - 2026-11-28.** ADR-087. Postings with text score themselves (`SCORE_FIT`, free chain, 40/day), a threshold (default 60%) makes the Shortlist screen, and `GET /job-posts/{id}/pack` plus MCP `get_application_pack` gather recruiters, referrals and paste-ready connection notes. Application basics (`/profile/basics`) seed the answer bank and MCP `get_application_answers` lets the owner's Claude in Chrome fill a form and stop before submit. Lookups still spend a credit only on a press; the extension stays suggest-only; nothing drives LinkedIn. Migration `a15d3c7e9b20`. **Redeploy needed.**

**S21 — lead notes, review campaign filter, keyboard overlay — merged 2026-11-22.** ADR-078/079.
`app.lead_notes` table with `POST/GET /leads/{id}/notes`; notes are immutable, body 1–2000 chars,
cascade-deleted with the lead. Review queue: campaign picker (`<select>`) when workspace has >1
campaign; `?` keyboard shortcut overlay listing all keys. No send changes, no auth changes. 8 new
unit tests. Migration `20261122_1300_lead_notes.py` (revision `e83f1a56b9c2`).

**S20 — bulk reject and campaign health score — merged into `feat/p20-s20-bulk-review-health` on 2026-11-22.**
ADR-076 (campaign health score) and ADR-077 (bulk reject) recorded. `app/domain/health.py` is a
pure module grading campaigns into good/fair/poor/insufficient from their lifetime stats; it feeds a
new `health` field on `GET /campaigns/overview` and shows as a colored badge in the Campaigns screen.
`POST /review/bulk-reject` is the symmetric counterpart to the existing bulk-approve endpoint; the
review queue UI gains a feedback input and "Reject N" button when any drafts are selected. No
migration. 22 new unit tests pass; all unit tests pass, 38 dashboard tests pass, 38 extension tests
pass. **Next: VM deploy (`sudo ./deploy/deploy.sh`) to pick up S19 migrations, then Phase 10
rehearsal (SEND_MODE=allowlist).**

**Fixed from production, 2026-11-18: no Greenhouse posting could ever be fit-scored.**
`feed_url` requested the board list without `?content=true`, and that response carries no
descriptions — so every posting polled from a Greenhouse board was stored with `body_text` NULL
and `fit_store.compute` refused for want of requirements. `docs/ATS_FEEDS.md` had recorded the
parameter as the fix since the shapes were first captured. Measured before changing anything: 13
postings, 166 KB, so the 8 MB cap did not need raising. The field is HTML escaped inside a JSON
string and is flattened by a purpose-built reader that keeps one bullet per line — **not**
`pages.visible_text`, which collapses whitespace because it exists to hash pages. **ADR-075.**
**No backfill: `intake` only overwrites stored text with text, so the next poll of a board fills
in the postings already stored.** See `docs/ISSUES.md`.

**Fixed from production, 2026-11-18: the booking webhook URL was accepted as a campaign's
booking link, and went out in an email.** The URL under `/hooks/booking/{token}` is the secret a
booking provider POSTs to; in an email body it hands every recipient the credential that can mark
a lead booked, and a recipient who clicks it gets 405 because the endpoint only answers POST.
`Persona` refused exactly one wrong shape (the reader's own calendar, F1) and `CandidateProfile`
had **no `booking_url` validator at all**, so a `job_hunt` campaign could store a link `outreach`
would have refused. The question now lives in one function, `why_it_books_nothing()`, called by
both schemas and by the go-live gate. **ADR-074** — numbered above the planned 064-073 because it
is an unplanned repair. The field hints that invited it were corrected too. See `docs/ISSUES.md`.
**The exposed secret has to be rotated by hand, and the stored persona corrected, before that
campaign will draft.**

**Fixed from production, 2026-11-17: a job-hunt campaign could not draft a single email.**
`_persona()` in the worker validated every campaign's persona as an outreach `Persona`, so a
`job_hunt` campaign -- whose persona column holds a `CandidateProfile` -- killed every
`research_lead` job on `sender_name Field required`. The queue said `dead`, the campaign said
`running`, and the review queue said 0, which reads as "nothing has happened yet" rather than as
a crash. See `docs/ISSUES.md`. **After deploying, the dead jobs have to be requeued by hand from
Operations -- nothing drafts retroactively.**

**Fixed from production, 2026-11-17: a hiring-contact lookup returned 500 for a form filled in
correctly.** The dashboard's provider `<select>` rendered `value={lookupWith || usable[0].provider}`
while posting `lookupWith`, so an untouched dropdown displayed a provider and submitted an empty
string; `keys.live` refused the empty name, correctly, and the refusal escaped as a 500. Two more
escapes from the same refusal path were found and closed with it -- an undecryptable key, whose
message names its own fix, and a duplicate address that violated `uq_contact_candidates_email`
*after* the provider had been paid. See `docs/ISSUES.md`.


**Where we are.** The v3 plan is complete. Phases 0–9 are done and deployed; Phases 10–17 (multi-tenant sign-up, Connect Gmail OAuth, MCP connector, browser extension, job-hunt mode, booking webhook, search chain, signals/watchlist, branding, OAuth 2.1 auth server, learning from reviewer edits, full dashboard coverage, Setup page) are all merged and running. **59 of 59 issues resolved.** The API is live at `https://api.arkvane.in`; the dashboard at `https://outreach-automation.sanketyadavdohar123.workers.dev/`.

**Current branch: `feat/p18-membership`** — S18.5, the second v4 slice. It stacks on
`feat/p18-app-split` (S18.0, PR #169), which stacks on `docs/implementation-plan-v4` (the build
plan, PR #168). **Review in that order: #168, then #169, then this.** The banner fix merged
as #167.

**S18.5, in one line.** `current_user` selected a membership with no `order_by`, so a person with
two of them got an arbitrary workspace per request; it is now the oldest membership tie-broken by
id, `/me` names the active workspace and lists the others, and the sidebar prints the name next to
the role. **ADR-068** — the number belongs to the slice, so it runs ahead of 064 to 067, which are
S18.1 to S18.4. **`needs-human`: it changes how sign-in picks a workspace.**

**How reachable that defect was, honestly.** `POST /team/invitations` refuses to invite anybody
who already holds a membership, so the product cannot create the second row today — the reachable
paths are the hand-inserted first `members` row that `DEPLOY.md` §4.1 asks for, a leftover row,
and any later slice that makes two memberships legitimate. It is a latent defect with a one-line
fix, fixed now because four new screens are about to be built on the function that has it. Two of
the seven new tests passed before the fix, because an unordered query is free to be accidentally
consistent; they stay as regression guards and the PR says which ones they are. The invitation
rule itself, which is unordered and matches on email rather than `sub`, is logged in
`docs/ISSUES.md` rather than changed here.

**S18.0, still in review.** `App.jsx` split into one file per screen, plus the two guards that
make such a split safe. No migration, no API change, no behaviour change.

**S18.0, in one line.** `App.jsx` went from 5,374 lines to 731, eleven screen files came out of
it, eleven shared primitives moved to `ui.jsx`, and all 52 declarations were checked
byte-for-byte (comments stripped) to prove nothing but imports changed. **ADR-063.**

**Two new guards, and why they exist.** There is no ESLint in `frontend/`, and neither Vite nor
esbuild fails on an undefined identifier — so a split that forgot an import would build, deploy
and throw on the first render that touched it, and the dashboard suite renders nothing.
`test_dashboard_imports_what_it_uses.py` fails when a module uses something another module
exports without importing it. `test_dashboard_routes_are_registered.py` fails when a screen is
missing any of the four things that register it: a `ROUTES` entry, a `view ===` branch, a `nav`
entry with a real route id, and a nav destination a route pattern matches. Both were proved by
breaking the tree on purpose and watching them fail for the right reason. The three ADR-048
globs are now recursive, so nesting a screen can never blind them, and
`test_connect_sends_mailbox_id.py` no longer names `App.jsx` — it reads every screen, because a
guard that has to be edited whenever code moves is a guard people edit to make it pass.

**v4 planning is done and the repo has been reconciled against it.** `docs/OUTREACH_PLATFORM_V4.md`
stays the *product* source of truth; `docs/IMPLEMENTATION_PLAN_V4.md` is the *build* plan and its §1
lists every point where that document is now out of date (it was written from `e7ec2d7`, before
ADR-057 to ADR-062 landed). Notably: a router already exists, S16.3 and S16.4 are merged so no v3
slice is open, the out-of-office label and its five-day defer already exist, `fit_scores` stands and
`fit_evaluations` is not built, and there is still no resume reader of any kind. The build order is
now the usability slices **S18.0 to S19.7**, and ADR numbers continue from **063**.

**The real baseline, measured 2026-11-17:** `ruff check` clean, `ruff format` clean on 385 files,
`mypy app` clean on 239 source files, 35 dashboard tests pass, 38 extension tests pass with 1
skipped, and **2,806 backend tests pass with none failing** -- an hour's run, which is why the
backend suite goes once per slice and the unit and integration subsets carry the inner loop.

**`SEND_MODE=disabled` verified in the running container.** Nothing has ever been sent to a stranger. All four containers healthy.

**What was recently shipped (see `docs/archive/HISTORY_V3_PLAN.md` for details):**
- ADR-057/S17.1: brand, pages with real URLs, light/dark, router
- ADR-058/S16.3: OAuth 2.1 authorization server so connecting Claude no longer requires pasting a token
- ADR-059/S16.4: reviewer-edit learning — the system can notice patterns and propose standing instructions
- ADR-060: provider connection catalogue (Apollo, Hunter, Snov) with deep links and honest one-click claims
- ADR-061/S17.3: `GET /version`, `PUBLIC_PATHS` guard, five routers fixed to take `SettingsDep`
- ADR-062: Setup page listing what a workspace still has to connect; Apollo endpoint corrected

**Phase 10 — rehearsal and the go-live gate — is what remains.**

## Next up

1. ~~**Phase 9 slice 2 — privacy and retention (D6).**~~ Done. `DELETE /leads/{id}` as a real erasure, the
   retention sweep in the `Scheduler` (Q7's default is 12 months), and a `PRIVACY.md` that
   describes what this system actually does with a lead's data — including that public page text
   goes to providers marked `allow_pii=false` and a lead's name, address and reply never do.
   **D6 is the last issue outside Phase 8.**
2. ~~**S18.0 — split `App.jsx` and add the registration guard.**~~ Done, in review (ADR-063, #169).
   ~~**S18.5 — deterministic membership resolution.**~~ Done, in review (ADR-068) and
   **`needs-human`, so it waits for you rather than for CI.** Next: the Inbox (S18.1), the
   campaigns table (S18.2), the next-step panel (S18.3) and the contact waterfall (S18.4).
   `docs/IMPLEMENTATION_PLAN_V4.md` §2 is the ordered list.
3. **Phase 8 remainder:** TypeScript and TanStack Query stay deferred on purpose — new screens are
   `.jsx` with JSDoc, because the two source-scanning ADR-048 guards already catch the defects
   generated types were wanted for. Persona *editing*, lead detail with its timeline, bulk actions
   and filters remain. `DELETE /campaigns/{id}` **does** exist (`campaigns.py:1334`); the earlier
   note here that it did not was wrong.
4. ~~**S19.1–S19.7:**~~ All done and in review. S19.1 (resume upload/parse) is PR #185 (merged).
   S19.2a (ADR-069, #186, merged). S19.2c (backfill, **needs-human**, PR #187). S19.3–S19.7
   (**needs-human** for migrations, this PR). **Waiting for human review of PRs #187 and the
   S19.3-S19.7 PR before Phase 10.**
5. **Phase 10:** rehearsal in `SEND_MODE=allowlist`, then the §12 go-live gate.

**Still outstanding for the owner.**
- **Set the Cloudflare build variables** so the dashboard can reach the API that is now live:
  `VITE_API_URL=https://api.arkvane.in`, plus `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`.
  Then redeploy the Cloudflare project. Without `VITE_API_URL` the dashboard asks its own origin
  for `/api/v1`, gets `index.html` with a 200, and shows the `<!DOCTYPE` error.
- **Create the first `members` row** (`docs/DEPLOY.md` §4.1). Access is a database row: a valid
  Supabase token with no membership gets no org and therefore no data, by design. This needs the
  `sub` of your Supabase user, which only you can read from that dashboard.
- **Confirm DKIM is actually signing.** The record is published but DNS cannot show whether
  Google is using it — send one message from the arkvane.in mailbox to a Gmail address and check
  **Show original** for `DKIM: PASS`. If it fails, press **Start authentication** in the
  Workspace admin console. This gates the first real send.
- **`SMTP_EMAIL` must be an `@arkvane.in` address.** SPF, DKIM and DMARC protect the domain in
  the From header, and those records are on `arkvane.in`. If the sending mailbox is still the
  `@athenaedu.in` one used in testing, mail goes out unauthenticated against a domain with no
  matching records, which is worse than no setup at all.
- **Q2 — the postal address in the email footer. Answered 2026-10-11: proceed without it for now,
  the owner will supply one later.** So the footer ships without a postal address and
  the gap is carried in `QUESTIONS.md` Q2 until Phase 10's `COMPLIANCE.md` records it: no postal
  address weakens CAN-SPAM posture for any **US** recipient, and the audience is India-only, which
  is why it is tolerable meanwhile. Revisit before the audience widens.
- **API keys will be rotated by the owner later** (after the `.env` exposure recorded above). Not
  blocking anything; worth doing before go-live.
- Dependabot PR **#4** (React 19 / Vite 8) left open deliberately — a major framework bump.
- **One** `.claude/settings.json` fix in `QUESTIONS.md` **Q-0**: the `curl` deny entry, confirmed
  by test to enforce nothing.
- Open questions for go-live: **Q2** (footer address), **Q5** (Indian holidays), **Q7** (retention
  — defaulting to 12 months in slice 2 unless told otherwise).

**The dashboard is at `https://outreach-automation.sanketyadavdohar123.workers.dev/`**, built by Cloudflare on every merge to `main`. Written down because it was not anywhere in this repository, and a screen nobody can open is the defect ADR-048 is about.

**Live environment notes.** Python 3.12 venv at `.venv`; dependencies from `pyproject.toml` plus
`uv.lock` (`uv sync --all-groups`). Postgres in Compose on **port 5433** (ADR-005), container
`outreach-pg`. Docker Desktop must be running for the 342 integration tests; without it they skip
rather than fail. `gh` is authenticated as `Harishchand83077`; the repo is private. `.env` is
populated and verified with `python -m app.scripts.check_env`, `SEND_MODE=disabled`. IMAP and SMTP
are both verified against the real mailbox.

**Note on local `main`.** Merges are squashed, so local `main` diverges from `origin/main`. Create
new branches from `origin/main`.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| §00 | Bootstrap, tooling, permissions | **Done** |
| §0 | Repo analysis, issue verification, baseline | **Done** |
| 0 | Safety patch + CI + docs | **Done** |
| 1 | Data layer, state machine, job queue, outbox | **Done** — 213 tests |
| 2 | Import, persona, campaigns | **Done** — 318 tests |
| 3 | LLM router, research engine | **Done** - 539 tests |
| 4 | Drafting, grounding, review queue | **Done** - 633 tests |
| 5 | Send engine | **Done** - 757 tests. The first allowlist send gate is now runnable. |
| 6 | Reply engine, follow-ups | **Done** - 952 tests. Poller, classifier, actions, reply drafter, ingest loop, ADR-002 recovery. |
| 6c | Worker process | **Done** - 980 tests. The five asyncio tasks of §4, `python -m app.worker`. |
| 7 | Auth, multi-tenancy | **Done** - 1026 tests. Auth, tenancy, CORS, rate limits, pagination, campaigns, leads, review, imports, suppressions, mailbox, admin. **The legacy `api_server.py` is deleted**, and with it nine issues that described it. |
| 8 | UI completion | **In progress** - dashboard rewired to `/api/v1` with Supabase magic-link login; 12 frontend tests. TypeScript, TanStack Query, campaign editing, lead detail and bulk actions remain (E8, NEW-3). |
| 9 | Ops: Docker, deploy, logs, alerts, backups, privacy | **Done** - 1134 tests. Dockerfile, production Compose, Caddy, `deploy.sh`, `backup.sh`, `docs/DEPLOY.md`, JSON logs with request and job ids, the `alerts` table and webhook, `/ready` wired to the worker heartbeat (ADR-009), and per-lead erasure with an hourly retention sweep. **Deployed and serving at `https://api.arkvane.in`.** Closes C6, D5, D6, E7. |
| 10 | Rehearsal, go-live gate | Not started |

## Issue register

**59 tracked issues**: 51 lettered IDs (A1–A8, B1–B18, C1–C8, D1–D6, E1–E8, F1–F3) plus NEW-1…8.
Every one must end `Done`, `Superseded-by-rewrite` (with a test proving the behaviour) or
`Won't fix` (with a reason). The counts below are computed from `ISSUES.md`, which holds the full
text, the evidence and the test that proves each resolution.

| Status | Count | IDs |
|---|---|---|
| **Superseded-by-rewrite** (each with a test) | 38 | A1-A8, B5, B7-B18, C1, C3, C4, C5, C7, D1-D4, E1-E5, NEW-4, NEW-6, NEW-7 |
| **Done** | 17 | B1, B2, B3, B4, B6, C2, C6, C8, D5, E6, E7, F1, F2, F3, NEW-1, NEW-2, NEW-5 |
| Partly | 1 | NEW-8 (`.xls` rejected and `.csv` accepted; the docstring went with the F1-F3 rewrite) |
| Verified, not yet fixed | 3 | D6, E8, NEW-3 |

**59 of 59 resolved (PR #61 closed the register).** The table above reflects the state before PR #61; D6, E8 and NEW-3 were the last three and are now Done.

**The safety guarantees, and where each one is proved now.** This table was rewritten in Phase 9
because PR #26 deleted the prototype *and* the three test files three of these rows cited —
`test_error_text_never_emailed.py`, `test_reply_never_autosends.py` and `test_upload_security.py`.
The guarantees survived the deletion; the citations did not. A guarantee whose test no longer
exists is a claim, so each row below was traced to a test that is in the suite today, and the one
that had no replacement — C2's — was written in Phase 9 rather than quietly dropped.

| Guarantee | Proved by |
|---|---|
| Nothing reaches SMTP unless one function permits it, and nothing else decides on `SEND_MODE` | `tests/unit/test_send_guard.py` (including the structural test over the whole tree) |
| `SEND_MODE=disabled` is the default and blocks every recipient, allowlisted or not | `test_send_guard.py::test_default_mode_blocks`, `::test_disabled_blocks_every_recipient` |
| An unlisted recipient is refused before a socket opens, and the SMTP server receives nothing | `test_send_guard.py::test_unlisted_recipient_is_blocked_and_nothing_is_received` |
| A blocked or failed send is never recorded as sent | `tests/integration/test_send_loop.py`, `tests/integration/test_send_recovery.py` |
| Placeholder credentials stop startup, and nothing reports itself configured when it is not | `tests/unit/test_settings.py::TestPlaceholderRejection` |
| A stale `DRY_RUN_EMAILS` in the environment stops startup rather than being ignored | `tests/unit/test_settings.py::test_dry_run_emails_in_env_is_rejected` |
| An LLM exception or a rejected draft can never become email content | `tests/unit/test_drafting_generator.py::TestFailureHandling`, `::TestTheClaimCheck` |
| A reply can never trigger a send, and `MEETING_BOOKED` is never inferred from one | `tests/unit/test_reply_rules.py::test_a_hostile_reply_cannot_reach_meeting_booked`, `tests/unit/test_state_machine.py::test_meeting_booked_is_never_reached_from_a_machine_state`, and the structural test that the review router imports nothing that can send |
| An uploaded filename can never reach the filesystem | `tests/integration/test_api_operations.py::test_a_traversing_filename_never_reaches_the_filesystem` (**written in Phase 9** to replace the deleted `test_upload_security.py`) |
| No test reads the developer's `.env`, so a failing assertion cannot print a real key | `tests/conftest.py::hermetic_settings` (autouse) |
| A worker that has died cannot report itself ready | `tests/integration/test_ops.py::TestReady` |

## PR log

| PR | Branch | Issues | Status |
|---|---|---|---|
| — | — | — | none opened yet |

## Implementation history

For detailed decisions, defect descriptions, and phase notes, see the archive:

- [`docs/archive/HISTORY_PHASES_0_9.md`](archive/HISTORY_PHASES_0_9.md) — Phases 0–9: initial build, prototype deletion, first deployment, Phase 8 completion (ADR-001 through ADR-010, PRs up to #61).
- [`docs/archive/HISTORY_V3_PLAN.md`](archive/HISTORY_V3_PLAN.md) — v3 plan Phases 10–17: multi-tenant sign-up, Connect Gmail, MCP connector, browser extension, job-hunt mode, booking webhook, search chain, signals/watchlist, OAuth 2.1 auth server, branding, Setup page (ADR-017 through ADR-062, slices S10–S17).
- [`docs/archive/HISTORY_APPENDIX.md`](archive/HISTORY_APPENDIX.md) — Implementation notes appended after the v3 plan: ADR-011 (research cache key), ADR-012 (template mode), ADR-013 (persona requirements), import undo, reply engine fixes, architecture review (ADR-014/015), dashboard redesign, follow-up threading, Postmaster monitoring (ADR-029), MCP smoke check.
