# Product restructure: from a list of screens to two worlds and an engine room

Status: plan and first implementation (ADR-117). **No feature is removed, renamed in the API, or
moved to a different URL.** Every existing route keeps working, so every bookmark, MCP link and
email deep link still lands where it did. What changes is how the screens are grouped, how they are
reached, and how much has to be read before they can be used.

## 1. What the product does today (inventory)

Taken from the sidebar, `ROUTES` in `App.jsx`, and the screens themselves.

**Outreach (agency selling to founders)**

| Job the person is doing | Screens that serve it today |
|---|---|
| See how things are going, find what needs them | Overview (next best action, needs-you-now, pipeline numbers, activity chart, what works, edit trend, auto-approval) |
| Decide on drafts | Review queue (triage rail, edit, approve, reject, bulk, keyboard) |
| Handle replies | Inbox (folders, thread, reply draft) |
| Know who is in the pipeline | Leads (filters, table), Lead detail (timeline, brief, warm paths, notes), Import (preview, commit, undo) |
| Run campaigns | Campaigns list, Campaign detail (stats, activity, experiment, funnel, persona, attachment, mailbox), New campaign, Sending (pool, deliverability, booking webhook, search keys) |
| Find reasons to write | Signals (watchlist, hiring/funding events), People to look up (saved from the extension) |

**Job hunt (one person looking for a role)**

| Job | Screens |
|---|---|
| Know what is due today | Today |
| Run the hunt | Cockpit (3D galaxy + stage board), Opportunities (board/list, tasks, events, resume workspace), Shortlist (autopilot, threshold, basics) |
| Build the case | Job hunt (postings, facts, resumes and applications, referrals, hiring contacts) |
| Prepare | Interviews (prep pack, mock room, knowledge base, report, voice) |

**Controls**: Setup (what is connected and working), Settings (send mode, schedule, caps, team,
Claude/MCP tokens, extension token, OAuth clients, suppressions), Team/Admin (people, mailboxes),
Operations (worker, alerts, dead jobs, lessons, usage), Platform (operator only).

**Everywhere**: command palette, campaign picker, theme, keyboard shortcuts, send-mode and alert badges.

That is **25 sidebar entries**, 23 distinct screens, in four groups.

## 2. What is wrong (found by using it, not by opinion)

1. **Grouping lies.** Cockpit, Shortlist and "People to look up" sit under *Outreach* but are job-hunt
   or discovery screens. "Campaign" and "Campaigns" are two adjacent entries. Sending is a
   campaign setting but lives apart from Settings. Six controls screens are six sidebar rows.
2. **No sense of flow.** The product is a pipeline (find, research, draft, approve, send, reply,
   meet) but nothing on screen shows a lead moving through it. Stages are scattered across
   Leads, Review, Inbox and Overview.
3. **Too much to read.** Nearly every page opens with a paragraph that explains a rule the person
   has already learned (for example "Nothing is sent without a decision here. Approving makes a
   lead eligible; the send loop re-checks the suppression list..."). It belongs one click away,
   not in the way of every visit.
4. **The person has to remember where things are.** Two different people (agency owner, job
   seeker) see one undifferentiated list that is mostly irrelevant to them at any moment.
5. **Attention is not ambient.** What needs a human (drafts waiting, a critical alert) is known to
   the app but shown only on one sidebar badge and the Overview.

## 3. Principles

- **Two worlds, one engine room.** Outreach and Job hunt are different jobs; the sidebar shows only
  the world you are in. Controls collapse into one place, *System*.
- **Hubs, not pages.** Screens that serve one job share a hub with tabs (Conversations = Inbox +
  Review). The sidebar shows hubs; the tabs show screens. 25 entries become at most 6 visible.
- **Show the flow.** The home screen draws the pipeline as a river whose width is real counts, and
  each stage is a doorway to the screen that works on it.
- **Say less, reveal on demand.** Page explanations clamp to two lines with a "More" control. The
  words are kept (they are the product's honesty), they just stop standing between the person and
  the work.
- **Ambient attention.** The top bar carries live chips for what needs a human, wherever they are.
- **Nothing breaks.** URLs, API, guards and keyboard shortcuts are unchanged. The flat `nav` list
  in `App.jsx` stays the single source of truth for what exists; hubs are a layer over it.

## 4. The new structure

```
[ Outreach | Job hunt ]            <- mode switch (remembered)

OUTREACH                           JOB HUNT
  Home           (Overview)          Today
  Conversations  Inbox · Review      Hunt        Cockpit · Opportunities · Shortlist
  Pipeline       Leads · Import      Profile     (postings, facts, resumes, referrals)
  Campaigns      All · This one ·    Interviews
                 Sending
  Discover       Signals · People

SYSTEM (one entry, gear)           Setup · Operations · Settings · Team · Platform
```

Mode follows the page: opening a Job hunt URL flips the switch, so deep links never show the wrong
sidebar. System is always one click away at the bottom.

## 5. The new flows

- **Morning, outreach**: land on Home. The river shows 12 drafts waiting at "Drafted"; click that
  stage, land in Conversations > Review. Work the queue by keyboard. The top bar chip counts down.
- **A reply arrives**: the top bar chip turns to "3 replies"; one click, Conversations > Inbox.
- **New to the product**: the same Home, with Setup's next step as the first card (unchanged).
- **Job seeker**: switch to Job hunt. Today first; Hunt shows the galaxy and board; Profile is where
  facts and resumes live; Interviews is practice.
- **Admin**: System. One tab strip replaces five sidebar rows.

## 6. Implementation (ADR-117)

1. `hubs.js`: pure data and functions (`MODES`, `HUBS`, `hubFor`, `modeOf`, `visibleTabs`), unit tested
   so every screen id belongs to exactly one hub.
2. Sidebar draws the mode switch, the current mode's hubs, and System; `HubTabs` draws the tab strip
   above any screen that belongs to a multi-screen hub (sliding pill, counts).
3. `PageHeader` clamps its explanation to two lines with More / Less.
4. Home: `FlowRiver` (SVG, animated, real counts, clickable stages) replaces the plain bars.
5. Top bar: attention chips (drafts waiting, critical alerts) that link to the screen that fixes them.
6. Command palette gains "Switch to Outreach / Job hunt" and keeps every existing destination.

## 7. Not in this change, deliberately

- Merging Cockpit and Opportunities into one screen: they overlap, but each has live behaviour
  (drag and drop, galaxy) and merging them is a feature change, not a restructure.
- Rewriting any screen's internals. Hubs wrap screens; they do not replace them.
- Any API, database or sending change.

## 8. Risks and how they are covered

- *A screen becoming unreachable*: `test_dashboard_routes_are_registered` still checks the flat
  `nav`; `hubs.test.js` checks every nav id is in a hub.
- *Muscle memory*: URLs are identical; the command palette lists every old destination.
- *Wrong sidebar on a deep link*: mode is derived from the route, not stored first.
- *Clamped text hiding something critical*: only `PageHeader` explanations clamp. Banners, errors
  and empty states do not.
