// "What works" (ADR-111): which evidence, angle and claim gets positive replies.
//
// Honest by construction: a group shows no percentage until it has enough settled sends, pending
// leads are never counted as silence, and "ahead" is a hint from the server rather than a
// verdict computed here. Nothing on this card changes a draft.

import { getJson } from "./api";
import { useLoad } from "./ui";

const TITLES = {
  angle: "Angle",
  evidence: "Kind of evidence",
  claim: "Single claims",
  segment: "Campaign kind",
};
const ANGLE = {
  proof: "Your proof points",
  research: "Research about them",
  proof_and_research: "Proof + research",
  generic: "No evidence cited",
};

function pct(x) {
  return x === null || x === undefined ? null : `${Math.round(x * 100)}%`;
}

function Row({ dim, g }) {
  const label = dim === "angle" ? ANGLE[g.key] || g.key : g.label || g.key;
  return (
    <tr>
      <td style={{ maxWidth: 320, overflowWrap: "anywhere" }}>{label}</td>
      <td>{g.sent}</td>
      <td>{g.settled}</td>
      <td>{g.positive}</td>
      <td>
        {g.enough ? (
          <span title={`likely range ${pct(g.low)} to ${pct(g.high)}`}>
            {pct(g.positive_rate)} <small>({pct(g.low)}–{pct(g.high)})</small>
          </span>
        ) : (
          <small style={{ color: "var(--text-muted)" }}>not enough yet</small>
        )}
      </td>
    </tr>
  );
}

export default function WhatWorks() {
  const [data] = useLoad(() => getJson("/insights/what-works"), []);
  if (!data || data.sent === 0) return null;
  return (
    <section>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>What works</h2>
        <p style={{ color: "var(--text-muted)" }}>
          Positive replies per first email sent, from your own results. {data.note}
        </p>
        {data.hints.map((h) => (
          <p key={h} data-testid="what-works-hint"><strong>Hint:</strong> {h}</p>
        ))}
        {Object.keys(TITLES).map((dim) =>
          (data.dimensions[dim] || []).length ? (
            <div key={dim} style={{ overflowX: "auto" }}>
              <h3>{TITLES[dim]}</h3>
              <table>
                <thead>
                  <tr><th>Group</th><th>Sent</th><th>Settled</th><th>Positive</th><th>Rate</th></tr>
                </thead>
                <tbody>
                  {data.dimensions[dim].slice(0, 8).map((g) => (
                    <Row key={g.key} dim={dim} g={g} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : null,
        )}
      </div>
    </section>
  );
}
