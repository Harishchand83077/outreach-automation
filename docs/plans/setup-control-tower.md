# Setup as a control tower (ADR-097)

Source: `docs/Arkvane — Setup UX Rethink, Feature Ideas and Claude Code Prompt.md`. This is the
plan for its slices, written against the code as it is on `main` (2026-11-29).

## The problem, in one line

Setup reads *configured*, never *working*. It says "Done" for a mailbox that has 11 critical
"connection expired" alerts and for a booking step while a `draft_reply` job is dead because the
campaign's booking link is the inbound webhook URL.

## Rules this keeps

Nothing is sent and no credit is spent. Setup stays read-only and calls no provider. Every badge
derives from a stored field; where there is none the step says **unknown**. Plain text only.
No in-app agents (ADR-086). No new dependency. `useLoad('/path')` only, so the two route/field
guard tests keep passing.

## Slices

| # | Slice | Files | Tests | Risk |
|---|---|---|---|---|
| 0 | This plan and ADR-097 | `docs/plans/`, `docs/DECISIONS.md` | none | none |
| 1 | **Truth model**: `GET /setup/health` plus step states `verified / configured / attention / unknown / off` in `setupSteps.js` | `app/api/routers/setup.py`, `app/services/setup_health.py`, `app/api/app.py`, `frontend/src/setupSteps.js` | pure derivation tests, org-scoping test, a source test that the endpoint imports no provider client and no SMTP | Low: additive, reads stored rows |
| 2 | **Constellation Setup**: SVG core and satellites, unlock lens, goal switch, drawer, plain list view, mission log, palette actions | `Setup.jsx`, `Constellation.jsx`, `setup.css` content in `depth.css`, `App.jsx` palette commands | steps tests, SSR smoke test in `Screens.test.jsx`, reduced-motion and list-view tests | Medium: the biggest screen change |
| 3 | **"When would this send?"** simulator | `app/api/routers/setup.py` (read), `frontend/src/SendSimulator.jsx` | uses the real `domain/scheduling`, no enqueue, respects the cap | Low: pure read |
| 4 | **Alerts that close themselves** | migration `alerts.resolved_at/resolved_reason`, `app/services/alerts.py`, Operations, header | auto-resolve by kind, grouping | **needs-human**: changes stored data; not merged without the owner |

Stretch (only on request): Review evidence lens, Overview next-best-action, quota fuel gauges.

## What `/setup/health` reads (Slice 1)

Per step: `configured` (existing stored config), `verified_at` (last success: worker heartbeat,
last successful send or poll), and `problems[]` (open alerts of the relevant kind; dead jobs by
reason; campaign booking links run through `domain.booking.why_it_books_nothing`, the same check
the worker uses). Deploy drift stays a frontend comparison of `/version` and the page build. DNS
(SPF/DKIM/DMARC) is **not** read here: `/admin/sender-requirements` makes DNS lookups, so Setup
shows it as `unknown` until the owner presses it. Anything with no field returns `unknown`
and is listed as a follow-up in the slice's PR.

## Decisions I am making where the spec left room

- Setup keeps the plain list as the default view (the spec asks for it for keyboard and screen
  readers); the constellation is the richer view beside it.
- Goal (Outreach / Job switch / Both) lives in `localStorage` inside try/catch: no migration.
- Slices 0-3 are additive and safe to merge; Slice 4 waits for the owner.
