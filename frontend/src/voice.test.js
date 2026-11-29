import { describe, expect, it } from "vitest";

import { collect, voiceSupport } from "./voice";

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
