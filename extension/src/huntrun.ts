/**
 * Running Hunt mode from the panel (ADR-120): the owner presses Start, and stays in charge.
 *
 * Each pass injects `hunt.js` into the tab the owner is on, forwards what it finds to the API in
 * batches of at most 50, then, if passes remain, waits a human-sized while, reloads the tab and
 * goes again. **Stop** sets a flag the page script checks between scrolls. Hard limits live here
 * and in `hunt.ts`: 3 passes, 150 items and 4 minutes a pass, 300 items a day. They are constants
 * rather than settings on purpose: a limit that a toggle can lift is a suggestion.
 */

import type { HuntItem } from "./huntinfo";

export const MAX_PASSES = 3;
export const MAX_ITEMS_PER_PASS = 150;
export const MAX_MS_PER_PASS = 4 * 60 * 1000;
export const MAX_ITEMS_PER_DAY = 300;
const BATCH = 50;

export interface HuntTotals {
  pass: number;
  seen: number;
  created: number;
  duplicates: number;
  state: "idle" | "running" | "done" | "stopped" | "budget";
  note: string;
}

export interface HuntApi {
  huntIngest(items: HuntItem[]): Promise<{ created: number; duplicates: number; skipped: number }>;
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));
const today = (): string => new Date().toISOString().slice(0, 10);

/** Items still allowed today, from a count kept in this browser only. */
export async function budgetLeft(): Promise<number> {
  const got = (await chrome.storage.local.get(["hunt:day"]))["hunt:day"] as
    | { date: string; count: number }
    | undefined;
  return Math.max(0, MAX_ITEMS_PER_DAY - (got && got.date === today() ? got.count : 0));
}

async function spend(count: number): Promise<void> {
  const got = (await chrome.storage.local.get(["hunt:day"]))["hunt:day"] as
    | { date: string; count: number }
    | undefined;
  const base = got && got.date === today() ? got.count : 0;
  await chrome.storage.local.set({ "hunt:day": { date: today(), count: base + count } });
}

async function waitForLoad(tabId: number): Promise<void> {
  for (let i = 0; i < 60; i += 1) {
    const tab = await chrome.tabs.get(tabId);
    if (tab.status === "complete") return;
    await sleep(500);
  }
}

/** Drain every batch key the page script has written, send it, and delete it. */
async function drain(api: HuntApi, totals: HuntTotals): Promise<void> {
  const all = await chrome.storage.local.get(null);
  for (const key of Object.keys(all).filter((k) => k.startsWith("hunt:batch:")).sort()) {
    const items = all[key] as HuntItem[];
    for (let at = 0; at < items.length; at += BATCH) {
      const left = await budgetLeft();
      if (left <= 0) {
        totals.state = "budget";
        break;
      }
      const slice = items.slice(at, at + Math.min(BATCH, left));
      const result = await api.huntIngest(slice);
      totals.created += result.created;
      totals.duplicates += result.duplicates;
      await spend(slice.length);
    }
    await chrome.storage.local.remove(key);
  }
}

export async function stopHunt(): Promise<void> {
  await chrome.storage.local.set({ "hunt:stop": true });
}

/** Runs up to `MAX_PASSES` passes on one tab. Resolves with the totals when finished or stopped. */
export async function startHunt(
  api: HuntApi,
  tabId: number,
  onUpdate: (totals: HuntTotals) => void,
): Promise<HuntTotals> {
  const totals: HuntTotals = { pass: 0, seen: 0, created: 0, duplicates: 0, state: "running", note: "" };
  if ((await budgetLeft()) <= 0) {
    totals.state = "budget";
    totals.note = "Today's limit of items is used up. It resets tomorrow.";
    onUpdate(totals);
    return totals;
  }
  await chrome.storage.local.set({
    "hunt:params": { maxItems: MAX_ITEMS_PER_PASS, maxMs: MAX_MS_PER_PASS },
    "hunt:stop": false,
  });
  for (let pass = 1; pass <= MAX_PASSES && totals.state === "running"; pass += 1) {
    totals.pass = pass;
    await chrome.storage.local.remove("hunt:status");
    await chrome.scripting.executeScript({ target: { tabId }, files: ["hunt.js"] });
    for (;;) {
      await sleep(1500);
      await drain(api, totals);
      const status = (await chrome.storage.local.get(["hunt:status"]))["hunt:status"] as
        | { state: string; seen: number; reason?: string }
        | undefined;
      if (status) totals.seen = Math.max(totals.seen, status.seen);
      onUpdate(totals);
      if (totals.state !== "running") break;
      if (status && status.state !== "running") {
        await drain(api, totals);
        if (status.state === "stopped") totals.state = "stopped";
        break;
      }
    }
    if (totals.state !== "running") break;
    if (pass < MAX_PASSES) {
      totals.note = "Waiting before the next refresh.";
      onUpdate(totals);
      await sleep(20000 + Math.random() * 20000);
      const stopped = (await chrome.storage.local.get(["hunt:stop"]))["hunt:stop"];
      if (stopped) {
        totals.state = "stopped";
        break;
      }
      await chrome.tabs.reload(tabId);
      await waitForLoad(tabId);
      await sleep(2500);
      totals.note = "";
    }
  }
  if (totals.state === "running") totals.state = "done";
  onUpdate(totals);
  return totals;
}
