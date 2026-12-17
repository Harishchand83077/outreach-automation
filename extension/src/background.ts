/**
 * The service worker: opens the side panel on a click, and runs Hunt mode when asked (ADR-124).
 *
 * Hunt mode is started only by a command the panel writes after the owner presses a button
 * (`hunt:cmd`, in `chrome.storage.local`: the panel has no channel into a page, by design).
 * Nothing starts on its own, on a timer, or on install.
 */

import { Client } from "./api";
import * as config from "./config";
import { startHere, startPlan } from "./huntrun";

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {
  // Older Chrome without `setPanelBehavior`: the click still opens the panel declared in the
  // manifest. Swallowed rather than logged, because a worker that throws on install is restarted
  // repeatedly by Chrome for a cosmetic failure.
});

interface Command {
  id: number;
  action: "start-here" | "start-plan" | "stop";
  tabId?: number;
}

chrome.storage.onChanged.addListener((changes, area) => {
  const change = changes["hunt:cmd"];
  if (area !== "local" || !change?.newValue) return;
  const command = change.newValue as Command;
  void (async () => {
    if (command.action === "stop") {
      await chrome.storage.local.set({ "hunt:stop": true });
      return;
    }
    const saved = await config.load();
    if (!saved.apiUrl || !saved.token) return;
    const api = new Client(saved.apiUrl, saved.token);
    if (command.action === "start-here" && command.tabId !== undefined) {
      await startHere(api, command.tabId);
    } else if (command.action === "start-plan") {
      const plan = ((await chrome.storage.local.get(["hunt:plan"]))["hunt:plan"] as string[]) ?? [];
      await startPlan(api, plan);
    }
  })();
});
