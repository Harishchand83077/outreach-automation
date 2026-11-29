// What to do next, in the order it matters (ADR-099).
//
// One pure function so the ordering is a decision with tests, not an accident of JSX. It takes the
// counts the dashboard already reads and returns the actions worth taking, most urgent first. It
// invents nothing: an input that is missing or zero produces no card, and an input that could not
// be read (`undefined`) is left out rather than guessed. Nothing here sends or approves anything;
// every action is a link to the screen that does the work.

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/**
 * @param {object} counts
 * @param {number} [counts.reconnect]  mailboxes whose Gmail connection has lapsed
 * @param {number} [counts.critical]   open critical alerts (unacknowledged, unresolved)
 * @param {number} [counts.replies]    threads waiting for an answer
 * @param {number} [counts.drafts]     drafts waiting for review
 * @param {number} [counts.tasks]      tasks due today or overdue
 * @param {number} [counts.shortlist]  postings that cleared the fit threshold
 * @param {number} [counts.signals]    companies with a new signal and nobody to write to
 * @returns {Array<{id: string, title: string, detail: string, to: string, tone: string, count: number}>}
 */
export function rankActions(counts) {
  const c = counts ?? {};
  const out = [];
  const add = (id, count, build) => {
    if (typeof count === "number" && count > 0) out.push({ id, count, ...build(count) });
  };

  add("reconnect", c.reconnect, (n) => ({
    title: `Reconnect ${plural(n, "mailbox", "mailboxes")}`,
    detail: "A lapsed Gmail connection cannot send and cannot fetch replies. Nothing moves until it is renewed.",
    to: "/sending",
    tone: "bad",
  }));
  add("critical", c.critical, (n) => ({
    title: `${plural(n, "critical alert")} still open`,
    detail: "These close by themselves when the cause clears. Look at what is still wrong.",
    to: "/operations",
    tone: "bad",
  }));
  add("replies", c.replies, (n) => ({
    title: `${plural(n, "reply", "replies")} to answer`,
    detail: "Somebody wrote back. A person gets answered before anything new goes out.",
    to: "/inbox",
    tone: "warn",
  }));
  add("drafts", c.drafts, (n) => ({
    title: `${plural(n, "draft")} to review`,
    detail: "Nothing is sent until you approve it, and the send loop re-checks the window and cap.",
    to: "/review",
    tone: "warn",
  }));
  add("tasks", c.tasks, (n) => ({
    title: `${plural(n, "task")} due`,
    detail: "Follow-ups from the jobs you are pursuing.",
    to: "/today",
    tone: "info",
  }));
  add("shortlist", c.shortlist, (n) => ({
    title: `${plural(n, "job")} on your shortlist`,
    detail: "They cleared your fit threshold. Open one to see who to contact.",
    to: "/shortlist",
    tone: "info",
  }));
  add("signals", c.signals, (n) => ({
    title: `${plural(n, "company", "companies")} hiring with nobody to write to`,
    detail: "Looking up a contact spends one of your provider credits, and only when you press it.",
    to: "/signals",
    tone: "info",
  }));

  return out;
}
