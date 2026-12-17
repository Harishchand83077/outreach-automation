/**
 * Hunt mode's injected script (ADR-120): scrolls the page the owner is looking at, at a human
 * pace, and reports hiring posts and job cards it can see.
 *
 * Injected by the panel on a press under the optional host grant, never declared in the manifest.
 * **The only thing it does to the page is scroll it.** It never clicks, types, follows, connects
 * or messages. It stops on its own at the first of: the owner's Stop, the item cap, the time cap,
 * the bottom of the page, or the page being left. Findings leave through `chrome.storage.local`
 * (batch keys) because the panel has no channel into a page by design (tests/safety.test.ts).
 */

import { pauseMs, readHunt, stepPx } from "./huntinfo";
import type { HuntItem } from "./huntinfo";

interface Params {
  maxItems: number;
  maxMs: number;
}

const wait = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

async function run(): Promise<void> {
  const got = await chrome.storage.local.get(["hunt:params"]);
  const params = (got["hunt:params"] ?? { maxItems: 150, maxMs: 240000 }) as Params;
  const seen = new Set<string>();
  const started = Date.now();
  let batch = 0;
  let stalled = 0;
  let reason = "done";

  await chrome.storage.local.set({ "hunt:stop": false });
  for (;;) {
    const fresh: HuntItem[] = readHunt(document, location.href).filter((item) => !seen.has(item.url));
    fresh.forEach((item) => seen.add(item.url));
    if (fresh.length) {
      batch += 1;
      await chrome.storage.local.set({ [`hunt:batch:${started}:${batch}`]: fresh });
    }
    await chrome.storage.local.set({
      "hunt:status": { state: "running", seen: seen.size, elapsedMs: Date.now() - started },
    });

    const stop = (await chrome.storage.local.get(["hunt:stop"]))["hunt:stop"];
    if (stop) {
      reason = "stopped";
      break;
    }
    if (seen.size >= params.maxItems) {
      reason = "item cap";
      break;
    }
    if (Date.now() - started >= params.maxMs) {
      reason = "time cap";
      break;
    }

    const before = document.documentElement.scrollHeight;
    const top = window.scrollY;
    window.scrollBy({ top: stepPx(window.innerHeight, Math.random), behavior: "smooth" });
    await wait(pauseMs(Math.random));
    const moved = window.scrollY - top;
    stalled = moved < 4 && document.documentElement.scrollHeight === before ? stalled + 1 : 0;
    if (stalled >= 4) {
      reason = "bottom of the page";
      break;
    }
  }
  await chrome.storage.local.set({
    "hunt:status": { state: reason === "stopped" ? "stopped" : "done", seen: seen.size, reason },
  });
}

void run();
