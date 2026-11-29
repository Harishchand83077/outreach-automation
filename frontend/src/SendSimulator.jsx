// "When would this send?" (ADR-097): the question this product makes people ask most, answered by
// letting them move the clock.
//
// **It only reads.** The answer comes from `GET /setup/send-forecast`, which runs the same
// scheduling code the sender uses, so it cannot disagree with what really happens. Nothing here
// enqueues, approves or sends. The send mode is shown in words from the read the Setup screen
// already makes; it is not decided here.
//
// Drag the slider to change *when you approve*; the answer, the week and the gates update after a
// short pause (a request is never made mid-drag).

import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";

import { useLoad } from "./useLoad";

const MODE_WORDS = {
  disabled: "Sending is switched off, so the draft would be logged and never sent.",
  allowlist: "Allowlist mode: it would be sent only if the recipient is on your list.",
  live: "Live: it would go to the real recipient.",
};

function Door({ open, label, note }) {
  const reduced = useReducedMotion();
  return (
    <li className="door" data-open={open ? "true" : "false"}>
      <motion.span
        className="door-bar"
        initial={false}
        animate={{ scaleX: open ? 1 : 0.35 }}
        transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 20 }}
      />
      <span className="door-text">
        <strong>{label}</strong>
        <small>{note}</small>
      </span>
    </li>
  );
}

function pct(timeText) {
  const [h, m] = timeText.split(":").map(Number);
  return ((h * 60 + m) / 1440) * 100;
}

export default function SendSimulator({ campaignId, sendMode, onError }) {
  const [offset, setOffset] = useState(0);
  const [at, setAt] = useState(null);

  // Debounced: the slider moves freely and the question is asked when it settles.
  useEffect(() => {
    const timer = setTimeout(() => {
      setAt(offset === 0 ? null : new Date(Date.now() + offset * 3600 * 1000).toISOString());
    }, 300);
    return () => clearTimeout(timer);
  }, [offset]);

  const path = `/setup/send-forecast?campaign_id=${encodeURIComponent(campaignId)}${
    at ? `&at=${encodeURIComponent(at)}` : ""
  }`;
  const forecast = useLoad(path, onError);
  const data = forecast.data;

  if (!data) {
    return (
      <section className="card sim">
        <h2 className="section-title">When would this send?</h2>
        <p className="hint">{forecast.failed ? "Could not read the schedule." : "Reading the schedule…"}</p>
      </section>
    );
  }

  const left = pct(data.window_start);
  const width = pct(data.window_end) - left;
  const capUsed = data.sent_today >= data.cap_today && data.cap_today > 0;
  const approvedWhen =
    offset === 0
      ? "now"
      : new Date(Date.now() + offset * 3600 * 1000).toLocaleString(undefined, {
          weekday: "short",
          hour: "2-digit",
          minute: "2-digit",
        });

  return (
    <section className="card sim">
      <h2 className="section-title">When would this send?</h2>
      <p className="hint">
        Move the clock to see when a draft you approve would actually leave. This reads your
        schedule and sends nothing.
      </p>

      <label className="sim-slider">
        <span className="muted">If I approve it</span>
        <input
          type="range"
          min="0"
          max="167"
          step="1"
          value={offset}
          onChange={(event) => setOffset(Number(event.target.value))}
          aria-label="Hours from now at which the draft is approved"
        />
        <strong>{approvedWhen}</strong>
      </label>

      <div className="sim-week" role="img" aria-label="Your send window across the next seven days">
        {data.days.map((day) => (
          <div key={day.date} className="sim-day" data-sends={day.sends ? "true" : "false"}>
            <span className="sim-weekday">{day.weekday}</span>
            <div className="sim-track">
              {day.sends ? (
                <span className="sim-window" style={{ left: `${left}%`, width: `${width}%` }} />
              ) : null}
            </div>
            <small className="muted">
              {day.sends ? `${day.used}/${day.cap}` : "no sends"}
            </small>
          </div>
        ))}
      </div>

      <p className="sim-answer">
        {data.would_send_local ? (
          <>
            Approved {approvedWhen}: <strong>sends {data.would_send_local}</strong> ({data.timezone}).
          </>
        ) : (
          "No send slot found in the next month. Check the days and cap."
        )}
        {data.waited_for?.length ? (
          <span className="muted"> It waits because: {data.waited_for.join("; ")}.</span>
        ) : null}
      </p>

      <ul className="doors">
        <Door open label="Approved" note="You approve it; only then is it eligible." />
        <Door open label="Suppression list" note="Checked again at the moment of sending." />
        <Door
          open={data.in_window_at}
          label="Send window"
          note={`${data.window_start} to ${data.window_end}, ${data.timezone}`}
        />
        <Door
          open={!capUsed}
          label="Daily cap"
          note={`${data.sent_today} of ${data.cap_today} used today`}
        />
        <Door
          open={Boolean(data.mailbox) && !data.mailbox.paused}
          label="Sending account"
          note={
            !data.mailbox
              ? "None connected"
              : data.mailbox.paused
                ? "Paused"
                : data.mailbox.from_email
          }
        />
      </ul>
      {MODE_WORDS[sendMode] ? <p className="hint">{MODE_WORDS[sendMode]}</p> : null}
    </section>
  );
}
