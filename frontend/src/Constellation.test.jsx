// The Setup map draws every step as a real button, in the state it is really in, and the lens names
// what each one powers or blocks. Server rendering: no DOM needed.

import React from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import Constellation from "./Constellation";

const steps = [
  { id: "mailbox", title: "Connect a sending account", state: "attention", truth: "configured" },
  { id: "worker", title: "Background worker", state: "done", truth: "verified" },
  { id: "resume", title: "Upload your resume", state: "todo", truth: "off" },
  { id: "boards", title: "Watch job boards", state: "unknown" },
];

describe("Constellation", () => {
  it("draws a button per step with its real state in the accessible name", () => {
    const html = renderToString(<Constellation steps={steps} lens={false} onSelect={() => {}} />);

    expect(html).toContain("Connect a sending account: Needs attention");
    expect(html).toContain("Background worker: Working");
    expect(html).toContain("Upload your resume: Not set up");
    expect(html).toContain("Watch job boards: Checking");
    expect((html.match(/constellation-node/g) ?? []).length).toBeGreaterThanOrEqual(steps.length);
  });

  it("the core says how many are working, out of those it could read", () => {
    const html = renderToString(<Constellation steps={steps} onSelect={() => {}} />);
    expect(html).toContain("1/3");
  });

  it("with the lens on, a working step says what it powers and a missing one what it blocks", () => {
    const html = renderToString(<Constellation steps={steps} lens onSelect={() => {}} />);

    expect(html).toContain("Powers: Research, Drafting, Scoring");
    expect(html).toContain("Blocks: Facts, Tailored resume");
  });
});
