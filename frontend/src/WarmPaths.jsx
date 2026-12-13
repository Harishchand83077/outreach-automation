// Warm routes to one lead (ADR-114). Reads only, sends nothing: the user copies the messages and
// sends them under their own name. Cold email stays the fallback and the screen says so.

import { getJson } from "./api";
import { CopyButton, useLoad } from "./ui";

export default function WarmPaths({ leadId }) {
  const [d] = useLoad(() => getJson(`/leads/${leadId}/warm-paths`), [leadId]);
  if (!d) return null;
  if (!d.routes.length) {
    return (
      <section>
        <h3>Warm route</h3>
        <p className="hint" data-testid="no-warm-route">
          No one you know connects to {d.company || "this company"}. Cold email is the way in.
        </p>
      </section>
    );
  }
  return (
    <section>
      <h3>Warm route</h3>
      <p className="hint">{d.note}</p>
      {d.routes.map((r) => (
        <div key={r.person.name + r.kind} className="card" style={{ marginBottom: 8 }}>
          <strong>{r.person.name}</strong>{" "}
          <span className="badge">{r.kind === "direct" ? "at the company" : "via an investor"}</span>
          <div className="hint">{r.why}</div>
          {r.source_url ? (
            <div className="hint">
              <a href={r.source_url} target="_blank" rel="noreferrer">Portfolio page</a>
            </div>
          ) : null}
          {r.notes.map((n) => <div key={n} className="hint">{n}</div>)}
          {r.person.profile_url ? (
            <a href={r.person.profile_url} target="_blank" rel="noreferrer">Open their profile</a>
          ) : null}
          <pre style={{ whiteSpace: "pre-wrap" }}>{r.ask}</pre>
          <CopyButton text={r.ask} label="Copy message" />
        </div>
      ))}
      {d.forwardable_blurb ? (
        <div className="card">
          <strong>Short note they can forward</strong>
          <pre style={{ whiteSpace: "pre-wrap" }}>{d.forwardable_blurb}</pre>
          <CopyButton text={d.forwardable_blurb} label="Copy blurb" />
        </div>
      ) : null}
    </section>
  );
}
