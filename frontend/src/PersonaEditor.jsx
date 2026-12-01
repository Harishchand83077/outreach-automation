// Edit a campaign's sender persona (ADR-104). Owner only.
//
// The persona is the list of things a draft is allowed to claim about the sender, so this screen is
// shown to the workspace owner and the API refuses everyone else (it is not merely hidden). It
// edits the same stored object `PATCH /campaigns/{id}` validates: the server decides what is valid
// and says which field is wrong. Fields this form does not know about are sent back unchanged, so
// saving can never drop one. The booking link has its own control above and is left alone here.

import { useState } from "react";

import { patchJson } from "./api";

// field -> [label, kind, hint]
const FIELDS = {
  sender_name: ["Sender name", "text", "Signs every email."],
  sender_role: ["Sender role", "text"],
  full_name: ["Your name", "text"],
  headline: ["Headline", "text"],
  target_role: ["Target role", "text"],
  agency_name: ["Agency or company", "text"],
  agency_url: ["Website", "text", "A full link, https://…"],
  offer: ["Offer", "long", "One sentence on what you provide."],
  ideal_customer: ["Ideal customer", "long"],
  services: ["Services", "lines", "One per line."],
  proof_points: [
    "Proof points",
    "points",
    "The only facts an email may state about you. Remove one and new drafts stop using it; drafts already written keep their citation.",
  ],
  facts: ["Facts about you", "points", "Only things you can truthfully say."],
  goal: ["Goal", "text", 'For example "book a 20-minute call".'],
  cta_text: ["Call to action", "text"],
  tone: ["Tone", "text"],
  language: ["Language", "text"],
  avoid: ["Words and claims to avoid", "lines", "One per line."],
  signature: ["Signature", "long"],
  followup_angle: ["Follow-up angle", "long"],
  max_words: ["Maximum words per email", "number"],
  postal_address: ["Postal address", "long", "Printed in the footer."],
  links: ["Links", "lines", "One per line."],
};

// Shown even when the stored persona has not got them yet, so an outreach persona can be completed.
const OUTREACH_ORDER = [
  "sender_name",
  "sender_role",
  "agency_name",
  "agency_url",
  "offer",
  "ideal_customer",
  "services",
  "proof_points",
  "goal",
  "cta_text",
  "tone",
  "language",
  "avoid",
  "signature",
  "followup_angle",
  "max_words",
  "postal_address",
];

/** Which fields to show, in a sensible order, for either kind of campaign. Pure. */
export function fieldsFor(persona) {
  const stored = Object.keys(persona || {}).filter((key) => FIELDS[key]);
  if (persona?.kind === "job_hunt") return stored;
  return [...new Set([...OUTREACH_ORDER, ...stored])];
}

function initial(persona, key) {
  const [, kind] = FIELDS[key];
  const value = persona?.[key];
  if (kind === "lines") return (value ?? []).join("\n");
  if (kind === "points") return (value ?? []).map((p) => ({ ...p }));
  if (kind === "number") return value ?? "";
  return value ?? "";
}

/** The persona to send: everything stored, with the edited fields on top. Pure. */
export function buildPersona(persona, draft) {
  const next = { ...persona };
  for (const key of Object.keys(draft)) {
    const [, kind] = FIELDS[key];
    const value = draft[key];
    if (kind === "lines") {
      next[key] = value
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    } else if (kind === "points") {
      next[key] = value
        .filter((p) => p.text.trim())
        .map((p) => ({ ...p, text: p.text.trim() }));
    } else if (kind === "number") {
      if (value === "" || value === null) delete next[key];
      else next[key] = Number(value);
    } else if (key === "agency_url") {
      next[key] = value.trim() || null;
    } else {
      next[key] = value;
    }
  }
  return next;
}

/** The next unused citation id, `pp1`, `pp2`…. Ids are never reused within one edit. */
export function nextPointId(points) {
  const used = points.map((p) => Number(String(p.id).replace(/\D/g, "")) || 0);
  return `pp${Math.max(0, ...used) + 1}`;
}

export default function PersonaEditor({ campaignId, persona, onSaved, onError, onToast }) {
  const keys = fieldsFor(persona);
  const [draft, setDraft] = useState(() =>
    Object.fromEntries(keys.map((key) => [key, initial(persona, key)])),
  );
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);

  const set = (key, value) => setDraft((d) => ({ ...d, [key]: value }));

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await patchJson(`/campaigns/${campaignId}`, {
        json: { persona: buildPersona(persona, draft) },
      });
      onToast?.("Persona saved. It applies to drafts written from now on.");
      onSaved?.();
    } catch (err) {
      setProblem(err?.message || "The persona could not be saved.");
      onError?.(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={save} style={{ marginTop: 14 }}>
      <p className="muted">
        Only the workspace owner can change this. Drafts may claim only what is written here or
        cited from research, so keep it true.
      </p>
      {keys.map((key) => {
        const [label, kind, hint] = FIELDS[key];
        const id = `persona-${key}`;
        return (
          <div className="field" key={key}>
            <label htmlFor={id}>{label}</label>
            {kind === "long" || kind === "lines" ? (
              <textarea
                id={id}
                rows={kind === "lines" ? 4 : 3}
                value={draft[key]}
                onChange={(e) => set(key, e.target.value)}
              />
            ) : kind === "points" ? (
              <div id={id}>
                {draft[key].map((point, index) => (
                  <div className="row" key={point.id} style={{ marginBottom: 6 }}>
                    <span className="muted" style={{ minWidth: 36 }}>
                      {point.id}
                    </span>
                    <input
                      aria-label={`${label} ${point.id}`}
                      value={point.text}
                      onChange={(e) =>
                        set(
                          key,
                          draft[key].map((p, i) => (i === index ? { ...p, text: e.target.value } : p)),
                        )
                      }
                    />
                    <button
                      type="button"
                      className="btn"
                      onClick={() => set(key, draft[key].filter((_, i) => i !== index))}
                    >
                      Remove
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    set(key, [...draft[key], { id: nextPointId(draft[key]), text: "" }])
                  }
                >
                  Add one
                </button>
              </div>
            ) : (
              <input
                id={id}
                type={kind === "number" ? "number" : "text"}
                value={draft[key]}
                onChange={(e) => set(key, e.target.value)}
              />
            )}
            {hint ? <p className="hint">{hint}</p> : null}
          </div>
        );
      })}
      {problem ? (
        <p className="error" role="alert">
          {problem}
        </p>
      ) : null}
      <button type="submit" className="btn" disabled={busy}>
        {busy ? "Saving…" : "Save persona"}
      </button>
    </form>
  );
}
