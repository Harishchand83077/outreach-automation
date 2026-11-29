import { describe, expect, it } from "vitest";

import { rankActions } from "./nextActions";

const ids = (counts) => rankActions(counts).map((one) => one.id);

describe("rankActions", () => {
  it("puts what stops everything first and what is optional last", () => {
    expect(
      ids({ reconnect: 1, critical: 2, replies: 3, drafts: 4, tasks: 5, shortlist: 6, signals: 7 }),
    ).toEqual(["reconnect", "critical", "replies", "drafts", "tasks", "shortlist", "signals"]);
  });

  it("answers people before sending anything new", () => {
    const order = ids({ drafts: 5, replies: 1 });
    expect(order.indexOf("replies")).toBeLessThan(order.indexOf("drafts"));
  });

  it("makes no card for zero, missing or unreadable counts", () => {
    expect(rankActions({})).toEqual([]);
    expect(rankActions(undefined)).toEqual([]);
    expect(ids({ drafts: 0, replies: undefined, tasks: null })).toEqual([]);
  });

  it("words one and many correctly and links to the screen that does the work", () => {
    const [one] = rankActions({ replies: 1 });
    expect(one.title).toBe("1 reply to answer");
    expect(one.to).toBe("/inbox");
    const [many] = rankActions({ drafts: 3 });
    expect(many.title).toBe("3 drafts to review");
    expect(many.to).toBe("/review");
  });

  it("never offers an action that sends or approves: every one is a link", () => {
    for (const card of rankActions({ reconnect: 1, critical: 1, replies: 1, drafts: 1, tasks: 1, shortlist: 1, signals: 1 })) {
      expect(card.to.startsWith("/")).toBe(true);
      expect(card).not.toHaveProperty("run");
    }
  });
});
