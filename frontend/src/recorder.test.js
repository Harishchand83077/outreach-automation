import { describe, expect, it } from "vitest";

import { isSpeech, shouldStop } from "./recorder";

describe("isSpeech", () => {
  it("treats a quiet room as silence and a voice as speech", () => {
    expect(isSpeech(0.01)).toBe(false);
    expect(isSpeech(0.2)).toBe(true);
  });
});

describe("shouldStop", () => {
  const base = { startedAt: 0, maxMs: 60000, quietMs: 1400 };
  it("never stops before anything was said", () => {
    expect(shouldStop({ ...base, heardSpeech: false, lastSpeechAt: 0, now: 20000 })).toBe(false);
  });
  it("stops after a pause that follows speech", () => {
    expect(shouldStop({ ...base, heardSpeech: true, lastSpeechAt: 5000, now: 6500 })).toBe(true);
    expect(shouldStop({ ...base, heardSpeech: true, lastSpeechAt: 5000, now: 6000 })).toBe(false);
  });
  it("stops at the ceiling whatever is happening", () => {
    expect(shouldStop({ ...base, heardSpeech: false, lastSpeechAt: 0, now: 60000 })).toBe(true);
  });
});
