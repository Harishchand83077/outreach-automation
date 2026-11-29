import { describe, expect, it } from "vitest";

import { normalise, sentencesWithClaims, splitSentences } from "./lensMatch";

const claim = (text, ref = "pp1", evidence = "proof") => ({
  text,
  evidence_ref: ref,
  evidence,
  source: "your proof point",
});

describe("splitSentences", () => {
  it("splits on sentence ends and line breaks, dropping blanks", () => {
    expect(splitSentences("Hi Asha,\n\nWe rebuilt a pipeline. It was fast! Worth a chat?")).toEqual([
      "Hi Asha,",
      "We rebuilt a pipeline.",
      "It was fast!",
      "Worth a chat?",
    ]);
  });
});

describe("sentencesWithClaims", () => {
  it("marks the sentence that carries a claim, and only that one", () => {
    const body = "Hi Asha,\nWe rebuilt a payments pipeline at 3x throughput. Worth a chat?";
    const { sentences } = sentencesWithClaims(body, [claim("We rebuilt a payments pipeline at 3x throughput")]);

    expect(sentences.map((s) => Boolean(s.claim))).toEqual([false, true, false]);
    expect(sentences[1].claim.evidence_ref).toBe("pp1");
  });

  it("matches despite punctuation and case, since the body may have been edited", () => {
    const { sentences } = sentencesWithClaims("WE REBUILT a payments-pipeline, at 3x throughput!", [
      claim("we rebuilt a payments pipeline at 3x throughput"),
    ]);
    expect(sentences[0].claim).not.toBeNull();
  });

  it("reports a claim it cannot find in the body instead of hiding it", () => {
    const missing = claim("We cut cloud costs by forty percent last year", "pp2");
    const { unlocated } = sentencesWithClaims("Hi there. Different text entirely.", [missing]);
    expect(unlocated).toEqual([missing]);
  });

  it("never matches on a very short claim, which would light up everything", () => {
    const { sentences } = sentencesWithClaims("We did this. We did that.", [claim("We did")]);
    expect(sentences.every((s) => s.claim === null)).toBe(true);
  });

  it("is harmless with no claims or no body", () => {
    expect(sentencesWithClaims("", undefined)).toEqual({ sentences: [], unlocated: [] });
    expect(sentencesWithClaims("Just text.", []).sentences[0].claim).toBeNull();
  });

  it("never calls a sentence unsupported: it only marks the ones that cite a source", () => {
    const { sentences } = sentencesWithClaims("Thanks for your time.", [claim("We rebuilt a payments pipeline")]);
    expect(sentences[0]).toEqual({ text: "Thanks for your time.", claim: null });
  });
});

describe("normalise", () => {
  it("collapses case, punctuation and whitespace", () => {
    expect(normalise("  Hello,   WORLD! ")).toBe("hello world");
  });
});
