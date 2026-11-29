# Arkvane — Interview Prep Voice Agent: Plan

Nov 29, 2026 · @Harish Chand

## Summary

Build an **Interview Room** inside Arkvane: when an interview is booked or applied for, the app assembles a cited context pack (you, the company, the role, the interviewer) and a voice interviewer runs a realistic mock from it, then scores you against a rubric using quotes from your own transcript. It is phase H ("Interview War Room") of the v4 plan, which reserved the tables but built none of them. As of commit `b2c276b` (2026-11-29) no interview table or code exists.

**Recommended order: build the brain in text first, add voice second.** The follow-up logic, the research pack and the scorer are the hard and valuable parts. They can be built and tested in text on the free-first chain, and the voice layer is then a thin client on top.

- **Fits the repo's own rule** ("a model proposes, deterministic code verifies, a person approves"): every pack line cites a source, and every feedback score cites a quote that code checks is in the transcript.
- **Differs from the products reviewed:** they tailor to a job description and a resume at best. Arkvane already holds your confirmed facts, the exact resume version you sent, the company research and the application history, so the interviewer can probe *your* claims.
- **Three things need your decision before code:** voice costs money (hard rule 5), the free Gemini tier conflicts with the repo's PII rule, and a voice interviewer needs an ADR because ADR-086 said "no in-app agents". All three are in Open questions.
- **Rough size:** six steps (a spike plus five phases), about 7 to 10 weeks of part-time work, with a working text mock after phase 3 and voice after phase 4.

## What the repo already gives us

Most of the raw material exists; what is missing is the interview itself (a date, a round, an interviewer) and anything that can talk. This is read from the latest `main` (`b2c276b`, 2026-11-29).

| Need | What exists today | Gap |
| --- | --- | --- |
| Where an interview comes from | `applications` and `opportunities` (status `interviewing` already in the state machine); `booking_events` with `scheduled_at` and `lead_id`; `Stage.INTERVIEW` for job-hunt outcomes | No interview record: no round, date, type or interviewer |
| Company knowledge | `company_profiles`, `domain_research`, `research` (hooks with source URLs, 90-day cache, perishable hooks dropped after 30 days), `job_posts.body_text`, the signals graph (`entities`, `edges`) | Nothing shaped for interview questions |
| Knowledge about you | `profile_facts` (only confirmed facts are claimable), `answer_bank`, `resume_versions` (the exact version sent per application), fit score of job requirements against facts | The facts are not yet used to question you |
| Web research | Search chain (Tavily, Brave, Serper) with budget and cache; polite fetcher; hook verification against fetched text | Built for companies, not for a named person |
| Cited summaries | `brief/build.py` refuses any line with no source URL or message id | Same device needed for the interview pack |
| LLM routing | `LLMRouter` with fast and primary tiers, per-entry caps, `llm_usage`, and `allow_pii` routing | Text only. No audio route, and the task list has no prep tasks |
| Background work | `jobs` queue claimed with `FOR UPDATE SKIP LOCKED`, worker with five asyncio tasks | Needs job kinds for the pack and for scoring |
| UI | Opportunities board with an `interviewing` column; v4 reserved a `/prep` route | `/prep` not built |
| Your own Claude over MCP | 19 tools including `get_meeting_brief`, `get_profile_facts`, `get_application_pack`; no tool can send or approve | No interview tools |

**Rules that bind this feature**, taken from `CLAUDE.md` and the ADRs:

- Hard rule 4: the app never fetches LinkedIn. The one exception (ADR-088) is your own supervised Claude in Chrome. So interviewer research cannot scrape LinkedIn from the server.
- Hard rule 5: never spend money or create paid resources without asking. A voice model is a paid resource.
- Hard rule 6: never invent facts about the sender. The interviewer may *test* your claims; the feedback may not write you better experience than you have.
- Hard rule 7: model output is untrusted data. The scorer's quotes must be checked against the transcript by code.
- ADR-086: no in-app agents, retrieval for the user's own Claude. A voice interviewer needs a narrow, documented exception.
- Privacy: providers marked `allow_pii=false` get public text only. Resume facts and your voice are PII by this repo's own definition.

## What the best products do

The tools reviewed tailor to a job description and a resume at best, and none of the pages describes researching the named interviewer. That is the gap Arkvane can fill, because it already holds the verified facts and the application history. Both comparison pages below are published by vendors that sell interview tools, so treat their claims as indicative, not tested.

| Product | What it does | Copy this | Skip this |
| --- | --- | --- | --- |
| [Colloqa](https://www.colloqa.ai/ai-mock-interview-tools) | Spoken interview built from the job posting, with follow-ups; up to 45 min of voice; 12 languages | A skill profile on eight axes plus short drills for weak spots | Nothing; the closest match to this plan |
| [Huru](https://www.colloqa.ai/ai-mock-interview-tools) | Live AI conversation of 5 to 20 min, or one question at a time from a bank of 50,000+ | A 0 to 100 score per answer on relevance, structure and confidence, with a stronger sample answer | Sample answers that invent experience; ours must use only confirmed facts |
| [Yoodli](https://www.colloqa.ai/ai-mock-interview-tools) | Delivery coach: pace, filler words, pauses | Delivery metrics computed from the transcript, not guessed by a model | General roleplay with no role or company context |
| [Final Round AI](https://mocky.pro/en/blog/ai-mock-interview-tools-compared) | Tailors practice to role, company and resume; its main product is a live copilot that feeds answers during a real interview | Role, company and resume tailoring | The live copilot. Employers commonly prohibit live assistance in a real interview, and it contradicts this repo's honesty rules |
| [interviewing.io](https://mocky.pro/en/blog/ai-mock-interview-tools-compared) | Human engineers from large tech companies; from US$179 a session, US$225 to 300+ for company-specific | The idea that the interviewer's own style matters | Human sessions are too costly for repeat practice |
| [Pramp / Exponent](https://mocky.pro/en/blog/ai-mock-interview-tools-compared) | Peer mocks over video; 5 free a month | Pairing with a human for the final rehearsal | Peers are inconsistent as interviewers |
| [Google Interview Warmup](https://mocky.pro/en/blog/ai-mock-interview-tools-compared) | Free spoken practice on six career tracks; counts your most-used words | Low-friction "answer out loud" start | Retired in April 2026 per that page, and it did not judge answer quality |

**What this means for the design.**

1. Questions must come from a reasoned plan (role playbook, job description, your claims), not a random bank.
2. Scores must be evidence-first: a number only counts if a quote and a timestamp support it.
3. Delivery numbers (pace, fillers, pauses, answer length) come from code, and judgment numbers come from the model, and the report keeps them apart.
4. A real-time feel needs speech-to-speech latency, or a cascaded stack that is tuned hard (see the voice section).

## User flows

An interview can enter from Arkvane's own data or by hand, and both doors lead to the same pack, session and report.

&#91;embedded content: user flow · 2 entry doors, 1 loop\]

The loop at the bottom is the point: each report feeds the next session's drills.

**What you do at each step.**

1. **Door A, from the app.** A booked meeting, an opportunity moved to *interviewing*, or (later) an invite found in the inbox creates a proposed interview. Company, role, job post, and the resume version you sent are already filled in. You add the date, round and interviewer.
2. **Door B, by hand.** You enter company, role, round, date, interviewer name and anything you want to paste (their profile text, a post, notes from the recruiter). Arkvane researches what it can and says plainly what is thin.
3. **Review the pack.** You read the cited summary of you, the company, the role and the interviewer, confirm the right person, delete anything wrong, and add what you know that it does not.
4. **Preview the plan.** You see the 30 or 45 minute plan, pick persona and pressure, and see the estimated cost.
5. **Run the session.** Voice or text, with pause, hint, redo and end.
6. **Read the report and drill.** Scorecard, claim check, fixes, practice set. Run again with a different persona or round.
7. **Final warm-up.** A day before and on the morning, a 15-minute warm-up on your two weakest competencies, scheduled as tasks on the opportunity.

## Research pipeline

Research is a **fixed pipeline run as background jobs**, not an agent that browses on its own. That is what ADR-086 already chose for company research, and it keeps cost, safety and tests predictable. Every item it keeps has a source URL and a date, and anything that cannot be traced is dropped, as `brief/build.py` already does.

**Four research targets.**

| Target | What we want | Where it comes from | Confidence rule |
| --- | --- | --- | --- |
| You | Claims the interviewer can probe, and gaps against the job | Confirmed `profile_facts`, the resume version sent, fit score against the job's requirements | Confirmed facts only |
| Company | Product, stage, recent news, tech stack, hiring focus, engineering culture | Existing `company_profiles` and `research` hooks, `job_posts`, signals; plus new search for engineering blog, funding and news | A hook must be found in fetched text, as today |
| Role | Round types, competencies, typical questions, red-flag answers | **Role playbooks written in code** and versioned (below); the job description's requirements | Playbook is ours; job description is cited |
| Interviewer | Seniority, domain, what they write or talk about, likely probe areas | See the source table | Two matching identifiers or it is marked unconfirmed |

**Interviewer sources, in the order to build them.**

| Source | What it gives | How | Risk |
| --- | --- | --- | --- |
| You paste it | Name, title, profile text, recent posts you copy in | A form; the profile URL is stored, never fetched (hard rule 4) | None; best quality |
| Their own public pages | Personal site, blog posts, talks, podcasts, papers, public GitHub | Existing search chain, then the polite fetcher, then claim verification | Low; check robots and keep the existing per-host politeness |
| Their company's pages | Authored engineering posts, team page, job posts they are hiring for | Same | Low |
| LinkedIn posts | What they post about | Only through your supervised Claude in Chrome (ADR-088, risk already accepted by you), or by pasting | High; server never touches it |
| Anything else (social feeds, forums) | Topics they engage with | Off by default; add per site only after its terms are read | Unreviewed |

**Interview-experience data (what candidates reported for this company and role).**

- Treat each report as an unverified claim from a stranger. Store a paraphrased question, source link, date and role, and count independent reports: one report is "single report", three or more is "recurring".
- **I could not open Glassdoor's terms of use** (the page failed to load for me), so this plan does not assume Glassdoor can be fetched. Default is you paste what you read there, or the search result links to it. Same for AmbitionBox, which matters for Indian roles: its terms were not checked either.
- Before any site gets its own fetcher, someone reads its terms and robots.txt and records the answer in an ADR. Scraper services that sell Glassdoor data exist, but using them does not change what the site's terms allow.

**Rules for anything about a named person.**

- Professional footprint only. Never health, family, religion, politics, age, ethnicity, immigration or any other sensitive attribute, even if found.
- Style cues ("asks about trade-offs early", "posts about evaluation") are shown as **inference with a confidence label**, never as fact, and the interviewer persona uses them lightly.
- Name collisions are common. If the company and title do not match what you supplied, show candidates and ask you to pick; do not guess.
- The interviewer card is deletable in one click, is kept only for you, and the voice never imitates a real person's voice or claims to be them.

**Pipeline steps** (one job each, so a failure in one leaves the rest):

1. Assemble you: confirmed facts, resume version, fit gaps.
2. Refresh company: reuse the 90-day research cache; search only what is missing.
3. Parse the job: requirements, seniority, stack, mapped to playbook competencies.
4. Build the interviewer card from pasted text and public pages, with disambiguation.
5. Collect reported experiences for the company and role, with counts.
6. Compose the context pack; reject any line with no source; list gaps honestly.

## Interview context pack

Everything the interviewer needs is compiled into **one structured, cited object** per interview, called the context pack. The voice model never searches or remembers on its own; it is handed the pack and a plan built from it. This also makes sessions reproducible: the same pack gives the same plan.

| Section | Holds | Source | Used for |
| --- | --- | --- | --- |
| `candidate` | Confirmed facts, resume version sent, fit gaps against the job | `profile_facts`, `resume_versions`, fit score | Project deep-dives and gap probes |
| `company` | Product, stage, news, tech stack, hiring focus; each line cited | `research`, `company_profiles`, search | Motivation questions; the interviewer's own context |
| `role` | Round type, seniority, competencies, rubric version, seed questions | Role playbook in code, job description | The question plan and scoring |
| `interviewer` | Title, domain, public writing and talks, inferred probe areas (labelled) | Pasted text, public pages | Persona style and follow-up emphasis |
| `reported` | Questions candidates reported for this company and role, with counts | Search results, pasted notes | Question selection; marked unverified |
| `logistics` | Date, duration, format, platform, who else is in the loop | Booking event, email, manual entry | Session length and timing |
| `gaps` | What we hold but cannot cite, and what we do not have | Pipeline | Shown to you so you know what is guesswork |

**Role playbooks.** A playbook is a versioned file in the repo, one per role family, reviewed by you. Start with four, matching the roles you are targeting:

- AI / ML engineer
- LLM and GenAI application engineer (RAG, evals, agents)
- Backend software engineer
- Data scientist

Each playbook defines the round types it can run (recruiter screen, hiring manager, project deep-dive, technical fundamentals, system design, behavioural), the competencies per round with 1-to-5 rubric anchors, 20 to 40 seed questions with follow-up ladders, and typical weak answers to catch. Playbooks are written once, shipped in code, and cited by version in every report, so a score can be traced to the rubric that produced it. This follows the v4 plan, which said rubrics would be versioned in code.

**Interview plan.** The pack is turned into an ordered plan, for example for a 30-minute hiring-manager round: opener (3 min), project deep-dive on the claim most relevant to the job (10), one gap probe (6), one design or scenario question (8), your questions for them (3). Each item carries an objective, a time budget and a follow-up policy. The plan is shown to you before you start, and you can swap items or raise the difficulty.

## Voice agent design

The browser talks to a realtime voice model directly, and **Arkvane's API only mints a short-lived session, supplies the plan, enforces caps and stores the transcript**. Audio never passes through your VM, which is also why the static Cloudflare dashboard can host the room.

&#91;embedded content: voice architecture · 5 parts\]

The worker builds the pack and scores the session; neither the voice model nor the browser can write anywhere except this session's log.

**Stack options, with costs per 30-minute session.** Prices are from the providers' own pages or the cited article, as of 2026-11-29. They are list prices before context growth, so the spike must measure real cost.

| Option | Latency | List cost per minute | 30-min session | For | Against |
| --- | --- | --- | --- | --- | --- |
| [OpenAI `gpt-realtime-2`](https://developers.openai.com/api/docs/models/gpt-realtime-2) (speech to speech) | About 300 ms ([article](https://www.forasoft.com/article/openai-realtime-api-pricing)) | US$0.06 to 0.11 with caching working | about US$1.8 to 3.3 | Most natural feel; function calling | Each reply resends the whole conversation, so late turns cost more ([OpenAI](https://developers.openai.com/api/docs/guides/realtime-costs)) |
| OpenAI realtime mini | Similar | US$0.02 to 0.05 | about US$0.6 to 1.5 | Cheapest speech to speech from OpenAI | Weaker at instructions and tool calls, per OpenAI's own cost guide |
| [Gemini 3.1 Flash Live](https://ai.google.dev/gemini-api/docs/pricing) (preview) | Not verified | Audio in US$0.005, audio out US$0.018 | up to about US$0.7 with both sides speaking throughout, before context replay | Cheapest; free tier exists | Preview model; free tier conflicts with this repo's PII rule (see risks) |
| Cascaded STT + LLM + TTS ([LiveKit Agents](https://livekit.com/blog/retell-vs-vapi-vs-livekit), open source) | 600 to 1,100 ms ([article](https://www.forasoft.com/article/openai-realtime-api-pricing)) | US$0.02 to 0.04 | about US$0.6 to 1.2 | Uses any LLM, so your free-first chain and rubric-grade models can drive it; full control of turn-taking | You build voice-activity detection, endpointing and barge-in; slower reply |
| Managed platforms (Vapi, Retell) | Varies | Vapi adds US$0.05 per minute on top; Retell US$0.07 to 0.31 | US$2 to 9 | Fast to start | Closed; no self-hosting; add a fee to every minute ([LiveKit comparison](https://livekit.com/blog/retell-vs-vapi-vs-livekit)) |

**Recommendation.** Put the voice behind a small `VoiceProvider` adapter, like the existing `LLMRouter` chain. Build against **one speech-to-speech provider first**, because latency decides whether it feels like an interviewer. Keep the cascaded path as the fallback and the way to use cheaper models. Choose with a two-day spike on four measures: time from the end of your sentence to the first audio (target under 1 second), quality of follow-ups on 10 scripted weak answers, how well it understands your accent, and measured cost for a 30-minute run. For regular practice of about 10 sessions a month, even the dearest option is roughly US$18 to 33 a month, but hard rule 5 still needs your yes.

**How it behaves like an interviewer.**

- **Plan held by the app, not by the model.** The app tracks the current item, elapsed time and probe depth. The model has two tools only: `next_item` (get the next objective) and `log_observation` (write a note to this session's log). Neither can write anywhere else, send, or approve, so ADR-086's concern about in-app agents is met by design.
- **Follow-up ladder.** After each answer the interviewer picks one of: clarify, quantify, ownership, trade-off, alternative, failure case. It moves on after at most three probes on one point.
- **Triggers:** a vague claim ("improved performance") gets "by how much, and measured how?"; "we did" gets "what did you personally do?"; a statement that contradicts a confirmed fact is quoted back; a buzzword is drilled one level deeper; a ramble past about two minutes is politely cut in.
- **Natural turn-taking:** barge-in allowed, short interviewer turns (under about 20 seconds), a few backchannels, silence over about six seconds gets a nudge or a move-on. Live captions are off by default, so it feels real.
- **Persona:** warm, neutral or sceptical, plus a pressure dial. The interviewer's name and title are used in the opener. The interviewer card only shifts emphasis (what they would likely probe) and is never presented as certain.
- **Your controls:** pause, ask for a hint, redo this question, skip, end early, and a visible timer and cost estimate before you start.

**Guardrails.** Web text in the pack (the interviewer's posts, reported questions) is fenced as quoted data with a length cap, because it is untrusted (hard rule 7). The model gets no tools that touch anything outside the session. The model's judgement of *technical correctness* is labelled "model-judged, verify", and claims about you are only ever checked against confirmed facts.

## Feedback engine

Feedback is produced after the session by a scoring job that reads the **transcript**, never the audio, and it follows the repo's rule: the model proposes, code verifies. A score is shown only if a quote supports it, and code checks that the quote appears in the transcript at the stated timestamp.

**The report, in the order you read it.**

1. **Verdict in three lines:** what a real interviewer would likely conclude, your strongest moment, your biggest risk.
2. **Scorecard:** each competency from the round's playbook scored 1 to 5 against written anchors, with a confidence label (low when the topic was only touched once). Every score lists 1 to 3 quotes with timestamps.
3. **Answer by answer:** for each main question, what you said in a line, what was missing (metric, ownership, trade-off, structure), and a rewrite. **A rewrite may only use confirmed facts** (hard rule 6); where a stronger answer would need experience you have not confirmed, it says what you would have to be able to say truthfully instead.
4. **Claim check:** every time you stated something about yourself, whether it matches a confirmed fact, the resume version sent, or neither. Mismatches are flagged because they are what an interviewer notices.
5. **Delivery, computed by code:** words per minute, filler-word counts, longest pause, average answer length, how long it took to start answering, talk ratio. No model involved, so these are reproducible.
6. **Top three fixes** and a **practice set** of 3 to 5 drill questions aimed at those fixes, saved as `practice_items` and offered in the next session.

**Keeping the scoring honest.**

- **Rubric anchors in code**, versioned, with a sample answer at each level for the main competencies. The report names the rubric version.
- **Evidence before score:** the model first lists quotes per competency, then scores, in one structured output that is validated; a score without a quote is rejected and retried once, then shown as "not enough evidence".
- **Two judgement kinds, kept apart:** *technical correctness* is model-judged and labelled so, with the part that deserves a human check named. *Communication* is scored against the anchors.
- **Variance check during build:** score the same transcript several times and measure the spread. If a competency swings by more than a point, its anchors are too vague. Report this to yourself, not to the user, until it is under control.
- **Small samples are said out loud:** progress charts show session counts. Two sessions are a hint, not a trend.

**Progress across sessions.** A per-competency line per role family, the drills you did and whether the same weakness came back, and a readiness note before the real interview built only from the last three sessions. It never predicts an offer.

**What it will not do:** judge accent, appearance or personality; estimate your chance of selection; or write you a better story than the one you can truthfully tell.

## Data model, APIs and integration points

The feature adds eight tables, three job kinds and a voice package, and touches existing code in a few small places. It follows the repo's conventions: `org_id` on every table, every repository call takes an `OrgContext`, pure rules in `app/domain/`, one writer per status, UTC timestamps.

**New tables** (names follow the v4 plan, with two added):

| Table | Key columns | Notes |
| --- | --- | --- |
| `interviews` | `opportunity_id`?, `lead_id`?, `job_post_id`?, `source` (booking, application, email, manual), `company_name`, `company_domain`, `role_title`, `role_family`, `round_type`, `scheduled_at`, `format`, `status` | At least a company and a role. Status changes go through one function in `domain/interview.py`. |
| `interviewers` | `interview_id`, `name`, `title`, `profile_url`, `pasted_text`, `identity_status`, `card` (JSON, cited), `deleted_at` | `profile_url` is stored, never fetched. Deleting the card clears the text. |
| `prep_packs` | `interview_id`, `pack` (JSON), `source_urls[]`, `gaps`, `playbook_version`, `generated_at` | One current pack per interview; older ones kept for comparison. |
| `experience_reports` | `company_domain`, `role_family`, `question_paraphrase`, `source_url`, `reported_at`, `origin` | Reused across interviews at the same company; unverified by design. |
| `mock_sessions` | `interview_id`?, `mode` (text, voice), `persona`, `plan`, `provider`, `model`, `started_at`, `ended_at`, `minutes`, `cost_estimate`, `status` | Can stand alone for general practice. |
| `mock_turns` | `session_id`, `idx`, `speaker`, `text`, `start_ms`, `end_ms`, `plan_item` | The transcript. Audio is not stored. |
| `rubric_scores` | `session_id`, `competency`, `score`, `confidence`, `quotes` (JSON), `rubric_version` | A row cannot exist without quotes. |
| `practice_items` | `competency`, `prompt`, `source_session_id`, `due_at`, `done_at` | Drills from feedback. |

**Where an interview gets created.** It is a proposal you confirm, because preparing costs search credits and model calls:

- A booking webhook event with a `lead_id` and a `scheduled_at` (the existing `booking_events`).
- An opportunity moved to `interviewing`, which then asks for date and round.
- Later, an interview invite found by the recruiter-inbox work from v4 section G.
- Always possible by hand: company, role, round, date, interviewer name and any text you paste.

**API** (under `/api/v1`, review-style 202 for slow work):

| Route | Does |
| --- | --- |
| `POST /interviews`, `GET /interviews`, `GET /interviews/{id}` | Create, list, read |
| `POST /interviews/{id}/interviewers` | Add interviewer and pasted text; starts disambiguation |
| `POST /interviews/{id}/prep` | Queue pack building (202) |
| `GET /interviews/{id}/pack` | The cited pack and its gaps |
| `POST /interviews/{id}/sessions` | Check caps, build the plan, return the plan and a short-lived voice session |
| `POST /sessions/{id}/turns`, `POST /sessions/{id}/end` | Save transcript chunks; end and queue scoring (202) |
| `GET /sessions/{id}/report`, `GET /progress` | Report and per-competency progress |

**Worker and LLM.** New job kinds `research_interviewer`, `build_prep_pack` and `score_session` use the existing queue. New router tasks `interviewer_card`, `prep_pack` and `score_session` are all marked as carrying PII, so they never reach an `allow_pii=false` entry. The realtime voice is **not** a chat-completions call, so it lives in `app/services/voice/` behind the `VoiceProvider` adapter, with a fake for tests and its own usage rows.

**Frontend and MCP.** A `/prep` page (interview list, pack, report), an Interview Room screen (mic, timer, controls, transcript after the fact) and an Interviews panel on the opportunity detail. Two read-only MCP tools, `list_interviews` and `get_interview_pack`, so your own Claude can help you prepare; no tool starts a session, because a session costs money.

**Config and privacy.** `VOICE_ENABLED` (default off), a provider name and key, `VOICE_DAILY_MINUTES` and `VOICE_SESSION_MAX_MIN` in settings, and the key names added to `check_env`. Transcripts are kept 90 days by default and then deleted by the existing retention sweep; erasure is extended to interviewers and experience reports; `PRIVACY.md` gains a section naming the voice provider.

**Tests that matter.** Quote verification (a fabricated quote fails), a score without evidence is rejected, a rewrite that uses a fact not in `profile_facts` fails, an interviewer card line without a source fails, the voice package imports nothing that can send (structural test, like the review router's), and no test touches the network.

## Phased roadmap

The order is chosen so you can use something real after phase 3, and so the costly voice work starts only once the questions, research and scoring are proven in text. Total is about 7 to 10 weeks of part-time work.

&#91;embedded content: roadmap · 6 phases, 6 gates\]

After phases 1 and 3 you can already prepare for any manually entered interview in text. Phase 4 adds the voice, and phase 5 removes the typing.

| Phase | What ships | Done when |
| --- | --- | --- |
| P0 Spike | ADR for the voice interviewer; `PRIVACY.md` update; `VoiceProvider` interface with a fake; a throwaway test of three providers on 10 scripted weak answers | A provider is chosen from measured time to first audio, follow-up quality, accent handling and cost per 30-minute run, and you have answered the spend question |
| P1 Pack | Migration for `interviews`, `interviewers`, `prep_packs`; `domain/interview.py`; manual entry form and `/prep` page; the pack job for you, company and role; four playbooks | A manually added interview gives a pack where every line cites a source and gaps are listed; a line with no source fails a test; you have reviewed the playbooks |
| P2 Person | Interviewer form with paste; public-page research; disambiguation; `experience_reports` with counts; delete and erasure | A wrong-company candidate is never merged (test); sensitive attributes are never stored (test); the LinkedIn absence test still passes; delete clears the text |
| P3 Text mock | Plan builder; follow-up ladder; text session; scoring job; report; `practice_items` | A full session runs on the free-first chain; an unquoted score is rejected; a rewrite using an unconfirmed fact fails; 5 transcripts scored 3 times each differ by at most 1 point per competency; you judge the follow-ups realistic |
| P4 Voice | Interview Room; session minting; caps; transcript saving; delivery metrics | A 30-minute session stays inside the daily and monthly caps; median time to first audio under 1 second over 5 runs; mic refusal and lost connection are handled; the browser only ever holds a short-lived session |
| P5 Automate | Booking and status triggers; warm-up tasks the day before; progress view; read-only MCP tools | A booking event creates a proposed interview with its fields filled; progress shows session counts; MCP output wraps web text as untrusted |

## Risks

The biggest risks are a wrong picture of the interviewer, a voice that never feels real, and a privacy slip with a third party's data. Each has a concrete control below.

| Risk | Why it matters | Control |
| --- | --- | --- |
| Researching the wrong person | Name collisions give a confident, wrong card and a misdirected rehearsal | Two matching identifiers (company plus title or a pasted URL) or the card is "unconfirmed" and you pick from candidates |
| Over-trusting inferred style | "This interviewer is blunt" may be noise; practice against a false model can mislead | Style is labelled inference with confidence, only shifts emphasis, and you can turn it off |
| Sensitive data about a third party | Interviewers are private individuals in a professional setting | Professional footprint only; sensitive attributes never stored; one-click delete; included in erasure; no voice imitation |
| Platform terms | Glassdoor, LinkedIn and similar sites restrict automated access; I could not open Glassdoor's terms | Paste-first design; LinkedIn only via your supervised browser (ADR-088); each new source needs a terms check recorded in an ADR |
| Hallucinated or unfair scoring | A wrong "technical error" teaches the wrong lesson | Quotes verified by code; model-judged items labelled; variance check on anchors; "not enough evidence" is an allowed answer |
| Feedback that coaches lying | Better-sounding answers can drift into invented experience | Rewrites limited to confirmed facts; the claim check flags mismatches |
| Your data goes to a provider that trains on it | The repo's PRIVACY.md marks Google AI Studio's free tier as `allow_pii=false` because it may train on prompts outside the EEA and UK | Use a paid tier with no training on prompts (confirm in the provider's terms), or the cascaded path with a provider you already trust with PII |
| Cost surprises | Realtime bills re-read the whole conversation each turn, so long sessions cost more late | Mini model by default, 30 to 45 minute cap, daily minutes cap, cost shown before you start, context trimming |
| Latency and accent | Over about a second of silence breaks the illusion, and Indian-accented English may be recognised worse | The two-day spike measures both before committing |
| Prompt injection through pack text | Interviewer posts and reported questions are web text | Fenced as data with length caps; the voice model has no tools that reach outside the session |
| Becoming a crutch | Over-practising the same script | Questions vary per session; the real-interview readiness note uses the last three sessions only and states its limits |

**Not in scope, on purpose:** a live copilot during a real interview; scraping any site whose terms forbid it; video or body-language analysis; predicting offers; cloning or imitating a real person's voice.

## Open questions for Harish

Six decisions change what gets built; each has my default if you do not mind.

- [ ] **Voice spend (hard rule 5).** May the app spend on a realtime voice provider, with a monthly ceiling? Default: yes, ceiling US$30 a month, mini model first, off until you switch `VOICE_ENABLED` on.
- [ ] **Two-day voice spike.** May I use a paid key for a few dollars of test sessions to compare latency, follow-ups, accent handling and cost? Default: yes, the result is written up before any provider is chosen.
- [ ] **ADR for the voice interviewer.** ADR-086 said no in-app agents. Default: add an ADR that allows one narrow conversational model with two session-only tools, and nothing else.
- [ ] **LinkedIn posts of the interviewer.** Do you want your supervised Claude in Chrome to read their recent posts under ADR-088, or paste only? Default: paste only at first; revisit after phase 2.
- [ ] **Roles and rounds first.** Are AI/ML engineer, LLM/GenAI engineer, backend engineer and data scientist the right four playbooks? Which round types are you facing soonest? Default: those four, starting with project deep-dive and hiring-manager rounds.
- [ ] **Language and accent.** English only, or also Hindi or Hinglish interviewers? Default: English (Indian accent tested in the spike).

## Sources

Pages opened for this plan, as of 2026-11-29. Prices and product claims may have changed; the two comparison pages are written by vendors.

- Repo: [Harishchand83077/outreach-automation](https://github.com/Harishchand83077/outreach-automation) at commit `b2c276b` (`CLAUDE.md`, `PRIVACY.md`, `docs/AI_STRATEGY.md`, `docs/DECISIONS.md`, `docs/OUTREACH_PLATFORM_V4.md`, `app/`, `frontend/`)
- [Colloqa: AI mock interview tools compared](https://www.colloqa.ai/ai-mock-interview-tools)
- [Mocky: AI mock interview tools compared](https://mocky.pro/en/blog/ai-mock-interview-tools-compared)
- [OpenAI: gpt-realtime-2 model page](https://developers.openai.com/api/docs/models/gpt-realtime-2)
- [OpenAI: realtime costs guide](https://developers.openai.com/api/docs/guides/realtime-costs)
- [Fora Soft: OpenAI Realtime API pricing](https://www.forasoft.com/article/openai-realtime-api-pricing)
- [LiveKit: Retell vs Vapi vs LiveKit](https://livekit.com/blog/retell-vs-vapi-vs-livekit)
- [Google: Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- Not read: Glassdoor's terms of use (the page failed to load), so no claim here depends on them.
