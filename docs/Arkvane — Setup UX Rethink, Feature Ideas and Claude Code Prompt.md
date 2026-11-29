# Arkvane — Setup UX Rethink, Feature Ideas and Claude Code Prompt

Nov 29, 2026 · @Harish Chand

## Summary

**/setup is the one core screen that did not get the visual upgrade, but its bigger problem is trust, not looks.** I walked through the live app (build `eaab571`, rechecked after your latest changes) and read the code. Cockpit, Review, Inbox, Overview, Shortlist and Opportunities already have a 3D job galaxy, spring-drag lanes, gauges and a depth layer. Setup is still a seven-row checklist where every "Open" sends you to another screen.

- **It says Done when it cannot know.** Setup shows "Connect a sending account: Done" while Operations holds 11 critical "Gmail connection has expired" alerts (latest 26 Nov) and 50 unacknowledged alerts in all. A dead `draft_reply` job is failing because the booking link is the inbound webhook, yet Setup shows the booking step Done. Setup reads *configured*, never *working*.
- **It forgets the job hunt.** No step for uploading a resume, importing LinkedIn connections, watching a job board, setting the fit threshold, application basics or the browser extension, though that is what this workspace is mostly used for.
- **It goes dead.** Once everything is ticked, the page has nothing left to say, even though the things that break (expiring Gmail grant, stalled worker, build drift) are exactly what it should keep watching.
- **Direction:** turn Setup into a live control tower. A constellation of connections that light up, a "prove it" check on each, an explanation of what each one unlocks, and a "when would this send?" simulator. Same visual language as the Cockpit, no new dependencies.
- **Beyond Setup:** fixes for alert hygiene, a go-live gate, quota gauges, sentence-level evidence in Review, a next-best-action stack on Overview, and automatic tasks. All ranked below, with a Claude Code prompt at the end that builds them in small, reviewable slices.

## What /setup does today, and what I saw around it

Setup is a card with a progress bar ("2 of 2 required steps done") and two groups of rows: two required (sending account, send mode) and five optional (hiring-contact provider, own search key, booking tool, own facts, own Claude). Each row has a title, a status pill, a sentence of why, and an "Open" button that navigates to the screen that owns the control. `setupSteps.js` decides the state with a pure function (done, todo, attention, unknown) and `Setup.jsx` only draws it. That separation is good and stays.

**Friction found, with where I saw it.**

| Where | What I saw | Why it matters |
| --- | --- | --- |
| Setup, every row | Done means "a field is set", not "it works". There is no last-checked time and no test | Two cases already contradict it (next rows) |
| Setup vs Operations | Sending account shows Done; Operations lists 11 critical Gmail-expired alerts (latest 26 Nov) and "Alerts 50 new", some from 23 Oct (stalled `imap_loop`) | Old alerts are never closed when the cause clears, so the real signal is buried and Setup cannot use it |
| Setup vs Operations | Booking step Done; a `draft_reply` job is dead after 5 attempts: the campaign's booking link is the inbound webhook URL | The step checks the webhook secret, not whether the campaign can draft |
| Setup, step list | No resume upload, LinkedIn connections import, watched boards, fit threshold, application basics, deliverability (SPF, DKIM, DMARC) or extension install | Those live on Job hunt, Shortlist and Sending; nobody is told they are missing |
| Setup, all done | Nothing changes after the last tick | The page is dead when it could be the place that watches for breakage |
| Setup, "Open" buttons | Every action leaves the page, then you must find your way back | A setup flow should keep you in one place |
| Every screen | A yellow banner: server `a499129` older than page `eaab571` | It is a real fault (a screen can ask for something the server does not serve) but it is a banner, not a tracked step |
| Shortlist | Was cramped (threshold row, single-column form); rebuilt as an autopilot panel with a gauge, slider and switches (ADR-095) | Fixed. Setup is now the odd one out |
| Job hunt | Tabs are now a sliding segmented control; still one long page, 16 postings each with four text buttons | Dense; the Cockpit already shows these better |
| Operations | Alerts, dead jobs and model usage are plain text lists | Same information would read faster as gauges and a timeline |

**What is already good** and should be reused, not replaced: the Cockpit's three.js galaxy and spring-drag lanes (ADR-089), the radial `FitGauge`, the depth layer (ADR-090), the Review triage view that deliberately has no swipe-to-approve (ADR-091), sparklines from real data only (ADR-094), reduced-motion support, and the rule that nothing on Setup calls a provider.

## UI direction: a control tower that is alive

The goal is not more boxes and colour; it is for the screen to **show cause and effect**: what is connected, what it unlocks, whether it really works, and what would happen if you pressed send now. Everything below is built from what the repo already ships (React 19, framer-motion, three.js, the depth layer), so no new dependency is needed.

**Concepts for Setup**, in the order I would build them:

| # | Concept | What you see and do | Why it earns its place | Built with |
| --- | --- | --- | --- | --- |
| 1 | **Constellation** | The Arkvane core in the middle with a satellite per connection. Lit and linked = verified; amber pulse = needs attention; dashed and dim = not set up. The core's ring fills with readiness. Click a satellite to open it. | Shows how things depend on each other, which a list cannot. Same visual language as the Cockpit galaxy | SVG plus framer-motion (3D is not needed here); stage tokens from `cockpit.css` |
| 2 | **Unlock lens** | Hover or focus a satellite and the screens it powers glow in the sidebar, with a line such as "Search key: research, Shortlist" | Answers "why should I do this?" at a glance | A static map in code; a data attribute on nav items |
| 3 | **Prove-it drawer** | A slide-over per step: last verified time, the one fix, and a press-only "Check now". The result animates as a packet along the link: green arrives, red breaks and says why | Done becomes evidence. Reuses the existing `Drawer` | Press-only checks; free metadata endpoints only, never credits |
| 4 | **Truth states** | Not set up, configured, verified (with a time), healthy. A state can regress: a Gmail grant expiring tomorrow shows a counting-down amber ring | Fixes the Done-while-broken contradictions found above | Extend the pure `setupSteps.js` and keep its tests |
| 5 | **"When would this send?"** | A week ribbon (the Mon to Fri 10:00 to 17:30 IST window shaded) with a draggable "now". Below it, the gates as doors that open and close live: approved, suppression list, window, daily cap (n of 100), mailbox, send mode. Output: "Approved now: sends Mon 10:14 IST" | Explains the most confusing thing in the product, why nothing sent yet, by letting you play with it | One server read that calls the existing `domain/scheduling`; the JS only draws |
| 6 | **Goal switch** | Outreach, Job hunt or Both. The constellation re-forms with a spring move and shows only the relevant nodes | Setup stops being one size for two products | Layout animation; choice kept in `localStorage` (no migration) |
| 7 | **Mission log** | A quiet live strip: worker heartbeat, last verification, an alert opened or cleared | The page stays alive after everything is green | Poll every 30 s from existing reads |
| 8 | **Command palette actions** | "Run all checks", "Go to the next problem" in the existing Cmd or Ctrl+K | Keyboard-first, consistent with Review and Leads | Extend `CommandPalette` commands |

**Concept for the constellation** (illustrative states, not your live data):

&#91;embedded content: concept · setup constellation, 10 nodes\]

**The same language elsewhere**, each one a small, separate piece:

| Screen | Upgrade | Why |
| --- | --- | --- |
| Operations | Fuel gauges for each free-tier model and provider quota, with a time-to-empty at the current pace; alerts grouped and cleared when the cause clears | "The free tiers are the real ceiling" is in the app's own text, yet the numbers are a text list |
| Review | **Evidence lens:** focus a sentence and a popover shows the proof point or cited source behind it. Approval stays an explicit press | Turns the claim check, the repo's best idea, into something you can see. ADR-091's no-swipe rule is kept |
| Overview | **Next best action stack:** one card at a time, merging drafts to review, replies, due tasks and expiring connections, with J and K | One place to start the day, instead of four counters |
| Cockpit | Fly the camera to a node on select; a ring on jobs at companies where you know someone (from the referrals data) | Uses data you already hold |
| Leads | **Story replay:** scrub a lead's append-only events as a timeline | Explains the state machine with real history |

**Rules for all motion:** one motion idea per screen, spring physics from framer-motion, everything switched off under `prefers-reduced-motion`, a list view for every drawn view (screen readers, small phones), no animation on a control that can send, and colour never the only carrier of meaning.

## Flow and feature review

The flow (find a company or job, research, draft, review, send, handle the reply, book, record the outcome) is complete in code. What is missing is the **seams**: places where something breaks or waits and nobody is told. Fixing seams comes first, then automating repeated work, then new features.

**A. Seams found in the live app**

| Seam | Evidence | Fix |
| --- | --- | --- |
| Connection health is invisible | 11 critical "Gmail connection has expired" alerts; Setup shows Done | A verification layer: each step carries configured, verified-at and a problem list; Setup and the header show the worst problem |
| Alerts never close | "Alerts 50 new", including stalled-worker alerts from 23 to 25 Oct. The `alerts` table has `acked_at` only | Auto-resolve when the condition clears (grant renewed, task cycling again); group by kind; show a critical count in the header |
| A campaign cannot draft and nobody sees why | A `draft_reply` job is dead after 5 attempts: the booking link is the inbound webhook URL | A campaign-readiness check that runs the same validation the worker runs, shown on Setup with a link to the exact field; translate the dead-job error into the plain fix |
| Deploy drift is only a banner | Server `a499129` behind page `eaab571` on every screen | Make it a Setup step with the fix named (the VM's `deploy.sh`); keep the banner |
| Signals with nobody to write to | "17 with nobody to write to"; each lookup spends a provider credit | A "spend plan": pick the top N by fit, show credits left and cost, one press. The bounded auto-lookup (5 a day, off by default) stays as is |
| Triage is by buttons | Job hunt lists 16 postings with four text buttons each | A keyboard triage lane like Review (score, shortlist, dismiss), with the Cockpit as the visual home |

**B. Automations** (each ends at a human decision, as the repo requires)

| Automation | Trigger and result | Human gate |
| --- | --- | --- |
| Follow-up tasks | A posting marked applied creates a follow-up task (the `applications.follow_up_due` field exists); shows on Today | You can edit or delete the task |
| Reply to task | A reply classified interested creates a "respond within one working day" task with the existing meeting brief attached | Nothing is sent |
| Interview prep proposal | A booking event or an opportunity moved to interviewing proposes an interview and a prep pack (see the Interview Room plan) | You confirm before any research or voice cost |
| Tailored resume proposal | When a posting clears the fit threshold and your facts cover it, propose a tailored resume version | Proposals only; you approve; versions stay immutable |
| Referral radar | A shortlisted job at a company where your imported connections include someone gets a ring in the Cockpit and a drafted note | You send the note yourself, as ADR-084 requires |
| Needs-you digest | A daily summary (drafts waiting, replies, tasks due, grants expiring) pushed through the existing alerts webhook (Slack, Telegram) or web push | Not email: only the send loop may touch SMTP (hard rule 1) |
| Quota-aware jobs | When a free-tier model nears its daily limit, delay low-priority jobs and show a time-to-empty | None needed; the order is visible |
| Calendar feed | Interviews, follow-ups and tasks as a read-only `.ics` feed behind a token | None; read-only |

**C. New features worth considering**

| Feature | What it is | Why |
| --- | --- | --- |
| Go-live gate | `docs/GO_LIVE.md` as a live checklist: SPF, DKIM and DMARC (the sender-requirements read already exists), warm-up stage, allowlist rehearsal done, unsubscribe works, bounce threshold | The badge reads LIVE: real email, so the proof should be visible, not documented |
| Rehearsal mode | A sandbox lead that walks the whole pipeline in allowlist mode and shows each stage | Makes the first real send boring |
| Interview Room | The voice interview prep from the previous plan | Highest value for the job-switch goal, highest effort |
| Outcome insights | Which resume version, persona or subject line got replies, always with sample sizes | `lead_outcomes` and `experiments` exist; the views do not |
| Weekly review | One page: what moved, what stalled, what to do next week | Closes the loop for a solo user |

## What to build first

&#91;embedded content: impact vs effort · 16 items in 4 zones\]

The top-left zone is the whole case for starting with Slice 1 and 2 below: it is cheap, it fixes things you can already see broken in the live app, and the bigger builds (Constellation Setup, Interview Room) then sit on a Setup page that tells the truth. The Interview Room is the biggest value for the job-switch goal but also the biggest effort, so it follows once the spike questions in its own plan are answered.

## Guardrails this must respect

These come from the repo's `CLAUDE.md` and the ADRs I read. The prompt below repeats them so Claude Code cannot drift.

| Rule | What it means for this work |
| --- | --- |
| Nothing is sent | Verification and the "when would this send?" simulator only read config and compute. Only `SendLoop` calls SMTP, and `SEND_MODE` stays as it is |
| No spend | A verification run must not call a paid provider. Anything that costs credits (contact lookup, model calls) is a button you press, with the cost shown first |
| Setup stays read-only | The principle already in `Setup.jsx`: it calls no provider. The new health endpoint reads stored state and recent task and alert rows only |
| No invented facts | Every badge is derived from a real field. If a field does not exist, the step shows "unknown", never a guess |
| Plain text only | The frontend renders text, never HTML from a model or a provider (alert messages included) |
| Real routes and fields | The guard tests `test_dashboard_calls_real_routes` and `test_dashboard_reads_real_fields` must pass: call routes through `useLoad('/path')` and read fields the API returns |
| No in-app agents (ADR-086) | The Cockpit and Setup are views and proposals; the user's own Claude does any reasoning through the MCP tools |
| Reduced motion and a list view | Every animation has a `prefers-reduced-motion` path; the constellation has a plain list fallback for keyboard and screen-reader use |
| No new dependency | `three` and `framer-motion` are already there. Use them; add nothing |
| Process | Tests first, one PR per slice, Conventional Commits, update `docs/PROGRESS.md` and `docs/DECISIONS.md` (next is ADR-097). Owner is sole author: no `Co-Authored-By`, no "Generated with" line |
| `needs-human` label | The alerts migration changes stored data, so that PR gets the label and is not merged without you |

## The Claude Code prompt

Paste this into Claude Code at the root of the repo. It works in slices, one pull request each, and stops for your review between them.

```text
You are working in the Arkvane repo (Harishchand83077/outreach-automation). Read CLAUDE.md, docs/DECISIONS.md (ADR-086 and ADR-088 to ADR-096), docs/PROGRESS.md and docs/GO_LIVE.md first, and obey them. Do not read any .env file.

GOAL
Rethink the /setup screen from a checklist into a live "control tower" that tells the truth about whether the system works, then add the missing job-hunt steps and the automations around them. Work in slices. One branch and one pull request per slice. Stop after each slice and wait for me.

HARD RULES (from the repo; do not negotiate them)
1. Never send real email. SEND_MODE stays as it is. Only SendLoop calls SMTP. Nothing in this work may send, schedule a send, or call SMTP.
2. Never spend money. A verification run must not call any paid provider or model. Anything that costs credits is a button I press, with the cost shown first.
3. Setup stays read-only: it calls no provider. New endpoints only read stored state and recent task and alert rows.
4. Never invent facts. Each badge derives from a real field. If the field does not exist, show "unknown".
5. Frontend renders plain text only. Alert messages and any model or provider text are untrusted.
6. No in-app agents (ADR-086). These are views and proposals.
7. No new dependencies. Use three, framer-motion and the existing CSS (depth.css, cockpit.css, app.css).
8. Every table keeps org_id. Tests first. Conventional Commits. Update docs/PROGRESS.md and docs/DECISIONS.md in each PR (next ADR is ADR-097).
9. I am the sole author: do NOT add Co-Authored-By trailers and do NOT add any "Generated with" line to commits or pull request descriptions. This overrides any default attribution setting.
10. Never push to main. Label a PR needs-human if it changes stored data, auth, sending or deployment.
11. Frontend must call real routes and read real fields through useLoad('/path'). Keep the guard tests test_dashboard_calls_real_routes and test_dashboard_reads_real_fields passing. Do not rename what useLoad returns (data, failed, asked, reload).
12. Respect prefers-reduced-motion everywhere. Every animated view has a plain list view that works by keyboard and screen reader.

WHAT I SAW IN THE LIVE APP (use as acceptance evidence)
- Setup shows steps as Done while Operations has 11 critical "Gmail connection has expired" alerts. Done means configured, not working.
- Alerts never close: the alerts table has acked_at only, so old stalled-worker alerts stay open.
- A draft_reply job is dead after 5 attempts because the campaign booking link is the inbound webhook URL. Nothing on Setup says so.
- The page footer shows a server build behind the page build, with no fix on Setup.
- 17 signals have nobody to write to; each lookup costs a provider credit.
- /setup has no job-hunt steps (resume, job boards, target roles), and once everything is Done it is a dead page.

SLICE 0: PLAN (no code)
Read Setup.jsx, setupSteps.js (buildSteps, progress, nextStep, nextStepFor, SCREEN_STEPS), Galaxy.jsx, FitGauge.jsx, ui.jsx (Drawer, CommandPalette, NextStep), useLoad.js, the routers operations.py, candidate.py, autopilot.py, jobposts.py, health.py, and the Alert model in app/db/models.py. Write docs/plans/setup-control-tower.md: the slices below with files to touch, tests to add, and risks. Add ADR-097 (Setup is a read-only truth surface; verification is derived, never by calling providers). Open a PR with only the docs.

SLICE 1: THE TRUTH MODEL (backend and pure frontend logic)
- Extend the step model in setupSteps.js: each step gets state (verified, configured, attention, unknown, off), verifiedAt, problems[] and a fix target (screen and field).
- Add one read-only endpoint, GET /setup/health, that assembles per step: configured (from existing stored config), last success time (last successful task or send-loop heartbeat), and open problems (open alerts of the relevant kind, dead jobs by reason). It reads stored rows only. Mailbox: configured vs the open "connection expired" alert. Booking: validate booking_url the same way the worker does and flag the case where it equals the inbound webhook URL. Search key: configured only, never called. Deploy: server build vs page build.
- Keep the 7 existing reads working; the new endpoint is additive. If any field you need does not exist, return unknown and list it in the PR as a follow-up.
- Tests first: pure unit tests for state derivation (every state, plus unknown), API tests for the endpoint (org scoped, no provider call, no SMTP), and a test that fails if the endpoint imports a provider client.

SLICE 2: CONSTELLATION SETUP (frontend)
Build the new Setup experience as a control tower in the same visual language as the Galaxy cockpit and FitGauge, and reuse what the latest changes added: the Shortlist autopilot panel and switches (ADR-095), the Opportunities lanes and cards (ADR-096), the .segmented control with its sliding pill (Job hunt tabs) and the responsive .form-grid. Use SVG and framer-motion; use three only if it clearly pays.
- A central core ("Arkvane") with one satellite per step, connected by lines. Satellite state: verified (steady glow), attention (slow pulse and the problem text), configured but unverified (outlined), not set up (dim, dashed link), unknown. The core ring shows verified steps over total.
- An "unlock lens": a switch that shows what each missing step blocks (for example: no sending account blocks sending; no booking link blocks the reply workflow). Dimmed features light up as steps verify.
- Hover or focus a satellite: a drawer (the existing Drawer) with state, last verified time, the exact problem, and one button that goes to the exact field. No navigation away for read-only checks.
- A goal switch at the top, built with the existing .segmented control: Outreach, Job switch, Both. Step set changes accordingly. Add job-hunt steps: resume uploaded, target roles and locations set, job boards enabled, deliverability (SPF, DKIM, DMARC, read from the existing sender-requirements read; unknown if not available), your Claude connected (MCP token used recently).
- When all steps verify, the page becomes a mission log: the last verified times, the last 7 days of what ran, and the next best action. It must not be a dead page.
- A plain list view as the default for keyboard and screen readers, toggle persisted in localStorage inside try/catch. Reduced motion shows static states.
- Command palette actions: "Verify setup", "Go to next unfinished step".
- Tests: setupSteps tests for new steps, a Setup render smoke test (add to Screens.test.jsx), reduced-motion test, list-view test. Run the whole frontend suite and both guard tests.

SLICE 3: "WHEN WOULD THIS SEND?" SIMULATOR
A read-only panel that takes the current sending config (window, caps, warm-up stage, SEND_MODE) and shows the next 7 days of send slots using the existing domain/scheduling code. It must not enqueue anything or touch SMTP. Show the mode as it is (allowlist or live) in plain words. Tests: it uses the real scheduling module, produces no side effects, and respects the cap.

SLICE 4: ALERTS THAT CLOSE THEMSELVES (needs-human)
- Additive migration: alerts.resolved_at (nullable) and alerts.resolved_reason. Backfill nothing.
- When a condition clears (a mailbox grant renewed, a task cycling again), mark the matching alerts resolved by kind. Group by kind in Operations and show a critical count in the header.
- Label the PR needs-human. Include a rollback note. Do not run the migration against production.

STRETCH (only after I ask)
- Review screen: an evidence lens that highlights, per draft, which facts back each claim.
- Overview: one next-best-action card.
- Fuel gauges: model and provider quota with time-to-empty, from real usage rows only.

FOR EACH SLICE
1. Write failing tests, then the code. 2. Run the backend and frontend suites and the guard tests. 3. Open the app locally and check the screen in light and dark, at phone width, with reduced motion on. 4. Update docs/PROGRESS.md and docs/DECISIONS.md. 5. Open the PR with a short description: what changed, how to check it, what I must decide. No attribution trailers or footers. 6. Stop and wait for me.

If a rule above conflicts with a step, the rule wins; stop and tell me. If a field or route you expect does not exist, say so instead of guessing.
```

If you want the exact words in a file, the same prompt is attached to this chat as a Markdown file.
