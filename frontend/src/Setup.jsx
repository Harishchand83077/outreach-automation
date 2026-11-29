// Setup, as a control tower (ADR-062, ADR-097).
//
// **Why it exists.** Setting this product up meant visiting four screens with nothing saying which
// still needed doing, or in what order. The first Setup fixed that with a list. The list had a
// second problem: it read *configured*, never *working*, and said Done for a mailbox with eleven
// critical expiry alerts. So each row now carries what is known about whether it works, and the
// same facts can be seen as a map of connections.
//
// **It owns no control and decides nothing.** Each row opens the screen that does the work.
// `setupSteps.js` holds every decision and its tests; this file draws it.
//
// **Nothing here calls a provider.** Every request is one of our own non-networked reads, so a
// refresh costs a few queries and never a credit or an OAuth token.
//
// **The list is the default**, and the map is beside it, not instead of it: a picture is never the
// only way to reach anything (keyboard, screen reader, a small phone). The goal and the view are
// remembered in this browser only.

import { useEffect, useState } from "react";
import { motion } from "framer-motion";

import Constellation from "./Constellation";
import { Link } from "./router";
import SendSimulator from "./SendSimulator";
import {
  GOALS,
  UNLOCKS,
  buildSteps,
  nextStep,
  progress,
  readiness,
  stepsForGoal,
  visualState,
} from "./setupSteps";
import { Drawer, Icons, PageHeader } from "./ui";
import { useLoad } from "./useLoad";

const TONE = { done: "success", attention: "danger" };
const WORD = {
  done: "Done",
  todo: "To do",
  attention: "Needs attention",
  unknown: "Checking",
};

/** A value kept in this browser. Wrapped, because storage can be blocked or throw. */
function usePersisted(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      return window.localStorage.getItem(key) ?? initial;
    } catch {
      return initial;
    }
  });
  const update = (next) => {
    setValue(next);
    try {
      window.localStorage.setItem(key, next);
    } catch {
      /* not remembered, still works */
    }
  };
  return [value, update];
}

function Segmented({ id, items, value, onChange, label }) {
  return (
    <div className="segmented" role="tablist" aria-label={label}>
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={value === item.id}
          className="segmented-item"
          onClick={() => onChange(item.id)}
        >
          {value === item.id ? (
            <motion.span
              layoutId={id}
              className="segmented-pill"
              transition={{ type: "spring", stiffness: 420, damping: 34 }}
            />
          ) : null}
          <span className="segmented-label">{item.label}</span>
        </button>
      ))}
    </div>
  );
}

function Step({ step, isNext, onOpen }) {
  const settled = step.state === "done";
  return (
    <li className="setup-step" data-state={step.state} data-next={isNext || undefined}>
      <span className="setup-mark" aria-hidden="true">
        {settled ? <Icons.check size={14} /> : null}
      </span>
      <div className="setup-body">
        <div className="setup-title">
          <strong>{step.title}</strong>
          <span className="pill" data-tone={TONE[step.state]}>
            {TONE[step.state] ? <span className="pill-dot" /> : null}
            {WORD[step.state]}
          </span>
          {isNext ? (
            <span className="pill" data-tone="brand">
              Start here
            </span>
          ) : null}
        </div>
        <p className="hint">{step.why}</p>
        {step.detail ? <p className="setup-detail">{step.detail}</p> : null}
        {/* The evidence, not just the tick. Plain text: alert and job text came from elsewhere. */}
        {step.verifiedAt && step.state !== "attention" ? (
          <p className="hint">Last worked {new Date(step.verifiedAt).toLocaleString()}.</p>
        ) : step.truth === "configured" && step.state === "done" ? (
          <p className="hint">Set up, but nothing yet shows it working.</p>
        ) : null}
      </div>
      <button type="button" className="btn" onClick={() => onOpen(step)}>
        Details
      </button>
      <Link className="btn" data-variant={isNext ? "brand" : undefined} to={step.to}>
        {settled ? "Open" : step.action}
      </Link>
    </li>
  );
}

function Group({ title, note, steps, next, onOpen }) {
  if (!steps.length) return null;
  return (
    <section className="card">
      <h2 className="section-title">{title}</h2>
      <p className="hint" style={{ marginBottom: 12 }}>
        {note}
      </p>
      <ol className="setup-list">
        {steps.map((step) => (
          <Step key={step.id} step={step} isNext={next?.id === step.id} onOpen={onOpen} />
        ))}
      </ol>
    </section>
  );
}

function StepDrawer({ step, onClose, onCheck, checking }) {
  const state = visualState(step);
  return (
    <Drawer title={step.title} onClose={onClose}>
      <div className="setup-drawer">
        <p>
          <span className="pill" data-tone={TONE[step.state]}>
            {TONE[step.state] ? <span className="pill-dot" /> : null}
            {WORD[step.state]}
          </span>{" "}
          <span className="muted">
            {state === "verified"
              ? "Something recently went through it."
              : state === "configured"
                ? "Set up, but nothing yet shows it working."
                : state === "attention"
                  ? "A problem is open."
                  : state === "off"
                    ? "Not set up."
                    : "Not read yet."}
          </span>
        </p>
        <p className="hint">{step.why}</p>
        {step.detail ? <p className="setup-detail">{step.detail}</p> : null}
        <p className="hint">
          {step.verifiedAt
            ? `Last worked ${new Date(step.verifiedAt).toLocaleString()}.`
            : "No success on record yet."}
        </p>
        <h3 className="section-title">What it powers</h3>
        <ul>
          {(UNLOCKS[step.id] ?? []).map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
        <div className="btn-row">
          <Link className="btn" data-variant="brand" to={step.to}>
            {step.state === "done" ? "Open" : step.action}
          </Link>
          <button type="button" className="btn" onClick={onCheck} disabled={checking}>
            Check again
          </button>
        </div>
        <p className="hint">
          Checking again re-reads your own stored settings, alerts and jobs. It calls no provider
          and spends nothing.
        </p>
      </div>
    </Drawer>
  );
}

export default function Setup({ campaign, onError }) {
  // Eight of our own reads, and no provider is called by any of them.
  const mailboxes = useLoad("/mailboxes", onError);
  const sending = useLoad("/admin/sending-config", onError);
  const contactKeys = useLoad("/provider-keys", onError);
  const searchKeys = useLoad("/search-keys", onError);
  const booking = useLoad("/booking-webhook", onError);
  const tokens = useLoad("/mcp-tokens", onError);
  const facts = useLoad("/profile/facts", onError);
  // The truth model (ADR-097): stored rows only, so it too calls no provider. **Silent on
  // failure**: an API that has not been redeployed yet has no such route, and the page is built to
  // work without it (steps keep their old state), so a red banner would report a gap as an error.
  const health = useLoad("/setup/health");

  const [goal, setGoal] = usePersisted("setup:goal", "both");
  const [view, setView] = usePersisted("setup:view", "list");
  const [lens, setLens] = useState(false);
  const [open, setOpen] = useState(null);
  const [checkedAt, setCheckedAt] = useState(null);
  const [checking, setChecking] = useState(false);

  const reads = [mailboxes, sending, contactKeys, searchKeys, booking, tokens, facts, health];
  const check = () => {
    setChecking(true);
    reads.forEach((read) => read.reload());
    setCheckedAt(new Date());
    setTimeout(() => setChecking(false), 600);
  };

  const all = buildSteps({
    mailboxes,
    sending,
    contactKeys,
    searchKeys,
    booking,
    tokens,
    facts,
    health,
  });
  const steps = stepsForGoal(all, goal);
  const tally = progress(all);
  const next = nextStep(steps);
  const percent = tally.total ? (tally.done / tally.total) * 100 : 0;
  const ready = readiness(steps);
  const allClear = tally.known && steps.every((step) => step.state === "done");

  // Command-palette actions arrive as a note left in this tab's storage, consumed once.
  useEffect(() => {
    let action = null;
    try {
      action = window.sessionStorage.getItem("setup:action");
      window.sessionStorage.removeItem("setup:action");
    } catch {
      /* no storage, no action */
    }
    if (action === "verify") check();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    let action = null;
    try {
      action = window.sessionStorage.getItem("setup:next");
      window.sessionStorage.removeItem("setup:next");
    } catch {
      /* no storage, no action */
    }
    if (action && next) setOpen(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tally.known]);

  const live = open ? (steps.find((step) => step.id === open.id) ?? open) : null;

  return (
    <>
      <PageHeader
        icon={Icons.check}
        eyebrow="Controls"
        title={<>Setup</>}
        actions={
          <button type="button" className="btn" onClick={check} disabled={checking}>
            {checking ? "Checking…" : "Verify setup"}
          </button>
        }
      >
        Everything this workspace needs connected, and whether it is actually working. Nothing is
        changed from here, and nothing here calls a provider or spends a credit.
        {checkedAt ? ` Checked ${checkedAt.toLocaleTimeString()}.` : ""}
      </PageHeader>

      <div className="setup-controls">
        <Segmented
          id="setup-goal"
          label="What you are using this for"
          items={GOALS}
          value={goal}
          onChange={setGoal}
        />
        <Segmented
          id="setup-view"
          label="How to show it"
          items={[
            { id: "list", label: "List" },
            { id: "map", label: "Map" },
          ]}
          value={view}
          onChange={setView}
        />
        {view === "map" ? (
          <label className="setup-lens">
            <input
              type="checkbox"
              checked={lens}
              onChange={(event) => setLens(event.target.checked)}
            />{" "}
            Show what each one powers
          </label>
        ) : null}
      </div>

      <section className="card setup-summary">
        <div>
          {/* No number until every request has come back: a count stated while something is
              still loading has twice been wrong in this app. */}
          <strong className="setup-count">
            {tally.known
              ? `${tally.done} of ${tally.total} required steps done`
              : "Checking what is connected"}
          </strong>
          <p className="hint">
            {!tally.known
              ? "This reads your own settings and calls no provider."
              : ready.broken
                ? `${ready.broken} connection${ready.broken === 1 ? "" : "s"} set up but not working. Fix those first.`
                : tally.done === tally.total
                  ? "This workspace can send. The rest make it more useful."
                  : "Until the required steps are done, an approved draft will not be sent."}
          </p>
        </div>
        <div className="progress" aria-hidden="true">
          <span style={{ width: `${tally.known ? percent : 0}%` }} />
        </div>
      </section>

      {view === "map" ? (
        <section className="card constellation-card">
          <Constellation steps={steps} lens={lens} selectedId={live?.id} onSelect={setOpen} />
        </section>
      ) : (
        <>
          <Group
            title="Required to send"
            note="Without these, drafts can be written and approved but nothing leaves."
            steps={steps.filter((step) => step.required)}
            next={next}
            onOpen={setOpen}
          />
          <Group
            title="Optional"
            note="Each one adds something; none of them blocks sending."
            steps={steps.filter((step) => !step.required)}
            next={next}
            onOpen={setOpen}
          />
        </>
      )}

      {campaign ? (
        <SendSimulator
          campaignId={campaign.id}
          sendMode={sending.data?.send_mode}
        />
      ) : null}

      {allClear ? (
        <section className="card mission-log">
          <h2 className="section-title">Everything shown is set up</h2>
          <p className="hint">
            This page keeps watching: a connection that expires or a worker that stops turns its row
            red here. When each last demonstrably worked:
          </p>
          <ul className="mission-list">
            {steps
              .filter((step) => step.verifiedAt)
              .sort((a, b) => String(b.verifiedAt).localeCompare(String(a.verifiedAt)))
              .map((step) => (
                <li key={step.id}>
                  <strong>{step.title}</strong>
                  <span className="muted">{new Date(step.verifiedAt).toLocaleString()}</span>
                </li>
              ))}
          </ul>
        </section>
      ) : null}

      {live ? (
        <StepDrawer
          step={live}
          onClose={() => setOpen(null)}
          onCheck={check}
          checking={checking}
        />
      ) : null}
    </>
  );
}
