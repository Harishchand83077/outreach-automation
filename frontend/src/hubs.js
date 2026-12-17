// How the screens are grouped for the person using them (ADR-117).
//
// `App.jsx` keeps one flat `nav` list that says what exists; this file says how those screens are
// grouped, which "world" each belongs to, and what order the tabs go in. It is data and three small
// functions with no React and no I/O, so the whole structure is unit-tested (hubs.test.js).
//
// Nothing here moves a URL. A hub is a *view* over screens that already have routes: the sidebar
// shows hubs, a tab strip above the screen shows the screens in the same hub.

/** The worlds. `system` is not a world you switch to; it is the engine room, always one click away. */
export const MODES = [
  { id: "outreach", label: "Outreach" },
  { id: "jobhunt", label: "Job hunt" },
];

/**
 * `views` are route ids from `ROUTES` in App.jsx. `tabs` are the ones that appear in the strip, in
 * order; any other id in `views` belongs to the hub (so the sidebar highlights it) without a tab of
 * its own, like a lead's detail page or the resume workspace.
 *
 * `needs` hides a tab from people who may not use it. It is cosmetic: the API checks the role.
 */
export const HUBS = [
  {
    id: "home", mode: "outreach", label: "Home", icon: "home",
    views: ["overview"], tabs: [],
  },
  {
    id: "discover", mode: "outreach", label: "Discover", icon: "signal",
    views: ["signals", "market", "people"],
    tabs: [
      { view: "signals", label: "Signals" },
      { view: "market", label: "Market" },
      { view: "people", label: "People to look up" },
    ],
  },
  {
    id: "campaigns", mode: "outreach", label: "Campaigns", icon: "campaign",
    views: ["campaigns", "campaign", "new", "sending"],
    tabs: [
      { view: "campaigns", label: "All campaigns" },
      { view: "campaign", label: "This campaign" },
      { view: "sending", label: "Sending" },
    ],
  },
  {
    id: "pipeline", mode: "outreach", label: "Leads", icon: "leads",
    views: ["leads", "import"],
    tabs: [
      { view: "leads", label: "Leads" },
      { view: "import", label: "Import" },
    ],
  },
  {
    id: "conversations", mode: "outreach", label: "Conversations", icon: "review",
    views: ["inbox", "review"],
    tabs: [
      { view: "inbox", label: "Inbox" },
      { view: "review", label: "Review queue", count: "review" },
    ],
  },
  {
    id: "today", mode: "jobhunt", label: "Today", icon: "review",
    views: ["today"], tabs: [],
  },
  {
    id: "matches", mode: "jobhunt", label: "Matches", icon: "sparkle",
    views: ["shortlist"], tabs: [],
  },
  {
    id: "pipeline-jobs", mode: "jobhunt", label: "Pipeline", icon: "leads",
    views: ["cockpit", "opportunities", "resume-workspace"],
    tabs: [
      { view: "cockpit", label: "Board" },
      { view: "opportunities", label: "List" },
    ],
  },
  {
    id: "interviews", mode: "jobhunt", label: "Interviews", icon: "briefcase",
    views: ["interviews"], tabs: [],
  },
  {
    id: "profile", mode: "jobhunt", label: "Profile", icon: "briefcase",
    views: ["jobhunt"], tabs: [],
  },
  {
    id: "system", mode: "system", label: "System", icon: "settings",
    views: ["setup", "operations", "settings", "admin", "platform"],
    tabs: [
      { view: "setup", label: "Setup", needs: "admin" },
      { view: "operations", label: "Operations", needs: "admin" },
      { view: "settings", label: "Settings", needs: "admin" },
      { view: "admin", label: "Team", needs: "admin" },
      { view: "platform", label: "Platform", needs: "operator" },
    ],
  },
];

/** The hub a route id belongs to, or null for an id nobody has grouped. */
export function hubFor(view) {
  return HUBS.find((hub) => hub.views.includes(view)) ?? null;
}

/** "outreach", "jobhunt" or "system" for a route id; `fallback` when it is ungrouped. */
export function modeOf(view, fallback = "outreach") {
  return hubFor(view)?.mode ?? fallback;
}

/** The hubs drawn in the sidebar for one world, in order. */
export function hubsFor(mode) {
  return HUBS.filter((hub) => hub.mode === mode);
}

/** The tabs this person may see in a hub. A one-tab strip is no strip, so callers hide it. */
export function visibleTabs(hub, { mayAdminister = false, isOperator = false } = {}) {
  if (!hub) return [];
  return hub.tabs.filter((tab) => {
    if (tab.needs === "admin") return mayAdminister;
    if (tab.needs === "operator") return isOperator;
    return true;
  });
}

/** Where a hub's sidebar entry sends you: its first visible tab, or its only screen. */
export function hubEntry(hub, who) {
  const tabs = visibleTabs(hub, who);
  return tabs[0]?.view ?? hub.views[0];
}
