import { describe, expect, it } from "vitest";

import { collect, pickVoice, sentences, voiceSupport } from "./voice";

const result = (transcript, isFinal) => Object.assign([{ transcript }], { isFinal });

describe("collect", () => {
  it("joins results and reports final only when every result is final", () => {
    const out = collect([result("I built", true), result("a pipeline", false)]);
    expect(out).toEqual({ text: "I built a pipeline", final: false });
    expect(collect([result("done", true)]).final).toBe(true);
  });

  it("collapses whitespace", () => {
    expect(collect([result("  a   b ", true)]).text).toBe("a b");
  });
});

describe("voiceSupport", () => {
  it("says nothing is supported when there is no browser speech API", () => {
    expect(voiceSupport()).toEqual({ listen: false, speak: false });
  });
});

describe("sentences", () => {
  it("splits so the first sentence can start at once", () => {
    expect(
      sentences(
        "Thanks for joining today. Tell me about a project you led from start to finish. What went wrong?",
      ),
    ).toEqual([
      "Thanks for joining today.",
      "Tell me about a project you led from start to finish.",
      "What went wrong?",
    ]);
  });

  it("keeps a short fragment with its neighbour", () => {
    expect(sentences("Okay. Walk me through how you would evaluate the retriever."))
      .toHaveLength(1);
  });

  it("is empty for nothing", () => {
    expect(sentences("  ")).toEqual([]);
  });
});

describe("pickVoice", () => {
  const v = (lang, localService, name) => ({ lang, localService, name });
  it("prefers a local voice in the exact language", () => {
    const voices = [v("en-US", true, "a"), v("en-IN", false, "b"), v("en-IN", true, "c")];
    expect(pickVoice(voices, "en-IN").name).toBe("c");
  });

  it("falls back to any voice of the language, then to none", () => {
    expect(pickVoice([v("en-GB", false, "x")], "en-IN").name).toBe("x");
    expect(pickVoice([v("fr-FR", true, "y")], "en-IN")).toBeNull();
  });
});
