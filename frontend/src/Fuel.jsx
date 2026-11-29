// A fuel gauge for one model entry's day (ADR-100).
//
// **Real caps only.** The tank is the entry's own published `daily_token_cap`; with none there is
// no gauge, only the counts, because a tank of unknown size has no level and inventing a ceiling
// would be a confident wrong number. "To empty" is an estimate from today's average pace and says
// so, and it warns only when that pace would empty the tank before the daily reset.

import { motion, useReducedMotion } from "framer-motion";

function hoursWords(hours) {
  if (hours === 0) return "empty now";
  if (hours < 1) return `about ${Math.max(1, Math.round(hours * 60))} min`;
  return `about ${hours.toFixed(hours < 10 ? 1 : 0)} h`;
}

export default function Fuel({ row, resetsInHours }) {
  const reduced = useReducedMotion();
  const capped = typeof row.cap === "number" && row.cap > 0;

  if (!capped) {
    return (
      <p className="hint">
        {row.requests} requests, {row.tokens.toLocaleString()} tokens. No daily cap is set for this
        entry, so there is no gauge.
      </p>
    );
  }

  const used = Math.min(row.fraction_used ?? 0, 1);
  const hue = 140 - used * 140; // green at empty-use, red as it fills
  const warn = row.runs_out_before_reset;
  // One string, so it reads as one sentence to a screen reader and in server rendering.
  const sentence = [
    `${row.used.toLocaleString()} of ${row.cap.toLocaleString()} tokens (${row.requests} requests).`,
    row.hours_to_empty === null
      ? "Nothing used yet, so there is no pace to project."
      : `At today's pace: ${hoursWords(row.hours_to_empty)} to empty (an estimate).`,
    warn && row.hours_to_empty !== 0
      ? `That is before the reset in about ${Math.round(resetsInHours)} h, so work will fall to the next entry.`
      : "",
    row.hours_to_empty === 0 ? "Work is falling to the next entry in the chain." : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="fuel" data-warn={warn ? "true" : undefined}>
      <div
        className="fuel-tank"
        role="img"
        aria-label={`${Math.round(used * 100)} percent of the daily token cap used`}
      >
        <motion.span
          className="fuel-level"
          style={{ background: `hsl(${hue} 70% 48%)` }}
          initial={{ width: reduced ? `${used * 100}%` : 0 }}
          animate={{ width: `${used * 100}%` }}
          transition={{ duration: reduced ? 0 : 0.9, ease: "easeOut" }}
        />
      </div>
      <p className="hint">{sentence}</p>
    </div>
  );
}
