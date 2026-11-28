# Job-hunt product plan: what to fetch, what to keep, what to build (ADR-089)

Written 2026-11-29. Competitor notes come from public pages and comparison articles, many written
by the vendors themselves, so treat the claims as directional, not measured.

## 1. Fetch live, store at fetch time, or fetch offline

The rule: **fetch live only what is free, instant and about to be looked at; store a snapshot of
anything that can disappear or costs something; do slow or recurring work offline and let the screen
read the result.**

| Data | When | Why |
|---|---|---|
| Job posting text | **Snapshot when saved** (extension, paste, feed) | Postings are taken down; scoring and the form fill need the text later. Already stored (`job_posts.body_text`). |
| Fit score and requirements | **Offline, on arrival** (`SCORE_FIT`, ADR-087) | Model call; the screen should read a stored number, never wait. |
| ATS boards, careers pages | **Offline, daily** (existing polls) | Somebody else's server; once a day is polite and enough. |
| Posting freshness | **Offline** (`last_verified_at`) | A dead posting wastes the user's day. |
| Company profile / domain | **Offline + shared cache** (F19) | Public facts; one fetch serves every workspace. |
| Recruiter lookup | **On a press, or the capped automatic pursuit** (ADR-088) | Spends the user's credits. |
| Referral matches, pack | **Live, free** | Reads stored rows; no network. |
| Connections list | **Upload once**, stored | LinkedIn is never fetched. |
| LinkedIn profiles | **Never by the app** | Rule 4. The owner's own Claude in Chrome only (ADR-088). |
| Answers / basics | **Stored, typed once** | The thing that makes forms fill. |
| Dashboard lists | **Client: stale-while-revalidate** | Show last result at once, refresh behind it, update optimistically on a drag. |

What this plan adds: the screen shows stored results instantly and animates changes in, rather
than spinning. Nothing new is fetched in the background beyond ADR-087/088.

## 2. Competitors

| Product | Strengths | Weakness we can exploit |
|---|---|---|
| **Huntr** | Kanban board, map of locations, contacts and interviews, one-click save, metrics. | Autofill is paid; recruiter discovery and referral matching are manual. |
| **Teal** | Tracker plus resume builder; each job carries its resume, contacts, next steps; match score. | Table-first, slower; no autofill; Chrome desktop only. |
| **Simplify** | Autofill across many ATS; copilot. | Tracker is basic. |
| **Careerflow** | LinkedIn-centred tools and resume help. | Weaker autofill and tracking. |
| **Jobright** | Matching and filters, an agent that applies on your behalf. | Autonomous apply is where wrong answers get sent; no recruiter route. |
| **Final Round AI** | Interview copilot, mock interviews. | Interview phase only. |

**Where this product already wins:** answers that never guess (NEEDS_USER), a fit score that cites
the facts behind it, recruiter lookup with a verified-only rule, referral matching from your own
connections, and one place where all of it is joined. **Where it loses today: feel.** Every one
of the products above leads with a visual board; this one led with lists and forms.

## 3. The UI direction

The aim is a cockpit, not a table: one screen where the whole hunt is visible and everything is a
direct manipulation.

1. **Job galaxy**: a 3D scene (three.js, loaded only on this screen) where each job is a glowing
   node sized by fit and coloured by stage, orbiting a core. Drag to rotate, hover for a label,
   click to open. A 2D fallback when WebGL is missing or motion is reduced.
2. **Live pipeline board**: columns from Shortlist to Offer; drag a card to move it (spring
   physics, optimistic, reverts with the server's reason if refused).
3. **Tilt cards**: pointer-tracking 3D tilt with a moving glare; animated radial fit gauge.
4. **Slide-over pack**: click anything to open the pack (fit, people, notes to paste) without
   leaving the board.
5. **Motion language**: springs, animated counters, an aurora backdrop and glass surfaces, all
   behind `prefers-reduced-motion`.

## 4. Phases

1. **This PR:** the Cockpit (galaxy, board, drawer, counters) on the existing endpoints, plus the
   fit score on the opportunities list.
2. Next: restyle Shortlist, Today, Opportunities and the Review queue in the same language; keyboard
   triage (j/k, Enter, a, x); a weekly momentum chart.
3. Later: a map of locations, interview prep per stage, and salary notes, once the data exists.
