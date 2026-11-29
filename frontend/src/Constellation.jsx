// The Setup constellation (ADR-097): the Arkvane core with a satellite per connection.
//
// What you see is the state each connection is really in, not only whether a field is set:
// steady glow = verified (something demonstrably worked), outlined = configured but unproven,
// pulsing = a problem is open, dim and dashed = not set up, grey = could not be read. The ring
// around the core fills with how many are verified. With the unlock lens on, each node names what
// it powers, and a missing one shows what it is blocking.
//
// Nodes are real buttons placed over an SVG of the links, so they work by keyboard and screen
// reader and the picture is never the only way to reach anything (the list view is the default).
// Positions spring when the goal changes; under prefers-reduced-motion nothing moves by itself.

import { motion, useReducedMotion } from "framer-motion";

import { UNLOCKS, readiness, visualState } from "./setupSteps";

const WORD = {
  verified: "Working",
  configured: "Set up",
  attention: "Needs attention",
  off: "Not set up",
  unknown: "Checking",
};

/** Satellites evenly around the core, starting at the top. Percent of the stage. */
function place(index, count) {
  const angle = (index / Math.max(count, 1)) * Math.PI * 2 - Math.PI / 2;
  return { x: 50 + Math.cos(angle) * 38, y: 50 + Math.sin(angle) * 40 };
}

export default function Constellation({ steps, lens, onSelect, selectedId }) {
  const reduced = useReducedMotion();
  const tally = readiness(steps);
  const fraction = tally.total ? tally.verified / tally.total : 0;
  const spring = reduced ? { duration: 0 } : { type: "spring", stiffness: 140, damping: 18 };

  return (
    <div className="constellation" role="group" aria-label="Your connections as a map">
      <svg className="constellation-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {steps.map((step, index) => {
          const at = place(index, steps.length);
          const state = visualState(step);
          return (
            <motion.line
              key={step.id}
              x1="50"
              y1="50"
              x2={at.x}
              y2={at.y}
              data-state={state}
              className="constellation-link"
              initial={false}
              animate={{ x2: at.x, y2: at.y, pathLength: 1 }}
              transition={spring}
              vectorEffect="non-scaling-stroke"
            />
          );
        })}
      </svg>

      <div className="constellation-core" data-broken={tally.broken ? "true" : undefined}>
        <svg viewBox="0 0 80 80" aria-hidden="true">
          <circle cx="40" cy="40" r="34" className="core-track" />
          <motion.circle
            cx="40"
            cy="40"
            r="34"
            className="core-arc"
            transform="rotate(-90 40 40)"
            initial={false}
            animate={{ pathLength: fraction }}
            transition={{ duration: reduced ? 0 : 0.9, ease: "easeOut" }}
          />
        </svg>
        <span className="core-text">
          <b>{`${tally.verified}/${tally.total}`}</b>
          <small>working</small>
        </span>
      </div>

      {steps.map((step, index) => {
        const at = place(index, steps.length);
        const state = visualState(step);
        return (
          <motion.button
            key={step.id}
            type="button"
            className="constellation-node"
            data-state={state}
            data-selected={selectedId === step.id ? "true" : undefined}
            initial={false}
            animate={{ left: `${at.x}%`, top: `${at.y}%` }}
            transition={spring}
            onClick={() => onSelect(step)}
            aria-label={`${step.title}: ${WORD[state]}`}
          >
            <span className="node-dot" aria-hidden="true" />
            <span className="node-label">
              <strong>{step.title}</strong>
              <small>
                {lens
                  ? `${state === "verified" || state === "configured" ? "Powers" : "Blocks"}: ${(UNLOCKS[step.id] ?? []).join(", ")}`
                  : WORD[state]}
              </small>
            </span>
          </motion.button>
        );
      })}
    </div>
  );
}
