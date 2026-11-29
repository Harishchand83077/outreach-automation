// Which sentences of a draft are backed by a cited source (ADR-101).
//
// A draft stores its claims as `{text, evidence_ref, evidence, source}`. This splits the body into
// sentences and marks the ones that contain a claim, so a reviewer can focus a sentence and read
// what it rests on. It is a *view of the stored citations*, not a judgement: it never says a
// sentence is unsupported (a greeting is not a claim), only which ones carry a cited source, and
// it reports claims whose text it cannot find in the body (it may have been edited since).

/** Lower-case, no punctuation, single spaces: enough to match a claim against an edited sentence. */
export function normalise(text) {
  return String(text ?? "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Short claims match too eagerly ("we" is inside everything), so they are not matched. */
const MIN_CLAIM_CHARS = 12;

export function splitSentences(body) {
  return String(body ?? "")
    .split(/(?<=[.!?])\s+|\n+/u)
    .map((part) => part.trim())
    .filter(Boolean);
}

/**
 * @returns {{sentences: Array<{text: string, claim: object|null}>, unlocated: object[]}}
 */
export function sentencesWithClaims(body, claims) {
  const usable = (claims ?? []).filter((claim) => normalise(claim.text).length >= MIN_CLAIM_CHARS);
  const matched = new Set();
  const sentences = splitSentences(body).map((text) => {
    const flat = normalise(text);
    const claim =
      usable.find((one) => {
        const needle = normalise(one.text);
        return flat.includes(needle) || (flat.length >= MIN_CLAIM_CHARS && needle.includes(flat));
      }) ?? null;
    if (claim) matched.add(claim);
    return { text, claim };
  });
  return { sentences, unlocated: (claims ?? []).filter((claim) => !matched.has(claim)) };
}
