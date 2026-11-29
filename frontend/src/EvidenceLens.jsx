// The evidence lens (ADR-101): read a draft, focus a sentence, see what it rests on.
//
// Sentences that carry a cited claim are highlighted; focusing one (click, or Tab and Enter) shows
// the proof point or research hook it cites, beside the text itself. A citation that resolves to
// nothing is shown as exactly that. **It never calls a sentence unsupported** (a greeting is not a
// claim) and it never approves, rejects or edits anything: approval stays an explicit press.
// Everything is plain text; a hook's text and snippet came from a web page, so it is set as text.

import { useState } from "react";

import { sentencesWithClaims } from "./lensMatch";

export default function EvidenceLens({ body, claims }) {
  const [open, setOpen] = useState(null);
  const { sentences, unlocated } = sentencesWithClaims(body, claims);
  const cited = sentences.filter((one) => one.claim);
  if (!(claims ?? []).length) return null;

  const active = open === null ? null : sentences[open]?.claim;

  return (
    <details className="evidence lens">
      <summary>
        {`Sources behind the claims — ${cited.length} sentence${cited.length === 1 ? "" : "s"} cite one`}
      </summary>
      <div className="lens-body">
        <p className="muted">
          Highlighted sentences cite a proof point or a research finding. Select one to read what it
          rests on. A sentence that is not highlighted is not necessarily wrong, only uncited.
        </p>
        <p className="lens-text">
          {sentences.map((one, index) =>
            one.claim ? (
              <button
                key={`${index}-${one.text}`}
                type="button"
                className="lens-sentence"
                data-active={open === index ? "true" : undefined}
                data-resolved={one.claim.evidence ? "true" : "false"}
                aria-expanded={open === index}
                onClick={() => setOpen(open === index ? null : index)}
              >
                {one.text}{" "}
              </button>
            ) : (
              <span key={`${index}-${one.text}`}>{one.text} </span>
            ),
          )}
        </p>
        {active ? (
          <div className="lens-pop" role="note" data-resolved={active.evidence ? "true" : "false"}>
            {active.evidence ? (
              <>
                <strong>{active.source}</strong>
                <p>{active.evidence}</p>
                <small className="muted">Cited as {active.evidence_ref}</small>
              </>
            ) : (
              <>
                <strong>Nothing resolves for this citation</strong>
                <p className="muted">
                  The draft cites {active.evidence_ref || "no source"}, but no proof point or
                  research finding with that id exists for this campaign. Treat the sentence as
                  unsupported until you have checked it.
                </p>
              </>
            )}
          </div>
        ) : null}
        {unlocated.length ? (
          <p className="muted">
            {unlocated.length} cited claim{unlocated.length === 1 ? " is" : "s are"} not found in
            the text any more (it may have been edited).
          </p>
        ) : null}
      </div>
    </details>
  );
}
