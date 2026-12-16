import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";

import { HUBS, MODES, hubEntry, hubFor, hubsFor, modeOf, visibleTabs } from "./hubs";

const app = readFileSync(new URL("./App.jsx", import.meta.url), "utf8");
const routeIds = [...app.matchAll(/\{\s*path:\s*"[^"]+"\s*,\s*id:\s*"([\w-]+)"/g)].map((m) => m[1]);

describe("hubs", () => {
  it("puts every routed screen in exactly one hub", () => {
    for (const id of new Set(routeIds)) {
      const owners = HUBS.filter((hub) => hub.views.includes(id));
      expect(owners.map((hub) => hub.id), `screen ${id}`).toHaveLength(1);
    }
  });

  it("only groups screens that exist", () => {
    const known = new Set(routeIds);
    for (const hub of HUBS) {
      for (const view of hub.views) expect(known.has(view), `${hub.id}: ${view}`).toBe(true);
    }
  });

  it("only offers tabs for screens the hub owns", () => {
    for (const hub of HUBS) {
      for (const tab of hub.tabs) expect(hub.views).toContain(tab.view);
    }
  });

  it("derives the world from the page, so a deep link never shows the wrong sidebar", () => {
    expect(modeOf("cockpit")).toBe("jobhunt");
    expect(modeOf("review")).toBe("outreach");
    expect(modeOf("operations")).toBe("system");
    expect(modeOf("nonsense", "jobhunt")).toBe("jobhunt");
  });

  it("keeps the sidebar short: at most six entries in a world", () => {
    for (const mode of MODES) expect(hubsFor(mode.id).length).toBeLessThanOrEqual(6);
  });

  it("hides admin and operator tabs from people who may not use them", () => {
    const system = hubFor("setup");
    expect(visibleTabs(system, {})).toEqual([]);
    expect(visibleTabs(system, { mayAdminister: true }).map((t) => t.view)).toEqual([
      "setup", "operations", "settings", "admin",
    ]);
    expect(visibleTabs(system, { mayAdminister: true, isOperator: true }).pop().view).toBe("platform");
  });

  it("enters a hub at its first visible tab", () => {
    expect(hubEntry(hubFor("review"), {})).toBe("inbox");
    expect(hubEntry(hubFor("overview"), {})).toBe("overview");
  });
});
