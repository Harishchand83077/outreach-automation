// A radial gauge that sweeps to a fit score (ADR-089). Shared by the Cockpit and the Shortlist.

import { motion, useReducedMotion } from "framer-motion";

/** A radial gauge that sweeps to the score. Colour runs from amber to green with the score. */
export function FitGauge({ score, size = 46 }) {
  const reduced = useReducedMotion();
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  const radius = (size - 8) / 2;
  const hue = 40 + (pct / 100) * 100;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label={`Fit ${pct} percent`}
    >
      <circle cx={size / 2} cy={size / 2} r={radius} className="gauge-track" />
      <motion.circle
        cx={size / 2}
        cy={size / 2}
        r={radius}
        className="gauge-arc"
        stroke={`hsl(${hue} 85% 58%)`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
        initial={{ pathLength: reduced ? score : 0 }}
        animate={{ pathLength: score }}
        transition={{ duration: reduced ? 0 : 1.1, ease: "easeOut" }}
      />
      <text x="50%" y="50%" dy="0.35em" textAnchor="middle" className="gauge-text">
        {pct}
      </text>
    </svg>
  );
}
