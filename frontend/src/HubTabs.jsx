// The tab strip above a screen that shares a hub with others (ADR-117).
//
// Every tab is a real link to a real route, so middle-click, copy-link and the back button behave
// as they always did; the strip only says "these screens are one job". One screen in a hub means no
// strip at all. The selected tab is marked by a pill that slides between tabs.

import { motion } from "framer-motion";

import { Link } from "./router";
import { hubFor, visibleTabs } from "./hubs";

export default function HubTabs({ view, who, hrefFor, counts = {} }) {
  const hub = hubFor(view);
  const tabs = visibleTabs(hub, who);
  if (!hub || tabs.length < 2) return null;

  return (
    <nav className="hub-tabs" aria-label={`${hub.label} sections`}>
      <span className="hub-tabs-title">{hub.label}</span>
      <div className="hub-tabs-row" role="tablist">
        {tabs.map((tab) => {
          const active = tab.view === view || (tab.view === "campaigns" && view === "new");
          const count = tab.count ? counts[tab.count] : undefined;
          return (
            <Link
              key={tab.view}
              to={hrefFor(tab.view)}
              className="hub-tab"
              role="tab"
              aria-selected={active}
              aria-current={active ? "page" : undefined}
            >
              {active ? (
                <motion.span
                  layoutId="hub-tab-pill"
                  className="hub-tab-pill"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              ) : null}
              <span className="hub-tab-label">{tab.label}</span>
              {count ? <span className="hub-tab-count">{count}</span> : null}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
