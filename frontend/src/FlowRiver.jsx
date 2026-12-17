// The pipeline as a river (ADR-117): the width of each reach is the real count, and every gate is a
// doorway to the screen that works on it.
//
// It draws only what the stats already say (leads, emailed, replied, meetings), counted from the
// record by the API. A lead that replied and then booked counts in both, as on the rest of this
// screen. Particles drift downstream in proportion to the count; with reduced motion, or nothing to
// show, nothing moves.

import { useState } from "react";

import { Link } from "./router";

const W = 1000;
const H = 170;
const MID = 84;
const XS = [0.1, 0.37, 0.63, 0.9];
const COLORS = ["#4f8cff", "#a06bff", "#2fd0c4", "#4ade80"];

const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function pct(part, whole) {
  return whole > 0 ? Math.round((part / whole) * 100) : 0;
}

export default function FlowRiver({ stages, waiting }) {
  const [hot, setHot] = useState(null);
  const top = Math.max(1, ...stages.map((s) => s.value || 0));
  const half = stages.map((s) => Math.max(5, 62 * ((s.value || 0) / top)));
  const x = XS.map((v) => v * W);
  const still = reduced();

  const bands = stages.slice(0, -1).map((_, i) => {
    const x1 = x[i];
    const x2 = x[i + 1];
    const mx = (x1 + x2) / 2;
    const d =
      `M ${x1} ${MID - half[i]} C ${mx} ${MID - half[i]}, ${mx} ${MID - half[i + 1]}, ${x2} ${MID - half[i + 1]} ` +
      `L ${x2} ${MID + half[i + 1]} C ${mx} ${MID + half[i + 1]}, ${mx} ${MID + half[i]}, ${x1} ${MID + half[i]} Z`;
    return { i, d, x1, x2, mx };
  });

  return (
    <div className="flow" data-hot={hot ?? undefined}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
        <defs>
          {bands.map(({ i }) => (
            <linearGradient key={i} id={`flow-g${i}`} x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor={COLORS[i]} stopOpacity="0.5" />
              <stop offset="100%" stopColor={COLORS[i + 1]} stopOpacity="0.5" />
            </linearGradient>
          ))}
        </defs>
        {bands.map(({ i, d }) => (
          <path
            key={i}
            d={d}
            fill={`url(#flow-g${i})`}
            className="flow-band"
            data-lit={hot === i || hot === i + 1 ? "true" : undefined}
          />
        ))}
        {still
          ? null
          : bands.flatMap(({ i, x1, x2 }) => {
              const n = Math.min(7, Math.ceil(((stages[i + 1].value || 0) / top) * 7));
              return Array.from({ length: n }, (_, k) => (
                <circle key={`${i}:${k}`} r="3.2" cy={MID + ((k * 11) % 21) - 10} fill={COLORS[i + 1]} opacity="0.9">
                  <animate
                    attributeName="cx"
                    from={x1}
                    to={x2}
                    dur={`${3.2 + (k % 3) * 0.6}s`}
                    begin={`${(k * 0.7).toFixed(1)}s`}
                    repeatCount="indefinite"
                  />
                  <animate
                    attributeName="opacity"
                    values="0;0.9;0.9;0"
                    dur={`${3.2 + (k % 3) * 0.6}s`}
                    begin={`${(k * 0.7).toFixed(1)}s`}
                    repeatCount="indefinite"
                  />
                </circle>
              ));
            })}
      </svg>

      {bands.map(({ i, mx }) => (
        <span key={i} className="flow-rate" style={{ left: `${(mx / W) * 100}%` }}>
          {pct(stages[i + 1].value || 0, stages[i].value || 0)}%
        </span>
      ))}

      {waiting > 0 ? (
        <Link
          to="/review"
          className="flow-waiting"
          style={{ left: `${((x[0] + x[1]) / 2 / W) * 100}%` }}
          title="Drafts waiting for you. Open the review queue."
        >
          {waiting} waiting on you
        </Link>
      ) : null}

      {stages.map((stage, i) => (
        <Link
          key={stage.id}
          to={stage.to}
          className="flow-gate"
          style={{ left: `${XS[i] * 100}%`, "--stage": COLORS[i] }}
          onPointerEnter={() => setHot(i)}
          onPointerLeave={() => setHot(null)}
          onFocus={() => setHot(i)}
          onBlur={() => setHot(null)}
        >
          <strong>{stage.value ?? "–"}</strong>
          <span>{stage.label}</span>
        </Link>
      ))}
    </div>
  );
}
