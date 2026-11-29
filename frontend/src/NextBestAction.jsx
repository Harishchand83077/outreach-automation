// The next best action, one card at a time (ADR-099).
//
// Where to start the day, instead of reading four counters. The cards come from `rankActions`
// (a tested pure function), most urgent first; J and K move through them and each card is a link
// to the screen that does the work. **Nothing here sends, approves or spends**: it only points.
//
// Every read is one the dashboard already makes and is silent on failure: a count that could not
// be read produces no card rather than a wrong one, so an API that does not have a route yet shows
// fewer cards instead of an error.

import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";

import { Link } from "./router";
import { rankActions } from "./nextActions";
import { useLoad } from "./useLoad";

export default function NextBestAction() {
  const reduced = useReducedMotion();
  const mailboxes = useLoad("/mailboxes");
  const attention = useLoad("/admin/needs-attention");
  const replies = useLoad("/inbox/threads?folder=needs_reply&limit=50");
  const drafts = useLoad("/review/drafts?limit=1");
  const today = useLoad("/opportunities/today");
  const shortlist = useLoad("/shortlist");
  const signals = useLoad("/signals?state=new");
  const [index, setIndex] = useState(0);

  const reads = [mailboxes, attention, replies, drafts, today, shortlist, signals];
  const settled = reads.every((read) => read.asked);

  const cards = rankActions({
    reconnect: mailboxes.data
      ? (mailboxes.data.mailboxes ?? []).filter((one) => one.needs_reconnect).length
      : undefined,
    // Open critical alerts: unacknowledged and not closed by the system (ADR-098). An API that
    // has not been redeployed has no such field, and then there is simply no card.
    critical: attention.data?.critical_alerts,
    replies: replies.data ? (replies.data.threads ?? []).length : undefined,
    drafts: drafts.data?.total,
    tasks: today.data ? (today.data.tasks ?? []).length : undefined,
    shortlist: shortlist.data ? (shortlist.data.shortlist ?? []).length : undefined,
    signals: signals.data?.without_a_lead,
  });

  // The list can shrink under the cursor when a read comes back; never point past its end.
  const at = Math.min(index, Math.max(cards.length - 1, 0));
  const card = cards[at];

  useEffect(() => {
    const onKey = (event) => {
      const tag = event.target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "j") setIndex((i) => Math.min(i + 1, Math.max(cards.length - 1, 0)));
      else if (key === "k") setIndex((i) => Math.max(i - 1, 0));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!settled) return null;

  return (
    <section className="nba" aria-label="Next best action">
      {card ? (
        <>
          <div className="nba-deck">
            {cards.slice(at + 1, at + 3).map((behind, depth) => (
              <span
                key={behind.id}
                className="nba-behind"
                style={{ transform: `translateY(${(depth + 1) * 8}px) scale(${1 - (depth + 1) * 0.04})` }}
                aria-hidden="true"
              />
            ))}
            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={card.id}
                className="nba-card"
                data-tone={card.tone}
                initial={reduced ? false : { opacity: 0, x: 40, rotate: 1.5 }}
                animate={{ opacity: 1, x: 0, rotate: 0 }}
                exit={reduced ? { opacity: 0 } : { opacity: 0, x: -40, rotate: -1.5 }}
                transition={{ type: "spring", stiffness: 320, damping: 30 }}
              >
                <p className="nba-eyebrow">Next best action</p>
                <h2>{card.title}</h2>
                <p className="muted">{card.detail}</p>
                <div className="nba-actions">
                  <Link className="btn" data-variant="primary" to={card.to}>
                    Go
                  </Link>
                  <span className="nba-count" aria-live="polite">
                    {at + 1} of {cards.length}
                  </span>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setIndex(Math.max(at - 1, 0))}
                    disabled={at === 0}
                  >
                    Back <kbd>K</kbd>
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setIndex(Math.min(at + 1, cards.length - 1))}
                    disabled={at >= cards.length - 1}
                  >
                    Next <kbd>J</kbd>
                  </button>
                </div>
              </motion.div>
            </AnimatePresence>
          </div>
        </>
      ) : (
        <div className="nba-card nba-clear" data-tone="good">
          <p className="nba-eyebrow">Next best action</p>
          <h2>You are clear</h2>
          <p className="muted">Nothing is waiting on you right now. This list refreshes when you come back.</p>
        </div>
      )}
    </section>
  );
}
