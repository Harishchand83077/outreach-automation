/**
 * Filling a form (ADR-087): plain empty text controls get the answer, nothing else is touched.
 */

import { describe, expect, it } from "vitest";

import { fillForm } from "../src/fillform";

function page(html: string): Document {
  return new DOMParser().parseFromString(`<form>${html}</form>`, "text/html");
}

const URL = "https://boards.example.com/apply";

describe("fillForm", () => {
  it("fills an empty text field and a textarea and reports them", () => {
    const doc = page(`
      <label for="a">Email</label><input id="a" type="email">
      <label for="b">Notice period</label><textarea id="b"></textarea>`);
    const report = fillForm(doc, URL, [
      { key: "Email", answer: "h@example.com" },
      { key: "Notice period", answer: "30 days" },
    ]);

    expect(report.filled).toEqual(["Email", "Notice period"]);
    expect((doc.getElementById("a") as HTMLInputElement).value).toBe("h@example.com");
    expect((doc.getElementById("b") as HTMLTextAreaElement).value).toBe("30 days");
  });

  it("never overwrites what the person already typed", () => {
    const doc = page(`<label for="a">Email</label><input id="a" type="email" value="mine@x.com">`);
    const report = fillForm(doc, URL, [{ key: "Email", answer: "other@x.com" }]);

    expect(report.filled).toEqual([]);
    expect(report.skipped[0]?.reason).toBe("already has text");
    expect((doc.getElementById("a") as HTMLInputElement).value).toBe("mine@x.com");
  });

  it("leaves checkboxes, files, passwords and sensitive questions alone", () => {
    const doc = page(`
      <label for="c">I agree to the terms</label><input id="c" type="checkbox">
      <label for="f">Resume</label><input id="f" type="file">
      <label for="p">Password</label><input id="p" type="password">
      <label for="n">Card number</label><input id="n" type="text">`);
    const report = fillForm(doc, URL, [
      { key: "I agree to the terms", answer: "yes" },
      { key: "Resume", answer: "cv.pdf" },
      { key: "Password", answer: "x" },
      { key: "Card number", answer: "4111" },
    ]);

    expect(report.filled).toEqual([]);
    expect(report.skipped).toHaveLength(4);
    expect((doc.getElementById("n") as HTMLInputElement).value).toBe("");
    expect((doc.getElementById("c") as HTMLInputElement).checked).toBe(false);
  });

  it("picks a select option only on an exact match", () => {
    const doc = page(`
      <label for="s">Open to relocating?</label>
      <select id="s"><option value="">Choose</option><option value="y">Yes</option><option value="n">No</option></select>`);

    expect(fillForm(doc, URL, [{ key: "Open to relocating?", answer: "Yes" }]).filled).toEqual([
      "Open to relocating?",
    ]);
    expect((doc.getElementById("s") as HTMLSelectElement).value).toBe("y");
    expect(
      fillForm(doc, URL, [{ key: "Open to relocating?", answer: "Maybe" }]).skipped.length,
    ).toBe(1);
  });

  it("says when a field has gone", () => {
    const report = fillForm(page(""), URL, [{ key: "Email", answer: "a@b.c" }]);
    expect(report.skipped[0]?.reason).toBe("the field is no longer on the page");
  });
});
