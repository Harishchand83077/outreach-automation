// A smoke test that the cockpit renders at all, with no DOM: server rendering runs every
// component's render path (so an undefined icon or a hook after an early return throws here) and
// needs no browser, which keeps it independent of the CI runner's Node version.
//
// The last two dashboard crashes blanked every screen and neither the build nor the unit suite
// rendered anything. Data loading and drag are exercised by hand; this guards the part that took
// the whole app down.

import React from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("./Galaxy", () => ({ default: () => <div data-testid="galaxy" /> }));
vi.mock("./api", () => ({
  getJson: vi.fn(async () => ({})),
  postJson: vi.fn(async () => ({})),
}));

import Cockpit from "./Cockpit";

describe("Cockpit", () => {
  it("renders the hero and all five lanes without throwing", () => {
    const html = renderToString(
      <Cockpit campaign={null} onError={() => {}} onToast={() => {}} />,
    );

    for (const id of ["shortlist", "prep", "applied", "talking", "offer"]) {
      expect(html).toContain(`data-column="${id}"`);
    }
    expect(html).toContain("Your hunt, at a glance");
    expect(html).toContain("In conversation");
  });
});
