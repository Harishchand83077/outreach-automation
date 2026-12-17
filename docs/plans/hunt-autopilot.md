# Hunt autopilot: from a post to an offer (ADR-120)

Owner instruction, 2026-12-17: build an extension that works like Claude in Chrome (scrolls and
refreshes a page such as LinkedIn on its own), feed what it finds through one workflow from a job
post to outreach, interview prep, company research and compensation, and add daily connectors for
funding and hiring. When a connector needs a website sign-up, use Claude in Chrome to open the
site; the owner signs up and the steps are done together.

## The flow

```
LinkedIn feed / search (Hunt mode)  ─┐
Daily connectors (funding, hiring)  ─┼─> job post or signal ─> fit score ─> threshold ─> Matches
Pasted / saved by hand              ─┘                                         │ approve (or auto above a score)
                                                                               v
                         recruiter / founder found ─> draft email + LinkedIn note + warm path (review queue)
                                                                               │ reply / interview booked
                                                                               v
                         Interview prep pack created automatically  (opportunity -> interviewing)
                                                                               │ offer / selected
                                                                               v
                         Company brief + compensation range for this role, level, city and stage
```

Human gates that stay: every email is approved by a person (review queue). A paid lookup runs only
inside the existing daily cap (ADR-088). No automatic send, ever.

## Slices (one PR each)

| Slice | What | Status |
|---|---|---|
| S50 | This plan, ADR-120, rule 4 amended | this PR |
| S51 | Hunt mode in the extension: supervised auto-scroll and refresh of a feed, hiring-post detection, batch ingest | next |
| S52 | Stage triggers: interview booked -> prep pack; offer -> company brief | |
| S53 | Compensation engine: role, level, city, company stage and funding, evidence from postings and pasted data | |
| S54 | Daily connectors: funding and hiring sources, a signal workflow for each | needs sign-ups (owner) |

## Hunt mode, the limits that stay on

It runs only in the owner's own logged-in browser, only on a press, and stops on a press. It reads;
it never clicks Apply, Connect, Message, Like or Follow. It scrolls at human pace with random
pauses, at most 150 items and 4 minutes a run, 3 refresh passes, and a daily item budget. It never
types credentials. It sends only posts that look like hiring posts, text capped at 2,000 characters.
LinkedIn's terms restrict automated access; the account risk is the owner's, accepted on
2026-12-17. Throttling lowers that risk and does not remove it.
