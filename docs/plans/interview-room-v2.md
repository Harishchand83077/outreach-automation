# Interview Room v2 - how people use it, and how we build it

Written 2026-12-10 after the owner's first real run: a mock session was scored "never", and a refresh lost the session.

## The journey (what a person sees)

1. **Add** an interview: company, role, round, and optionally a saved job posting. The role family is guessed from the title and can be corrected.
2. **Prepare** (one button). The pack lists what is known (cited), what is missing, and what the round will score. Missing items say what to save, not only that something is missing.
3. **Practise** in text or by voice. The room shows the transcript, the plan progress and a clock. **A refresh never loses a session**: an active session appears as "Resume".
4. **Finish.** Within seconds the person sees a quick report from numbers alone (answers, words, pace, fillers). The scored report fills in below while scoring runs **in the same request**, so a failure is shown with its reason and a Try again button. The queue stays as a background fallback.
5. **Learn.** Scorecard with the quotes behind every score, how a hiring manager / bar-raiser / recruiter would read it, drills for the weakest competencies, progress over sessions.

## Phases

| Phase | What | Status |
|---|---|---|
| A | Reliability: score in-request with visible errors, quick report, resume an active session, fast-tier fallback for scoring | this PR |
| B | Better free voice: record in the browser, transcribe with Groq's free Whisper endpoint through the existing LLM chain's key (works in every browser, not only Chrome); keep browser speech synthesis for the interviewer's voice | next |
| C | Questions that do not repeat across sessions for the same person; spaced drills | later |

## Free voice choice (phase B)

- Speech to text: Groq `whisper-large-v3-turbo`, free tier, already a provider in the chain (hard rule 8: no new account, no rotation). Audio is sent to Groq; PRIVACY.md will say so.
- Text to speech: the browser's on-device voice (free, no network).
- Not chosen now: paid realtime voice (hard rule 5).
