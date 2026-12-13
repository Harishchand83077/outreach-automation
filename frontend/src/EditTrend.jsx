// "Drafts sounding like you" (ADR-112): how much reviewers change drafts, and whether that is
// shrinking. Shows nothing until there is something true to say.

import { getJson } from "./api";
import { useLoad } from "./ui";

const pct = (x) => (x === null || x === undefined ? null : `${Math.round(x * 100)}%`);

export default function EditTrend() {
  const [d] = useLoad(() => getJson("/insights/edit-trend"), []);
  if (!d || d.approvals === 0) return null;
  const learned = Math.min(d.edited, d.learn_target);
  const down = d.change !== null && d.change < 0;
  return (
    <section>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Drafts learning your voice</h2>
        <p data-testid="edit-learned">
          Learned from {learned} of {d.learn_target} edits.{" "}
          {d.as_written} of {d.approvals} approvals went out as written.
        </p>
        <progress value={learned} max={d.learn_target} style={{ width: "100%" }} />
        {d.recent_edit_ratio !== null ? (
          <p>
            Recent edits change {pct(d.recent_edit_ratio)} of a draft
            {d.previous_edit_ratio !== null
              ? ` (before that ${pct(d.previous_edit_ratio)}${down ? ", shrinking" : ""})`
              : ""}
            .
          </p>
        ) : (
          <p style={{ color: "var(--text-muted)" }}>Not enough approvals yet to show a trend.</p>
        )}
        <small style={{ color: "var(--text-muted)" }}>{d.note}</small>
      </div>
    </section>
  );
}
