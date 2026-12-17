import { describe, expect, it } from "vitest";

import { looksLikeHiring, pauseMs, readHunt, stepPx } from "../src/huntinfo";

const FEED = `
<div data-urn="urn:li:activity:111">
  <div class="update-components-actor">
    <a href="/in/asha-rao/?miniProfileUrn=x"><span class="update-components-actor__title">Asha Rao</span></a>
    <span class="update-components-actor__description">CTO at Acme</span>
  </div>
  <div class="update-components-text">We're hiring a Backend Engineer in Pune! Send your CV to hr@acme.example</div>
</div>
<div data-urn="urn:li:activity:222">
  <div class="update-components-text">Thrilled to share I joined Acme. #OpenToWork</div>
</div>
<div data-urn="urn:li:activity:333">
  <div class="update-components-text">Great thread on hiring practices</div>
</div>
<ul><li class="job-card-container" data-job-id="987">
  <a class="job-card-list__title" href="/jobs/view/987/?x=1">Data Engineer</a>
  <span class="job-card-container__primary-description">Globex</span>
</li></ul>`;

describe("reading a feed", () => {
  const doc = new DOMParser().parseFromString(FEED, "text/html");
  const items = readHunt(doc, "https://www.linkedin.com/feed/");

  it("keeps hiring posts and job cards and drops everything else", () => {
    expect(items.map((i) => [i.kind, i.url])).toEqual([
      ["post", "https://www.linkedin.com/feed/update/urn:li:activity:111/"],
      ["job", "https://www.linkedin.com/jobs/view/987/"],
    ]);
  });

  it("reads the poster without their tracking parameters", () => {
    expect(items[0]!.author_name).toBe("Asha Rao");
    expect(items[0]!.author_url).toBe("https://www.linkedin.com/in/asha-rao/");
    expect(items[1]!.company_name).toBe("Globex");
  });

  it("is idempotent, so a rescan after scrolling adds nothing", () => {
    expect(readHunt(doc, "https://www.linkedin.com/feed/")).toHaveLength(2);
  });
});

describe("hiring intent", () => {
  it("rejects somebody offering themselves", () => {
    expect(looksLikeHiring("I'm actively seeking a role. We are hiring? no")).toBe(false);
    expect(looksLikeHiring("Now hiring: Designer")).toBe(true);
  });
});

describe("pacing", () => {
  it("never moves faster than a person reads", () => {
    for (let i = 0; i < 200; i += 1) expect(pauseMs(Math.random)).toBeGreaterThanOrEqual(1200);
    expect(stepPx(1000, () => 0)).toBe(550);
    expect(stepPx(1000, () => 1)).toBeLessThanOrEqual(850);
  });
});
