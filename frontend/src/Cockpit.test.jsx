// @vitest-environment jsdom
//
// The cockpit renders its lanes and cards from the two lists it loads. A smoke test, because the
// last two dashboard crashes (an undefined icon, a hook after an early return) both blanked every
// screen and neither the build nor the unit suite renders anything.

import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

vi.mock("./Galaxy", () => ({ default: () => <div data-testid="galaxy" /> }));
vi.mock("./api", () => ({
  getJson: vi.fn(async (path) => {
    if (path === "/shortlist") {
      return {
        shortlist: [
          { job_post_id: "p1", title: "Backend Engineer", company_domain: "acme.example", score: 0.8 },
        ],
      };
    }
    if (path === "/opportunities") {
      return {
        opportunities: [
          { id: "o1", job_post_id: "p2", title: "Platform Engineer", status: "applied", fit_score: 0.5 },
          { id: "o2", job_post_id: null, title: "Closed one", status: "closed" },
        ],
      };
    }
    return {};
  }),
  postJson: vi.fn(async () => ({})),
}));

import Cockpit from "./Cockpit";

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
});

let root;
afterEach(() => {
  act(() => root?.unmount());
});

describe("Cockpit", () => {
  it("draws every lane and puts each job in the lane its status names", async () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => {
      root.render(<Cockpit campaign={null} onError={() => {}} onToast={() => {}} />);
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });

    const lane = (id) => host.querySelector(`[data-column="${id}"]`);
    for (const id of ["shortlist", "prep", "applied", "talking", "offer"]) {
      expect(lane(id), id).not.toBeNull();
    }
    expect(lane("shortlist").textContent).toContain("Backend Engineer");
    expect(lane("applied").textContent).toContain("Platform Engineer");
    // A closed opportunity is not on the board.
    expect(host.textContent).not.toContain("Closed one");
  });
});
