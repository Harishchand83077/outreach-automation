import { describe, expect, it } from "vitest";

import { buildPersona, fieldsFor, nextPointId } from "./PersonaEditor";

const persona = {
  sender_name: "Asha Rao",
  agency_name: "Arkvane",
  booking_url: "https://cal.com/asha/intro",
  services: ["Web apps"],
  proof_points: [{ id: "pp1", text: "Shipped 12 products" }],
  mystery_field: { keep: true },
};

describe("fieldsFor", () => {
  it("offers the full outreach set even when the stored persona is sparse", () => {
    expect(fieldsFor({ sender_name: "A" })).toContain("proof_points");
  });

  it("only offers fields a job-hunt profile already has", () => {
    const keys = fieldsFor({ kind: "job_hunt", full_name: "A", facts: [] });
    expect(keys).toEqual(["full_name", "facts"]);
  });
});

describe("buildPersona", () => {
  it("keeps every field it was not asked to change, including unknown ones", () => {
    const out = buildPersona(persona, { sender_name: "Asha R." });
    expect(out.sender_name).toBe("Asha R.");
    expect(out.booking_url).toBe(persona.booking_url);
    expect(out.mystery_field).toEqual({ keep: true });
  });

  it("turns lines into a trimmed list without blanks", () => {
    expect(buildPersona(persona, { services: " A \n\n B " }).services).toEqual(["A", "B"]);
  });

  it("drops empty proof points and keeps ids of the rest", () => {
    const out = buildPersona(persona, {
      proof_points: [
        { id: "pp1", text: " Shipped 12 products " },
        { id: "pp2", text: "  " },
      ],
    });
    expect(out.proof_points).toEqual([{ id: "pp1", text: "Shipped 12 products" }]);
  });

  it("sends a blank website as null and a blank number as absent", () => {
    const out = buildPersona({ ...persona, max_words: 120 }, { agency_url: " ", max_words: "" });
    expect(out.agency_url).toBeNull();
    expect("max_words" in out).toBe(false);
  });
});

describe("nextPointId", () => {
  it("never reuses an id", () => {
    expect(nextPointId([{ id: "pp1" }, { id: "pp4" }])).toBe("pp5");
    expect(nextPointId([])).toBe("pp1");
  });
});
