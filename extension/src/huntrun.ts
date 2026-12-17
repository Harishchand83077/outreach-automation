/**
 * Running Hunt mode (ADR-120, reworked ADR-124): owned by the background service worker, so it
 * keeps going with the side panel closed and the owner on another tab.
 *
 * Two ways in, both started by a press: **this page** (scroll the tab you are on, refresh up to 3
 * times) or **my plan** (open each saved search address in its own background tab, scroll it, read
 * it, close it, go to the next). Stop is a flag the page script checks every step; a Stop box is
 * also drawn on the page itself. Hard limits are constants, not settings: 3 passes on a page,
 * 150 items and 4 minutes a pass, 12 plan pages a run, 300 items a day.
 */

import type { HuntItem } from "./huntinfo";

export const MAX_PASSES = 3;
export const MAX_ITEMS_PER_PASS = 150;
export const MAX_MS_PER_PASS = 4 * 60 * 1000;
export const MAX_ITEMS_PER_DAY = 300;
export const MAX_PLAN_PAGES = 12;
const BATCH = 50;

export type Phase = "idle" | "running" | "done" | "stopped" | "error";

export interface HuntState {
  phase: Phase;
  label: string;
  pass: number;
  seen: number;
  created: number;
  duplicates: number;
  updatedAt: number;
}

export interface HuntApi {
  huntIngest(items: HuntItem[]): Promise<{ created: number; duplicates: number; skipped: number }>;
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));
const today = (): string => new Date().toISOString().slice(0, 10);

export const blank = (): HuntState => ({
  phase: "idle", label: "", pass: 0, seen: 0, created: 0, duplicates: 0, updatedAt: Date.now(),
});

export async function readState(): Promise<HuntState> {
  const got = (await chrome.storage.local.get(["hunt:state"]))["hunt:state"] as HuntState | undefined;
  return got ?? blank();
}

async function publish(state: HuntState): Promise<void> {
  state.updatedAt = Date.now();
  await chrome.storage.local.set({ "hunt:state": state });
  await chrome.action.setBadgeText({ text: state.phase === "running" ? String(state.created || "…") : "" });
  await chrome.action.setBadgeBackgroundColor({ color: "#2f6fed" });
}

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
  for (let i = 0; i < 80; i += 1) {
    const tab = await chrome.tabs.get(tabId);
    if (tab.status === "complete") return;
    await sleep(500);
  }
}

/** Sleep in short pieces: each storage read also keeps the service worker alive. */
async function pause(ms: number): Promise<boolean> {
  for (let left = ms; left > 0; left -= 3000) {
    await sleep(Math.min(3000, left));
    if ((await chrome.storage.local.get(["hunt:stop"]))["hunt:stop"]) return true;
  }
  return false;
}

async function drain(api: HuntApi, state: HuntState): Promise<void> {
  const all = await chrome.storage.local.get(null);
  for (const key of Object.keys(all).filter((k) => k.startsWith("hunt:batch:")).sort()) {
    const items = all[key] as HuntItem[];
    for (let at = 0; at < items.length; at += BATCH) {
      const left = await budgetLeft();
      if (left <= 0) break;
      const slice = items.slice(at, at + Math.min(BATCH, left));
      const result = await api.huntIngest(slice);
      state.created += result.created;
      state.duplicates += result.duplicates;
      await spend(slice.length);
    }
    await chrome.storage.local.remove(key);
  }
}

async function stopped(): Promise<boolean> {
  return Boolean((await chrome.storage.local.get(["hunt:stop"]))["hunt:stop"]);
}

/** Scroll and read one tab until its script finishes. Returns true if the owner stopped it. */
async function huntTab(api: HuntApi, tabId: number, state: HuntState): Promise<boolean> {
  await chrome.storage.local.remove("hunt:status");
  await chrome.scripting.executeScript({ target: { tabId }, files: ["hunt.js"] });
  for (;;) {
    await sleep(1500);
    await drain(api, state);
    const status = (await chrome.storage.local.get(["hunt:status"]))["hunt:status"] as
      | { state: string; seen: number }
      | undefined;
    if (status) state.label = `scanning, ${status.seen} seen on this page`;
    await publish(state);
    if (status && status.state !== "running") {
      await drain(api, state);
      return status.state === "stopped";
    }
    if (await stopped()) {
      // The page script sees the same flag; give it a moment to write its last batch.
      await sleep(2500);
      await drain(api, state);
      return true;
    }
  }
}

async function finish(state: HuntState, phase: Phase, label: string): Promise<HuntState> {
  state.phase = phase;
  state.label = label;
  await publish(state);
  return state;
}

async function begin(label: string): Promise<HuntState | null> {
  const previous = await readState();
  if (previous.phase === "running" && Date.now() - previous.updatedAt < 120000) return null;
  await chrome.storage.local.set({
    "hunt:params": { maxItems: MAX_ITEMS_PER_PASS, maxMs: MAX_MS_PER_PASS },
    "hunt:stop": false,
  });
  const state = { ...blank(), phase: "running" as Phase, label };
  await publish(state);
  return state;
}

/** The tab the owner is on: up to MAX_PASSES scrolls, refreshing between them. */
export async function startHere(api: HuntApi, tabId: number): Promise<HuntState> {
  const state = await begin("starting");
  if (!state) return readState();
  try {
    if ((await budgetLeft()) <= 0) return await finish(state, "done", "Today's limit is used up. It resets tomorrow.");
    for (let pass = 1; pass <= MAX_PASSES; pass += 1) {
      state.pass = pass;
      if (await huntTab(api, tabId, state)) return await finish(state, "stopped", "Stopped.");
      if (pass < MAX_PASSES) {
        state.label = "waiting before the next refresh";
        await publish(state);
        if (await pause(20000 + Math.random() * 20000)) return await finish(state, "stopped", "Stopped.");
        await chrome.tabs.reload(tabId);
        await waitForLoad(tabId);
        await sleep(2500);
      }
    }
    return await finish(state, "done", "Finished.");
  } catch (error) {
    return finish(state, "error", error instanceof Error ? error.message : "Hunt mode failed.");
  }
}

/** Each saved address in turn, in a background tab that is closed afterwards. */
export async function startPlan(api: HuntApi, urls: string[]): Promise<HuntState> {
  const state = await begin("starting the plan");
  if (!state) return readState();
  const pages = urls.filter((u) => /^https:\/\//i.test(u)).slice(0, MAX_PLAN_PAGES);
  try {
    if (!pages.length) return await finish(state, "error", "Your plan has no https:// addresses yet.");
    for (const [index, url] of pages.entries()) {
      if ((await budgetLeft()) <= 0) return await finish(state, "done", "Today's limit is used up.");
      state.pass = index + 1;
      state.label = `page ${index + 1} of ${pages.length}`;
      await publish(state);
      const tab = await chrome.tabs.create({ url, active: false });
      const tabId = tab.id;
      if (tabId === undefined) continue;
      try {
        await waitForLoad(tabId);
        await sleep(3000 + Math.random() * 2000);
        if (await huntTab(api, tabId, state)) return await finish(state, "stopped", "Stopped.");
      } finally {
        await chrome.tabs.remove(tabId).catch(() => undefined);
      }
      if (index < pages.length - 1 && (await pause(8000 + Math.random() * 10000))) {
        return await finish(state, "stopped", "Stopped.");
      }
    }
    return await finish(state, "done", "Plan finished.");
  } catch (error) {
    return finish(state, "error", error instanceof Error ? error.message : "Hunt mode failed.");
  }
}
