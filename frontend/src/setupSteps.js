// What a workspace still has to connect, decided in one pure function.
//
// **Why this is not a condition inside a component.** The dashboard's suite renders nothing, so
// logic written inside JSX is logic nothing tests -- which is how a button once shipped throwing
// `ReferenceError`. The same bargain as `build.js`: the decision lives here with tests, and
// `Setup.jsx` only draws it.
//
// **Three states, and "unknown" is one of them.** A step whose request has not come back, or
// came back as an error, is `unknown` -- never `todo`. Telling somebody to connect a mailbox
// they connected yesterday because a request was slow is the "No campaign yet" defect again.
//
// **It re-derives nothing.** Every answer below is a field the API already computes -- `usable`
// from `unavailable_reason`, `configured` from the webhook row -- so this cannot drift from the
// screens that own each control. A second copy of "is this mailbox working?" here would be this
// project's signature defect in the one place whose job is to be believed.

// ---------------------------------------------------------------------------------------------
// The truth model (ADR-097). `GET /setup/health` says, per step, whether it is configured, when it
// last demonstrably worked and what is open against it. The steps above only know "a field is set",
// which is how Setup said Done for a mailbox with eleven critical expiry alerts.
//
// **It can only make a step worse, never better.** An open problem turns Done into Attention; a
// quiet health read leaves a step as it was. If `/setup/health` is missing (an API not yet
// redeployed) or failed, every step is exactly what it was before, and the extra steps below stay
// out of the summary.

/** Health entries by step id, or an empty map when the read has not come back. */
function healthById(health) {
  if (!health || !health.asked || health.failed || !health.data) return {};
  return Object.fromEntries((health.data.steps ?? []).map((entry) => [entry.id, entry]));
}

/** Put the truth on a step: a problem demotes it, and the evidence travels with it. */
function overlay(step, entry) {
  if (!entry) return step;
  const problems = entry.problems ?? [];
  if (problems.length) {
    return {
      ...step,
      state: "attention",
      detail: problems.join(" "),
      verifiedAt: entry.verified_at,
      truth: entry.state,
      // When the problem lives somewhere more specific than this step's own screen (the campaign
      // whose booking link is wrong), go there. Only an in-app path is ever followed.
      ...(typeof entry.fix_to === "string" && entry.fix_to.startsWith("/")
        ? { to: entry.fix_to, action: "Fix it" }
        : {}),
    };
  }
  return { ...step, verifiedAt: entry.verified_at, truth: entry.state };
}

const HEALTH_STEPS = [
  {
    id: "worker",
    title: "Background worker",
    why: "Researches leads, drafts, polls job boards and scores postings. If it stops, nothing moves and nothing says so.",
    to: "/operations",
    action: "Open operations",
  },
  {
    id: "pipeline",
    title: "Drafting pipeline",
    why: "Work that failed for good stops a campaign quietly: the queue says dead, the campaign says running.",
    to: "/operations",
    action: "Open operations",
  },
  {
    id: "resume",
    title: "Upload your resume",
    why: "Facts, fit scores and tailored resumes start from it. Without one you type every fact by hand.",
    to: "/job-hunt",
    action: "Upload a resume",
  },
  {
    id: "boards",
    title: "Watch job boards",
    why: "A watched Greenhouse, Lever or Ashby board is polled daily; its postings are scored by themselves.",
    to: "/job-hunt",
    action: "Watch a board",
  },
  {
    id: "threshold",
    title: "Set your fit threshold",
    why: "Postings at or above it reach your Shortlist. Until you set one the default of 60% applies.",
    to: "/shortlist",
    action: "Open Shortlist",
  },
  {
    id: "basics",
    title: "Fill in Application basics",
    why: "Name, links, notice period and pay, typed once, so forms get answers instead of 'needs you'.",
    to: "/shortlist",
    action: "Fill them in",
  },
  {
    id: "connections",
    title: "Import your LinkedIn connections",
    why: "Lets a shortlisted job show who you already know at the company. The file stays here; LinkedIn is never contacted.",
    to: "/job-hunt",
    action: "Import connections",
  },
  {
    id: "extension",
    title: "Install the browser extension",
    why: "Saves a job with its text, suggests form answers, and saves a person, all on your own click.",
    to: "/settings",
    action: "Create a token",
  },
];

/** Steps that exist only because the health read does. Marked so the summary can ignore them. */
function healthSteps(truth) {
  return HEALTH_STEPS.map((meta) => {
    const entry = truth[meta.id];
    let stateName = "unknown";
    let detail = null;
    if (entry) {
      const problems = entry.problems ?? [];
      if (problems.length) {
        stateName = "attention";
        detail = problems.join(" ");
      } else if (entry.state === "off") stateName = "todo";
      else if (entry.state === "unknown") stateName = "unknown";
      else stateName = "done";
    }
    return {
      ...meta,
      required: false,
      state: stateName,
      detail,
      verifiedAt: entry?.verified_at ?? null,
      truth: entry?.state ?? "unknown",
      fromHealth: true,
    };
  });
}

/** `done` | `todo` | `attention` | `unknown` */
function state(source, decide) {
  if (!source || !source.asked || source.failed || !source.data) return "unknown";
  return decide(source.data);
}

/**
 * @param sources Each value is a `useLoad` result: `{ data, asked, failed }`.
 * @returns Steps in the order somebody should do them. `required` steps gate sending.
 */
export function buildSteps(sources) {
  const { mailboxes, sending, contactKeys, searchKeys, booking, tokens, facts, health } =
    sources;
  const truth = healthById(health);

  const boxes = mailboxes?.data?.mailboxes ?? [];
  const lapsed = boxes.filter((box) => box.needs_reconnect).length;

  const base = [
    {
      id: "mailbox",
      required: true,
      title: "Connect a sending account",
      why: "Nothing can be sent or read without one. Each person sends from their own Gmail or Workspace address; there is no shared account.",
      to: "/sending",
      action: lapsed ? "Reconnect" : "Connect Gmail",
      state: state(mailboxes, (data) => {
        const list = data.mailboxes ?? [];
        if (list.some((box) => box.usable)) return "done";
        return list.some((box) => box.needs_reconnect) ? "attention" : "todo";
      }),
      detail: lapsed
        ? `${lapsed} connection${lapsed === 1 ? " has" : "s have"} lapsed. A lapsed account cannot send and cannot fetch replies.`
        : null,
    },
    {
      id: "send-mode",
      required: true,
      title: "Choose a send mode",
      why: "Sending starts switched off. Allowlist mode sends only to addresses you list, which is how a rehearsal is run; live is the owner's decision.",
      to: "/settings",
      action: "Open settings",
      state: state(sending, (data) =>
        data.send_mode && data.send_mode !== "disabled" ? "done" : "todo",
      ),
      detail:
        sending?.data?.send_mode === "disabled"
          ? "Sending is off, so an approved draft is logged and not sent."
          : null,
    },
    {
      id: "contact-key",
      required: false,
      title: "Add a hiring-contact provider",
      why: "Looks up who to write to at a company, on your own key and your own credits. Hunter's free plan is enough to start.",
      to: "/job-hunt",
      action: "Add a key",
      state: state(contactKeys, (data) =>
        (data.providers ?? []).some(
          (row) => row.usable && row.provider !== "mock",
        )
          ? "done"
          : "todo",
      ),
      detail: null,
    },
    {
      id: "search-key",
      required: false,
      title: "Add your own search key",
      why: "Research falls back to a free tier shared by every workspace. Your own key goes ahead of it, so your research does not depend on other people's usage.",
      to: "/sending",
      action: "Add a key",
      state: state(searchKeys, (data) =>
        (data.providers ?? []).some((row) => row.connected) ? "done" : "todo",
      ),
      detail: null,
    },
    {
      id: "booking",
      required: false,
      title: "Connect your booking tool",
      why: "Lets a booked meeting be recorded when somebody takes a slot, without anybody inferring it from a reply.",
      to: "/sending",
      action: "Set up the webhook",
      state: state(booking, (data) => (data.configured ? "done" : "todo")),
      detail:
        booking?.data?.configured && !booking.data.last_delivery_at
          ? "A secret exists, but no booking has arrived yet. If you have had bookings, check the URL was pasted into the right field."
          : null,
    },
    {
      id: "facts",
      required: false,
      title: "Write your own facts",
      why: "A tailored resume and a fit score are built only from facts you confirmed. With none, there is nothing they are allowed to say.",
      to: "/job-hunt",
      action: "Add facts",
      state: state(facts, (data) =>
        (data.facts ?? []).length > 0 ? "done" : "todo",
      ),
      detail: null,
    },
    {
      id: "connector",
      required: false,
      title: "Connect your own Claude",
      why: "Lets your own assistant read this workspace and propose drafts into the review queue. It can never send or approve.",
      to: "/settings",
      action: "Create a token",
      state: state(tokens, (data) =>
        (data.tokens ?? []).length > 0 ? "done" : "todo",
      ),
      detail: null,
    },
  ];
  return [...base.map((step) => overlay(step, truth[step.id])), ...healthSteps(truth)];
}

/** How far through the required steps we are, counting only what we actually know. */
export function progress(steps) {
  const required = steps.filter((step) => step.required);
  return {
    done: required.filter((step) => step.state === "done").length,
    total: required.length,
    // Any unknown means the summary is not yet a fact, so the screen must not state one.
    // Steps that exist only because `/setup/health` does are left out: a deployment that has not
    // got that route yet must not leave the summary on "Checking" for ever.
    known: steps
      .filter((step) => !step.fromHealth)
      .every((step) => step.state !== "unknown"),
  };
}

/** The first thing worth doing: a required step that is not done, else an optional one. */
export function nextStep(steps) {
  const open = (step) => step.state === "todo" || step.state === "attention";
  return (
    steps.find((step) => step.required && open(step)) ??
    steps.find((step) => open(step)) ??
    null
  );
}

// Steps that matter on each screen. A step not listed here will not surface on that screen.
const SCREEN_STEPS = {
  overview: ["mailbox", "send-mode"],
  sending: ["mailbox", "send-mode", "search-key", "booking"],
  inbox: ["mailbox", "send-mode"],
  jobhunt: ["contact-key", "facts", "booking", "resume", "boards", "connections"],
};

/**
 * The first open step relevant to a specific screen, or null.
 *
 * @param {string} screen - The screen id (e.g. "overview", "sending", "inbox", "jobhunt").
 * @param {object} sources - The same sources object passed to buildSteps.
 * @returns {object|null} The first open step for this screen, or null.
 */
export function nextStepFor(screen, sources) {
  const ids = SCREEN_STEPS[screen];
  if (!ids) return null;
  const steps = buildSteps(sources).filter((s) => ids.includes(s.id));
  return nextStep(steps);
}

// ---------------------------------------------------------------------------------------------
// Control-tower helpers (ADR-097, slice 2). Pure, so they are tested; Setup.jsx only draws them.

/**
 * How a step should look, from what we know about it.
 * `verified` has real evidence it works; `configured` is set up but unproven; `attention` has a
 * problem open against it; `off` is not set up; `unknown` could not be read.
 */
export function visualState(step) {
  if (step.state === "attention") return "attention";
  if (step.state === "unknown") return "unknown";
  if (step.state === "todo") return "off";
  return step.truth === "verified" ? "verified" : "configured";
}

/** Which steps belong to each goal. "both" is everything. */
const OUTREACH = [
  "mailbox",
  "send-mode",
  "worker",
  "pipeline",
  "booking",
  "contact-key",
  "search-key",
  "connector",
];
const JOB = [
  "mailbox",
  "send-mode",
  "worker",
  "pipeline",
  "resume",
  "facts",
  "boards",
  "threshold",
  "basics",
  "connections",
  "extension",
  "contact-key",
  "connector",
];

export const GOALS = [
  { id: "both", label: "Both" },
  { id: "outreach", label: "Outreach" },
  { id: "job", label: "Job switch" },
];

export function stepsForGoal(steps, goal) {
  const ids = goal === "outreach" ? OUTREACH : goal === "job" ? JOB : null;
  return ids ? steps.filter((step) => ids.includes(step.id)) : steps;
}

/** What each step powers, in the words of the screens it lights up. A static map, on purpose. */
export const UNLOCKS = {
  mailbox: ["Sending", "Inbox", "Review queue"],
  "send-mode": ["Sending"],
  worker: ["Research", "Drafting", "Scoring"],
  pipeline: ["Drafting", "Review queue"],
  booking: ["Reply workflow", "Meetings booked"],
  "contact-key": ["Find a recruiter", "Automatic lookup"],
  "search-key": ["Research"],
  facts: ["Fit scores", "Form answers"],
  resume: ["Facts", "Tailored resume"],
  boards: ["Shortlist", "Signals"],
  threshold: ["Shortlist"],
  basics: ["Form answers"],
  connections: ["Referrals"],
  extension: ["Save a job", "Form suggestions"],
  connector: ["Your own Claude"],
};

/** How many of these steps have real evidence they work, out of how many are set up at all. */
export function readiness(steps) {
  const shown = steps.filter((step) => step.state !== "unknown");
  return {
    verified: shown.filter((step) => visualState(step) === "verified").length,
    total: shown.length,
    broken: shown.filter((step) => visualState(step) === "attention").length,
  };
}
