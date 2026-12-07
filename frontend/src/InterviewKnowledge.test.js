import { describe, expect, it } from "vitest";

import { coverageLine } from "./InterviewKnowledge";

describe("coverageLine", () => {
  it("totals each role family's passages", () => {
    const rows = coverageLine({ genai_engineer: { question: 3, process: 2 } });
    expect(rows).toEqual([
      { family: "genai_engineer", total: 5, kinds: { question: 3, process: 2 } },
    ]);
  });

  it("is empty when nothing is held", () => {
    expect(coverageLine(undefined)).toEqual([]);
  });
});
