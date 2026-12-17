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

/** A small box on the page so the owner can always see Hunt mode is running, and stop it here. */
function overlay(): { set: (text: string) => void; remove: () => void } {
  const box = document.createElement("div");
  box.setAttribute(
    "style",
    "position:fixed;right:16px;bottom:16px;z-index:2147483647;background:#111;color:#fff;" +
      "font:13px system-ui;padding:10px 12px;border-radius:10px;box-shadow:0 4px 18px #0006;" +
      "display:flex;gap:10px;align-items:center",
  );
  const text = document.createElement("span");
  const stop = document.createElement("button");
  stop.textContent = "Stop";
  stop.setAttribute("style", "background:#e5484d;color:#fff;border:0;border-radius:6px;padding:4px 10px;cursor:pointer");
  stop.addEventListener("click", () => void chrome.storage.local.set({ "hunt:stop": true }));
  box.append(text, stop);
  document.documentElement.append(box);
  return { set: (t) => (text.textContent = t), remove: () => box.remove() };
}

async function run(): Promise<void> {
  const got = await chrome.storage.local.get(["hunt:params"]);
  const params = (got["hunt:params"] ?? { maxItems: 150, maxMs: 240000 }) as Params;
  const seen = new Set<string>();
  const started = Date.now();
  let batch = 0;
  let stalled = 0;
  let reason = "done";

  const ui = overlay();
  ui.set("Hunt mode: scanning this page");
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

    ui.set(`Hunt mode: ${seen.size} found, scanning`);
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
  ui.remove();
}

void run();
