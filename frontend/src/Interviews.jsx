// The Interview Room (ADR-102): prepare for an interview, practise it in text, read a scored report.
//
// Everything on this screen is free: the pack is retrieval and rules, and the mock runs on the
// free-first model chain. **Voice is not here** -- it is off until the owner chooses and funds a
// provider. A score is shown only with the quotes it rests on, and the report says which parts are
// model-judged. Nothing on this screen sends mail or fetches an interviewer's profile: you paste
// what you want the app to know about them.

import { useEffect, useRef, useState } from "react";

import { deleteJson, getJson, patchJson, postJson } from "./api";
import InterviewKnowledge from "./InterviewKnowledge";
import { Empty, Field, PageHeader, Skeleton, TextArea, useLoad } from "./ui";
import { recorderSupport, startRecording } from "./recorder";
import { createListener, speak, stopSpeaking, voiceSupport } from "./voice";

const ROUND_LABELS = {
  recruiter_screen: "Recruiter screen",
  hiring_manager: "Hiring manager",
  project_deep_dive: "Project deep-dive",
  technical_fundamentals: "Technical fundamentals",
  system_design: "System design",
  behavioural: "Behavioural",
};

const label = (value) => ROUND_LABELS[value] ?? String(value ?? "").replace(/_/g, " ");

function problem(error) {
  return error?.message || "Something went wrong.";
}

function Lines({ title, lines }) {
  if (!lines || lines.length === 0) return null;
  return (
    <section className="card" style={{ marginBottom: 14 }}>
      <h3>{title}</h3>
      <ul>
        {lines.map((line, i) => (
          <li key={`${title}-${i}`}>
            {line.text}{" "}
            {line.inferred ? <span className="badge" data-tone="warn">inference</span> : null}{" "}
            <span className="muted">
              {String(line.source).startsWith("http") ? (
                <a href={line.source} target="_blank" rel="noreferrer">
                  source
                </a>
              ) : (
                line.source
              )}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function PackView({ interviewId, status }) {
  const [data, load] = useLoad(() => getJson(`/interviews/${interviewId}/pack`), [
    interviewId,
    status,
  ]);
  if (load.loading) return <Skeleton rows={3} />;
  if (!data?.pack) {
    return (
      <Empty title="No pack yet">
        Press Prepare. It reads your confirmed facts, the job posting and anything you pasted, and
        lists what it could not find.
      </Empty>
    );
  }
  const pack = data.pack;
  return (
    <div>
      <p className="muted">
        Every line below cites a source; anything that could not be cited was dropped and is listed
        under "What is missing". Rubric {data.playbook_version}.
      </p>
      <Lines title="You" lines={pack.candidate} />
      <Lines title="Where the job asks for more than you have confirmed" lines={pack.fit_gaps} />
      <Lines title="The company and role" lines={pack.company} />
      <Lines title="Interviewer" lines={pack.interviewer} />
      {pack.reported?.length ? (
        <section className="card" style={{ marginBottom: 14 }}>
          <h3>Questions people reported (unverified)</h3>
          <ul>
            {pack.reported.map((r) => (
              <li key={r.text}>
                {r.text} <span className="badge">{r.label}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <section className="card">
        <h3>What this round will score</h3>
        <p>{(pack.role?.competencies ?? []).join(" · ")}</p>
      </section>
      {data.gaps?.length ? (
        <section className="card" style={{ marginTop: 14 }}>
          <h3>What is missing</h3>
          <ul>
            {data.gaps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function InterviewerPanel({ interview, onChanged, onToast }) {
  const [name, setName] = useState("");
  const [pasted, setPasted] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function add(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await postJson(`/interviews/${interview.id}/interviewers`, {
        json: { name, pasted_text: pasted || null, profile_url: url || null },
      });
      setName("");
      setPasted("");
      setUrl("");
      onToast?.("Saved. Press Prepare to build their card from what you pasted.");
      onChanged();
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(person) {
    try {
      await deleteJson(`/interviewers/${person.id}`);
      onToast?.("Deleted. Their pasted text and card are gone.");
      onChanged();
    } catch (e) {
      setError(problem(e));
    }
  }

  return (
    <section className="card" style={{ marginBottom: 14 }}>
      <h3>Interviewer</h3>
      {(interview.interviewers ?? []).map((person) => (
        <div key={person.id} style={{ marginBottom: 8 }}>
          <strong>{person.name}</strong>{" "}
          {person.has_text ? <span className="muted">text pasted</span> : null}{" "}
          <button type="button" className="secondary" onClick={() => remove(person)}>
            Delete
          </button>
        </div>
      ))}
      <form onSubmit={add}>
        <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <Field
          label="Profile link"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          hint="Stored so you can open it. It is never fetched; paste text below instead."
        />
        <TextArea
          label="Paste their profile text or a post they wrote"
          value={pasted}
          onChange={(e) => setPasted(e.target.value)}
          rows={5}
          hint="Professional details only. Anything about health, family, religion or politics is discarded."
        />
        {error ? <p className="error">{error}</p> : null}
        <button type="submit" disabled={busy || !name.trim()}>
          Add interviewer
        </button>
      </form>
    </section>
  );
}

function ScoreRow({ row }) {
  return (
    <li style={{ marginBottom: 10 }}>
      <strong>{row.name}</strong>{" "}
      {row.not_enough_evidence ? (
        <span className="badge">not enough evidence</span>
      ) : (
        <>
          <span className="badge" data-tone="ok">
            {row.score}/5
          </span>{" "}
          <span className="muted">confidence: {row.confidence}</span>
          <ul>
            {row.quotes.map((q) => (
              <li key={`${row.competency}-${q.turn_idx}-${q.quote.slice(0, 12)}`}>
                <em>&ldquo;{q.quote}&rdquo;</em>
              </li>
            ))}
          </ul>
        </>
      )}
    </li>
  );
}

const VERDICTS = {
  strong_yes: "Strong yes",
  lean_yes: "Leans yes",
  lean_no: "Leans no",
  no: "No",
  not_enough_evidence: "Not enough evidence",
};

export function verdictLabel(verdict) {
  return VERDICTS[verdict] ?? "Unknown";
}

function Lenses({ lenses }) {
  if (!lenses?.length) return null;
  return (
    <section className="card" style={{ marginBottom: 14 }}>
      <h3>How different interviewers would read this</h3>
      <p className="muted">
        The same quoted evidence, weighed three ways. A practice estimate, never a prediction of an
        offer.
      </p>
      <ul>
        {lenses.map((lens) => (
          <li key={lens.lens} style={{ marginBottom: 6 }}>
            <strong>{lens.name}</strong>: {verdictLabel(lens.verdict)}
            {lens.score !== null && lens.score !== undefined ? ` (${lens.score} of 5)` : ""}
            <br />
            <span className="muted">
              {lens.looks_for}
              {lens.blockers?.length ? ` Held back by: ${lens.blockers.join(", ")}.` : ""}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ReportView({ sessionId }) {
  const [data, load] = useLoad(() => getJson(`/mock-sessions/${sessionId}/report`), [sessionId]);
  const [working, setWorking] = useState(false);
  const [failure, setFailure] = useState(null);
  const started = useRef(false);

  // Score in this request once, so a failure is shown here instead of waiting unseen in a queue.
  async function scoreNow() {
    setWorking(true);
    setFailure(null);
    try {
      const out = await postJson(`/mock-sessions/${sessionId}/score-now`);
      if (out.error) setFailure(out.error);
    } catch (e) {
      setFailure(problem(e));
    } finally {
      setWorking(false);
      load.reload();
    }
  }

  useEffect(() => {
    if (data && data.ready === false && data.status === "scoring" && !started.current) {
      started.current = true;
      scoreNow();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  useEffect(() => {
    if (data && data.ready === false && !working && !failure) {
      const timer = setTimeout(load.reload, 5000);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [data, working, failure, load.reload]);

  if (load.loading && !data) return <Skeleton rows={4} />;
  if (!data?.ready) {
    const quick = data?.quick;
    return (
      <section className="card">
        <h3>{working ? "Scoring your session…" : "Your session"}</h3>
        <p className="muted">
          {working
            ? "Reading your answers and checking every quote. This can take up to a minute."
            : failure
              ? "Scoring did not finish. Your answers are saved."
              : "Waiting for the score."}
        </p>
        {quick?.answers ? (
          <p>
            {quick.answers} answers, {quick.words} words
            {quick.words_per_minute ? `, about ${quick.words_per_minute} words a minute` : ""}
            {quick.filler_total ? `, ${quick.filler_total} filler words` : ""}.
          </p>
        ) : null}
        {failure ? <p className="error">Why: {failure}</p> : null}
        {data?.job?.last_error && !failure ? (
          <p className="muted">Last background attempt failed: {data.job.last_error}</p>
        ) : null}
        <button type="button" className="btn" onClick={scoreNow} disabled={working}>
          {failure ? "Try again" : "Score now"}
        </button>
      </section>
    );
  }
  const r = data.report;
  return (
    <>
      <Lenses lenses={data.lenses} />
      <ReportBody r={r} />
    </>
  );
}

function ReportBody({ r }) {
  return (
    <div>
      <section className="card" style={{ marginBottom: 14 }}>
        <h3>Verdict</h3>
        <ul>
          {(r.verdict.lines ?? []).map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
        {r.verdict.strongest_moment ? <p>Strongest: {r.verdict.strongest_moment}</p> : null}
        {r.verdict.biggest_risk ? <p>Biggest risk: {r.verdict.biggest_risk}</p> : null}
        <p className="muted">{r.verdict.judged_by}</p>
      </section>
      <section className="card" style={{ marginBottom: 14 }}>
        <h3>Scorecard</h3>
        <ul>
          {r.scorecard.map((row) => (
            <ScoreRow key={row.competency} row={row} />
          ))}
        </ul>
        <p className="muted">{r.sessions_note}</p>
      </section>
      {r.claim_check.length ? (
        <section className="card" style={{ marginBottom: 14 }}>
          <h3>Claim check</h3>
          <ul>
            {r.claim_check.map((c) => (
              <li key={`${c.turn_idx}-${c.quote.slice(0, 12)}`}>
                &ldquo;{c.quote}&rdquo;{" "}
                {c.flagged ? (
                  <span className="badge" data-tone="warn">
                    matches nothing you confirmed
                  </span>
                ) : (
                  <span className="badge" data-tone="ok">
                    matches {c.status.replace("_", " ")}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {r.answers.length ? (
        <section className="card" style={{ marginBottom: 14 }}>
          <h3>Answer by answer</h3>
          {r.answers.map((a) => (
            <div key={a.turn_idx} style={{ marginBottom: 10 }}>
              <p>{a.said}</p>
              {a.missing.length ? <p className="muted">Missing: {a.missing.join("; ")}</p> : null}
              {a.rewrite ? <p>A stronger version using only what you confirmed: {a.rewrite}</p> : null}
              {a.rewrite_note ? <p className="muted">{a.rewrite_note}</p> : null}
            </div>
          ))}
        </section>
      ) : null}
      <section className="card" style={{ marginBottom: 14 }}>
        <h3>Delivery (computed, not judged)</h3>
        <p>
          {r.delivery.words_per_minute ? `${r.delivery.words_per_minute} words/min · ` : ""}
          {r.delivery.filler_total} filler words · average answer {r.delivery.avg_answer_words} words
        </p>
      </section>
      {r.top_fixes.length ? (
        <section className="card">
          <h3>Top fixes</h3>
          <ol>
            {r.top_fixes.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ol>
        </section>
      ) : null}
    </div>
  );
}

function MockRoom({ session, opening, history, onEnded }) {
  const support = voiceSupport();
  const [options] = useLoad(() => getJson("/interviews/options"));
  const whisper = !!options?.transcription && recorderSupport();
  const recording = useRef(null);
  const [turns, setTurns] = useState(
    history?.length ? history : [{ speaker: "interviewer", text: opening }],
  );
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState(null);
  const [voiceOn, setVoiceOn] = useState(false);
  const [listening, setListening] = useState(false);
  const startedAt = useRef(Date.now());
  const listener = useRef(null);
  const bottom = useRef(null);
  const voiceRef = useRef(false);
  voiceRef.current = voiceOn;

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [turns]);

  // Leaving the room must stop the microphone and any speech in progress.
  useEffect(
    () => () => {
      try {
        listener.current?.stop();
        recording.current?.stop();
      } catch {
        // already stopped
      }
      stopSpeaking();
    },
    [],
  );

  async function submit(answer, timing) {
    const clean = answer.trim();
    if (!clean) return;
    setBusy(true);
    setError(null);
    setTurns((t) => [...t, { speaker: "candidate", text: clean }]);
    setText("");
    try {
      const reply = await postJson(`/mock-sessions/${session.id}/turns`, {
        json: {
          text: clean,
          start_ms: timing?.startMs ?? null,
          end_ms: timing?.endMs ?? null,
          seconds_spoken: timing ? (timing.endMs - timing.startMs) / 1000 : null,
        },
      });
      setTurns((t) => [...t, { speaker: "interviewer", text: reply.interviewer_says }]);
      if (reply.done) setDone(true);
      if (voiceRef.current) {
        speak(reply.interviewer_says, {
          onEnd: () => {
            if (!reply.done && voiceRef.current) listen();
          },
        });
      }
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  async function listenWhisper() {
    stopSpeaking();
    setListening(true);
    setText("");
    const handle = await startRecording({
      origin: startedAt.current,
      onDone: async (blob, timing) => {
        setListening(false);
        setBusy(true);
        try {
          const out = await postJson(`/mock-sessions/${session.id}/transcribe`, { body: blob });
          setBusy(false);
          submit(out.text, timing);
        } catch (e) {
          setBusy(false);
          setError(`${problem(e)} You can type this answer instead.`);
        }
      },
      onError: (code) => {
        setListening(false);
        if (code === "not-allowed") {
          setError("The microphone is blocked. Allow it in the address bar, or type your answers.");
          setVoiceOn(false);
        } else if (code === "no-speech") {
          setError("I did not hear anything. Press Speak and try again.");
        } else {
          setError("No microphone was found. You can type your answers.");
        }
      },
    });
    recording.current = handle;
    if (!handle) setListening(false);
  }

  function listen() {
    if (whisper) {
      listenWhisper();
      return;
    }
    stopSpeaking();
    const made = createListener({
      origin: startedAt.current,
      onInterim: setText,
      onDone: (heard, timing) => {
        setListening(false);
        if (heard) submit(heard, timing);
      },
      onError: (code) => {
        setListening(false);
        if (code === "not-allowed") {
          setError("The microphone is blocked. Allow it in the address bar, or type your answers.");
          setVoiceOn(false);
        } else if (code !== "no-speech" && code !== "aborted") {
          setError(`Speech recognition stopped (${code}). You can type instead.`);
        }
      },
    });
    if (!made) return;
    listener.current = made;
    try {
      made.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }

  function toggleVoice() {
    if (voiceOn) {
      setVoiceOn(false);
      try {
        listener.current?.stop();
      } catch {
        // already stopped
      }
      stopSpeaking();
      return;
    }
    setVoiceOn(true);
    voiceRef.current = true;
    speak(turns[turns.length - 1].text, { onEnd: () => voiceRef.current && listen() });
  }

  async function end() {
    setBusy(true);
    try {
      stopSpeaking();
      await postJson(`/mock-sessions/${session.id}/end`);
      onEnded(session.id);
    } catch (e) {
      setError(problem(e));
      setBusy(false);
    }
  }

  const minutes = Math.floor((Date.now() - startedAt.current) / 60000);
  return (
    <section className="card">
      <h3>
        Practice {label(session.round_type)} <span className="muted">· {session.minutes} min plan</span>
      </h3>
      {(support.listen || whisper) && support.speak ? (
        <p>
          <button type="button" className="secondary" onClick={toggleVoice} aria-pressed={voiceOn}>
            {voiceOn ? "Switch to typing" : "Talk instead of typing"}
          </button>{" "}
          <span className="muted">
            {whisper
              ? "Free. Your answer is recorded, turned into text and not kept as audio."
              : "Free, in your browser. Your speech goes to your browser vendor's recogniser."}
          </span>
        </p>
      ) : (
        <p className="muted">
          Voice needs Chrome or Edge. You can type your answers here.
        </p>
      )}
      <div role="log" aria-live="polite" style={{ maxHeight: 360, overflowY: "auto" }}>
        {turns.map((t, i) => (
          <p key={`${i}-${t.speaker}`} style={{ margin: "8px 0" }}>
            <strong>{t.speaker === "interviewer" ? "Interviewer" : "You"}:</strong> {t.text}
          </p>
        ))}
        <div ref={bottom} />
      </div>
      {error ? <p className="error">{error}</p> : null}
      {done ? (
        <button type="button" onClick={end} disabled={busy}>
          Finish and score
        </button>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            submit(text, null);
          }}
        >
          {listening ? (
            <p role="status">
              Listening… <button type="button" className="secondary" onClick={() => (whisper ? recording.current?.stop() : listener.current?.stop())}>Done speaking</button>
            </p>
          ) : null}
          <TextArea
            label="Your answer"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={4}
            required
          />
          <button type="submit" disabled={busy || !text.trim()}>
            Send
          </button>{" "}
          {voiceOn && !listening ? (
            <button type="button" className="secondary" onClick={listen} disabled={busy}>
              Speak
            </button>
          ) : null}{" "}
          <button type="button" className="secondary" onClick={end} disabled={busy}>
            End early and score ({minutes} min in)
          </button>
        </form>
      )}
    </section>
  );
}

/** A saved job posting to attach, so its text feeds the pack. Optional. */
function PostPicker({ id, value, onChange }) {
  const [data] = useLoad(() => getJson("/job-posts"));
  const posts = data?.job_posts ?? [];
  return (
    <div className="field">
      <label htmlFor={id}>Saved job posting</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">None</option>
        {posts.map((p) => (
          <option key={p.id} value={p.id}>
            {p.title || "(untitled)"}
            {p.location ? `, ${p.location}` : ""}
          </option>
        ))}
      </select>
      <p className="hint">Its text is read into the prep pack as the role description.</p>
    </div>
  );
}

function EditDetails({ interview, onSaved, onToast }) {
  const [options] = useLoad(() => getJson("/interviews/options"));
  const [domain, setDomain] = useState(interview.company_domain ?? "");
  const [family, setFamily] = useState(interview.role_family);
  const [postId, setPostId] = useState(interview.job_post_id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await patchJson(`/interviews/${interview.id}`, {
        json: {
          company_domain: domain.trim() || null,
          role_family: family,
          job_post_id: postId || null,
        },
      });
      onToast?.("Saved. Press Prepare again to rebuild the pack with it.");
      onSaved();
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={save} style={{ marginBottom: 14 }}>
      <Field
        label="Company domain"
        value={domain}
        onChange={(e) => setDomain(e.target.value)}
        hint="For example jnj.com. It connects this interview to what is saved about the company."
      />
      <div className="field">
        <label htmlFor="edit-family">Role family</label>
        <select id="edit-family" value={family} onChange={(e) => setFamily(e.target.value)}>
          {(options?.role_families ?? [interview.role_family]).map((value) => (
            <option key={value} value={value}>
              {label(value)}
            </option>
          ))}
        </select>
      </div>
      <PostPicker id="edit-post" value={postId} onChange={setPostId} />
      {error ? <p className="error">{error}</p> : null}
      <button type="submit" disabled={busy}>
        Save details
      </button>
    </form>
  );
}

function Detail({ interviewId, onToast }) {
  const [interview, load] = useLoad(() => getJson(`/interviews/${interviewId}`), [interviewId]);
  const [tab, setTab] = useState("pack");
  const [room, setRoom] = useState(null);
  const [scoring, setScoring] = useState(null);
  const [persona, setPersona] = useState("neutral");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const status = interview?.status;

  // While the pack is being built the interview says "preparing"; look again until it is ready.
  // Depends on `interview` (a new object per load) so it keeps looking until the status changes.
  useEffect(() => {
    if (status === "preparing") {
      const timer = setTimeout(load.reload, 3000);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [status, interview, load.reload]);

  if (load.loading && !interview) return <Skeleton rows={4} />;
  if (!interview) return <Empty title="Interview not found" />;

  async function prepare() {
    setBusy(true);
    setError(null);
    try {
      await postJson(`/interviews/${interview.id}/prep`);
      onToast?.("Preparing. This page updates when the pack is ready.");
      load.reload();
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  async function resume(id) {
    setError(null);
    try {
      const got = await getJson(`/mock-sessions/${id}`);
      const history = got.turns.map((t) => ({ speaker: t.speaker, text: t.text }));
      setRoom({ session: got.session, opening: history[0]?.text ?? "", history });
      setScoring(null);
    } catch (e) {
      setError(problem(e));
    }
  }

  async function startMock() {
    setBusy(true);
    setError(null);
    try {
      const started = await postJson(`/interviews/${interview.id}/sessions`, {
        json: { persona, minutes: 30, mode: "text" },
      });
      setRoom({ session: started.session, opening: started.interviewer_says });
      setScoring(null);
      setTab("practice");
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader eyebrow={label(interview.round_type)} title={`${interview.company_name} · ${interview.role_title}`}>
        Status: {interview.status}. Rubric family: {label(interview.role_family)}.
      </PageHeader>
      <p>
        <button type="button" className="secondary" onClick={() => setEditing((v) => !v)}>
          {editing ? "Close" : "Edit company and role family"}
        </button>
      </p>
      {editing ? (
        <EditDetails
          interview={interview}
          onToast={onToast}
          onSaved={() => {
            setEditing(false);
            load.reload();
          }}
        />
      ) : null}
      <div style={{ display: "flex", gap: 8, marginBottom: 14, flexWrap: "wrap" }}>
        <button type="button" onClick={prepare} disabled={busy || interview.status === "preparing"}>
          {interview.status === "preparing" ? "Preparing…" : "Prepare"}
        </button>
        <select
          aria-label="Interviewer style"
          value={persona}
          onChange={(e) => setPersona(e.target.value)}
        >
          <option value="warm">Warm</option>
          <option value="neutral">Neutral</option>
          <option value="sceptical">Sceptical</option>
        </select>
        <button type="button" className="secondary" onClick={startMock} disabled={busy}>
          Start a text mock
        </button>
      </div>
      {error ? <p className="error">{error}</p> : null}
      <div role="tablist" style={{ display: "flex", gap: 8, marginBottom: 14 }}>
        {[
          ["pack", "Pack"],
          ["people", "Interviewer"],
          ["practice", "Practice"],
        ].map(([id, text]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? "" : "secondary"}
            onClick={() => setTab(id)}
          >
            {text}
          </button>
        ))}
      </div>
      {tab === "pack" ? <PackView interviewId={interview.id} status={interview.status} /> : null}
      {tab === "people" ? (
        <InterviewerPanel interview={interview} onChanged={load.reload} onToast={onToast} />
      ) : null}
      {tab === "practice" ? (
        scoring ? (
          <ReportView sessionId={scoring} />
        ) : room ? (
          <MockRoom
            key={room.session.id}
            session={room.session}
            opening={room.opening}
            history={room.history}
            onEnded={(id) => {
              setScoring(id);
              setRoom(null);
            }}
          />
        ) : (
          <div>
            <Empty title="No session running">
              Start a text mock. The interviewer follows a plan built from your pack and probes vague
              answers. You get a scored report with the quotes behind each score.
            </Empty>
            {(interview.sessions ?? []).map((s) => (
              <p key={s.id}>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => (s.status === "active" ? resume(s.id) : setScoring(s.id))}
                >
                  {s.status === "active" ? "Resume · " : ""}
                  {new Date(s.started_at).toLocaleString()} · {s.status}
                </button>
              </p>
            ))}
          </div>
        )
      ) : null}
    </div>
  );
}

function NewInterview({ onCreated, onToast }) {
  const [company, setCompany] = useState("");
  const [domain, setDomain] = useState("");
  const [role, setRole] = useState("");
  const [round, setRound] = useState("hiring_manager");
  const [notes, setNotes] = useState("");
  const [postId, setPostId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function create(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const made = await postJson("/interviews", {
        json: {
          company_name: company,
          company_domain: domain || null,
          role_title: role,
          round_type: round,
          notes: notes || null,
          job_post_id: postId || null,
        },
      });
      onToast?.("Interview added. Press Prepare to build your pack.");
      onCreated(made.id);
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={create} style={{ marginBottom: 18 }}>
      <h3>Add an interview</h3>
      <Field label="Company" value={company} onChange={(e) => setCompany(e.target.value)} required />
      <Field
        label="Company domain"
        value={domain}
        onChange={(e) => setDomain(e.target.value)}
        hint="For example acme.com. It lets the pack reuse stored research."
      />
      <Field label="Role" value={role} onChange={(e) => setRole(e.target.value)} required />
      <div className="field">
        <label htmlFor="round">Round</label>
        <select id="round" value={round} onChange={(e) => setRound(e.target.value)}>
          {Object.entries(ROUND_LABELS).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </div>
      <PostPicker id="new-post" value={postId} onChange={setPostId} />
      <TextArea
        label="Anything you know"
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        rows={3}
        hint="A recruiter note, the format, who is on the panel. Each line is cited as yours."
      />
      {error ? <p className="error">{error}</p> : null}
      <button type="submit" disabled={busy || !company.trim() || !role.trim()}>
        Add interview
      </button>
    </form>
  );
}

export default function Interviews({ onToast, isOwner = false }) {
  const [data, load] = useLoad(() => getJson("/interviews"));
  const [selected, setSelected] = useState(null);

  if (selected) {
    return (
      <div>
        <button type="button" className="secondary" onClick={() => setSelected(null)}>
          ← All interviews
        </button>
        <Detail interviewId={selected} onToast={onToast} />
      </div>
    );
  }

  const rows = data?.interviews ?? [];
  return (
    <div>
      <PageHeader eyebrow="Interview Room" title="Prepare and practise">
        Add an interview, get a cited prep pack, practise it in text, and read a report where every
        score shows the words it rests on.
      </PageHeader>
      <NewInterview
        onToast={onToast}
        onCreated={(id) => {
          load.reload();
          setSelected(id);
        }}
      />
      <InterviewKnowledge isOwner={isOwner} onToast={onToast} />
      {load.loading && !data ? (
        <Skeleton rows={3} />
      ) : rows.length === 0 ? (
        <Empty title="No interviews yet">Add one above to start preparing.</Empty>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id} style={{ marginBottom: 8 }}>
              <button type="button" className="secondary" onClick={() => setSelected(row.id)}>
                {row.company_name} · {row.role_title}
              </button>{" "}
              <span className="badge">{label(row.round_type)}</span>{" "}
              <span className="muted">
                {row.scheduled_at ? new Date(row.scheduled_at).toLocaleDateString() : row.status}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
