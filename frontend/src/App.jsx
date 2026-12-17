// The dashboard, against `/api/v1`.
//
// Rebuilt again for Phase 8. The previous version was one long scroll of every section at once,
// styled with inline objects. Three things forced the change, and each one is a layout decision
// rather than a cosmetic one:
//
// **A reviewer cannot be handed a hundred drafts.** Each carries a subject, a body and its
// research hooks, so the queue pages — a few at a time, with the total still waiting, because
// "47 left" is what tells somebody whether to start now.
//
// **An operator with a thousand leads cannot scroll to find one.** Email is unique so it gets a
// search box; name, company and state get filters, and they combine as AND.
//
// **Everything is scoped to one campaign.** It sits in the bar above the content rather than
// inside each section, because choosing it changes what every screen means.
//
// Settings are behind a role, not merely a hidden button: `member` can review drafts but cannot
// change the rules underneath them, and the API refuses them too.
//
// Plain text throughout. No `dangerouslySetInnerHTML` anywhere — a draft body is a lead's name
// and a model's output, neither of which is trusted (hard rule 7).

import React, { useCallback, useEffect, useMemo, useState } from "react";

import { motion } from "framer-motion";
import { useSession } from "./Auth";
import ErrorBoundary from "./ErrorBoundary";
import { ApiUnreachable, NotAuthenticated, getJson, getVersion } from "./api";
import { Link, RouterProvider, navigate, useMatch, useRoute } from "./router";
import { signOut } from "./supabase";
import { buildMismatch } from "./build";
import { Mark, PRODUCT } from "./Brand";
import {
  Centered,
  CommandPalette,
  Icons,
  PageHeader,
  SkeletonList,
  ThemeToggle,
  statusTone,
  usePaletteShortcut,
  useTheme,
} from "./ui";
import Admin from "./Admin";
import CampaignScreen from "./Campaign";
import Campaigns from "./Campaigns";
import Consent from "./Consent";
import Import from "./Import";
import Inbox from "./Inbox";
import JobHunt from "./JobHunt";
import Landing from "./Landing";
import Leads from "./Leads";
import NewCampaign from "./NewCampaign";
import Interviews from "./Interviews";
import Opportunities from "./Opportunities";
import Operations from "./Operations";
import Overview from "./Overview";
import ResumeWorkspace from "./ResumeWorkspace";
import Today from "./Today";
import Platform from "./Platform";
import ReviewQueue from "./Review";
import Sending from "./Sending";
import Settings from "./Settings";
import Setup from "./Setup";
import Market from "./Market";
import People from "./People";
import Cockpit from "./Cockpit";
import Shortlist from "./Shortlist";
import Signals from "./Signals";
import "./app.css";
import "./chrome.css";
import "./depth.css";
import "./polish.css";
import Backdrop from "./Backdrop";
import HubTabs from "./HubTabs";
import { MODES, hubEntry, hubFor, hubsFor, modeOf, visibleTabs } from "./hubs";

const NOTHING = () => {};

export default function App() {
  return (
    <>
      <Backdrop />
      <AppRoutes />
    </>
  );
}

function AppRoutes() {
  const session = useSession();

  if (session === undefined) return <Centered>Checking your session…</Centered>;

  /* **The consent screen is outside the shell**, and outside the route table with it. A person
     arrives here by redirect from an application asking for access, and every other thing on
     the page -- a rail, a campaign picker, a review queue -- is a thing that could be mistaken
     for the decision. Signed out, they get the front door first and land back here afterwards,
     because the URL does not change while they sign in. */
  const consenting = window.location.pathname === "/oauth/authorize";
  // **The first screen anybody is ever shown.** It used to be the sign-in form alone on a grey
  // page, which is a login screen; this is a front door. The form itself is unchanged -- still a
  // magic link, still no password field anywhere in the bundle.
  if (!session) return <Landing />;
  if (consenting) return <ConsentPage />;
  return (
    <RouterProvider>
      <Dashboard session={session} />
    </RouterProvider>
  );
}

/** The consent screen with the one error rule the rest of the app uses.
 *
 * An expired session here is not a red box: it is a reason to go back to the front door, from
 * which the person returns to this same URL and the application that sent them is none the
 * wiser. */
function ConsentPage() {
  const [error, setError] = useState(null);
  const handle = (err) => {
    if (err instanceof NotAuthenticated) {
      signOut();
      return;
    }
    setError(err?.message || "Something went wrong.");
  };
  return (
    <>
      {error ? (
        <div className="banner" data-tone="bad" role="alert">
          <span>{error}</span>
        </div>
      ) : null}
      <Consent onError={handle} />
    </>
  );
}

/* ------------------------------------------------------------------ the route table

   **Order matters, and this is the one way it is easy to get wrong**: `/campaigns/new` has to
   come before `/campaigns/:id`, or "new" is read as an id and the screen asks the API for a
   campaign by that name. `router.match` returns the first pattern that fits, so the specific
   path goes above the parameterised one.

   `scoped` means the screen needs a campaign. Those keep the campaign picker in the top bar
   rather than nesting under `/campaigns/:id/...`: moving six screens under a campaign's path is
   a change to how every one of them gets its data, and this slice is about the frame. Stated
   here rather than left as a silence, because the nesting is the obvious next step. */

// Where a search hit opens. Replies live in the Inbox, postings under Job hunt.
const hitDestination = (hit) =>
  hit.kind === "reply"
    ? "/inbox"
    : hit.kind === "job_post"
      ? "/job-hunt"
      : hit.kind === "person"
        ? "/people"
        : hit.lead_id
          ? `/leads/${hit.lead_id}`
          : "/leads";

// **Module level, not a hook.** This was a `useCallback` declared after the `if (!me) return`
// early exits, so the first render (no `me` yet) ran fewer hooks than the next one and React threw
// error #310 -- the whole dashboard went blank. It uses only imports, so it needs no hook, and a
// module function is a stable identity for the palette's effect for free.
const searchWorkspace = async (needle) => {
  const body = await getJson("/search?q=" + encodeURIComponent(needle));
  return body.hits.map((hit) => ({
    id: `hit:${hit.kind}:${hit.id}`,
    group: "In your workspace",
    label: hit.title,
    hint: hit.kind.replace("_", " "),
    run: () => navigate(hitDestination(hit)),
  }));
};

const ROUTES = [
  { path: "/", id: "overview" },
  { path: "/inbox", id: "inbox" },
  { path: "/review", id: "review", scoped: true },
  { path: "/leads", id: "leads", scoped: true },
  { path: "/leads/:leadId", id: "leads", scoped: true },
  { path: "/import", id: "import", scoped: true },
  { path: "/campaigns", id: "campaigns" },
  { path: "/campaigns/new", id: "new" },
  { path: "/opportunities", id: "opportunities" },
  { path: "/opportunities/:opportunityId", id: "opportunities" },
  { path: "/interviews", id: "interviews" },
  { path: "/today", id: "today" },
  { path: "/campaigns/:campaignId", id: "campaign", scoped: true },
  { path: "/signals", id: "signals" },
  { path: "/people", id: "people" },
  { path: "/market", id: "market" },
  { path: "/cockpit", id: "cockpit" },
  { path: "/shortlist", id: "shortlist" },
  { path: "/sending", id: "sending", scoped: true },
  { path: "/job-hunt", id: "jobhunt" },
  { path: "/opportunities/:opportunityId/resume", id: "resume-workspace" },
  { path: "/operations", id: "operations" },
  { path: "/setup", id: "setup" },
  { path: "/team", id: "admin" },
  { path: "/settings", id: "settings", scoped: true },
  { path: "/platform", id: "platform" },
];

function Dashboard({ session }) {
  const [theme, toggleTheme] = useTheme();
  const [paletteOpen, setPaletteOpen] = usePaletteShortcut();
  const [me, setMe] = useState(null);
  const [error, setError] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [campaigns, setCampaigns] = useState([]);
  //: **"Empty" and "not loaded yet" are different answers and must look different.** The list
  //: starts `[]`, which is indistinguishable from "this org has no campaigns" -- so for the
  //: half-second before the fetch returned, the screen said "No campaign yet" to somebody with
  //: two campaigns. A loading state that states a falsehood is worse than a spinner.
  const [campaignsLoaded, setCampaignsLoaded] = useState(false);
  // The world the sidebar shows when the page is a control screen (which belongs to neither).
  const [lastMode, setLastMode] = useState(() => {
    try {
      return localStorage.getItem("world") === "jobhunt" ? "jobhunt" : "outreach";
    } catch {
      return "outreach";
    }
  });
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem("sidebar-collapsed") === "1"; } catch { return false; }
  });
  const [campaignId, setCampaignId] = useState(null);
  /* **The route is the state now.** `view` was a `useState`, so every screen was one
     address: no deep link, no back button, nothing to send somebody. `matched` is the first
     route in `ROUTES` whose pattern fits, and `view` is derived from it so the rest of this
     component -- the nav's `aria-current`, the error boundary's reset key -- reads exactly as
     it did. A path nobody recognises falls back to the overview rather than rendering nothing,
     because a blank screen is the one outcome a wrong URL must not produce. */
  const { path } = useRoute();
  const matched = useMatch(ROUTES);
  const view = matched?.route.id ?? "overview";
  const pageMode = modeOf(view);
  useEffect(() => {
    if (pageMode === "system") return;
    setLastMode(pageMode);
    try {
      localStorage.setItem("world", pageMode);
    } catch {
      /* no storage: the switch just forgets */
    }
  }, [pageMode]);
  const [attention, setAttention] = useState(null);
  const [queueCount, setQueueCount] = useState(null);

  const toast = useCallback((message, kind = "info") => {
    const id = Math.random().toString(36).slice(2);
    setToasts((current) => [...current, { id, message, kind }]);
    setTimeout(
      () => setToasts((current) => current.filter((t) => t.id !== id)),
      6000,
    );
  }, []);

  // One place that decides what an error means. An expired session is not something to show in a
  // red box — it is a reason to send somebody back to the sign-in screen.
  const handle = useCallback((err) => {
    if (err instanceof NotAuthenticated) {
      signOut();
      return;
    }
    setError(
      err instanceof ApiUnreachable ? err.message : String(err.message || err),
    );
  }, []);

  useEffect(() => {
    getJson("/me")
      .then(setMe)
      .catch((err) => {
        if (err instanceof NotAuthenticated) {
          signOut();
          return;
        }
        // 403 means authenticated but not a member: say so plainly rather than showing an
        // empty dashboard that looks broken.
        setError(String(err.message || err));
      });
  }, []);

  const refreshCampaigns = useCallback(() => {
    getJson("/campaigns")
      .then((data) => {
        setCampaigns(data.campaigns);
        setCampaignId((current) => current || data.campaigns[0]?.id || null);
      })
      .catch(handle)
      // Loaded means "we asked and heard back", including hearing an error -- otherwise a
      // failed fetch leaves the screen on a skeleton for ever with the real error in a banner
      // above it.
      .finally(() => setCampaignsLoaded(true));
  }, [handle]);

  const refreshAttention = useCallback(() => {
    getJson("/admin/needs-attention").then(setAttention).catch(handle);
  }, [handle]);

  // The sidebar badge is the count for the *selected* campaign, not the org, because the screen
  // it labels is campaign-scoped — a badge saying 12 above a queue showing 3 is worse than no
  // badge. `limit=1` because only `total` is wanted; the page itself is fetched by the queue.
  const refreshQueueCount = useCallback(() => {
    if (!campaignId) {
      setQueueCount(null);
      return;
    }
    getJson(`/review/drafts?campaign_id=${campaignId}&limit=1`)
      .then((data) => setQueueCount(data.total))
      .catch(handle);
  }, [campaignId, handle]);

  useEffect(() => {
    if (!me) return;
    refreshCampaigns();
    refreshAttention();
  }, [me, refreshCampaigns, refreshAttention]);

  useEffect(() => {
    if (!me) return;
    refreshQueueCount();
  }, [me, refreshQueueCount]);

  /* **A campaign in the URL is the selected campaign.** `/campaigns/:id` is a link somebody
     can send, so opening one has to switch the picker rather than show a different campaign's
     name above this one's data -- which is the mismatch that made Connect Gmail aim at the
     wrong mailbox for three phases. */
  const routeCampaignId = matched?.params.campaignId ?? null;
  useEffect(() => {
    if (routeCampaignId && routeCampaignId !== campaignId) {
      setCampaignId(routeCampaignId);
    }
  }, [routeCampaignId, campaignId]);

  const campaign = useMemo(
    () =>
      campaigns.find((row) => row.id === (routeCampaignId || campaignId)) ||
      null,
    [campaigns, campaignId, routeCampaignId],
  );

  // The gate is the API's; this only decides what to draw. A hidden button is not security, so
  // every endpoint behind these screens checks the role itself.
  const mayAdminister = me ? ["owner", "admin"].includes(me.role) : false;
  const isOwner = me?.role === "owner";

  // Which build the server is running (S17.3). **Failure is swallowed deliberately**: an API
  // old enough not to serve /version is exactly the situation this exists to explain, and a
  // toast about the check failing would be noise stacked on top of the real symptom.
  const [apiBuild, setApiBuild] = useState(null);
  useEffect(() => {
    let live = true;
    getVersion()
      .then((body) => {
        if (live) setApiBuild(body);
      })
      .catch(NOTHING);
    return () => {
      live = false;
    };
  }, []);
  const mismatch = useMemo(() => buildMismatch(apiBuild), [apiBuild]);

  // The send mode, in the frame rather than three screens deep: whether real email can leave is
  // the one fact somebody should never have to go looking for. Admins only, because the endpoint
  // is; failure is swallowed so a missing badge never becomes an error banner.
  const [sendMode, setSendMode] = useState(null);
  useEffect(() => {
    if (!mayAdminister) return undefined;
    let live = true;
    getJson("/admin/sending-config")
      .then((body) => {
        if (live) setSendMode(body.send_mode);
      })
      .catch(NOTHING);
    return () => {
      live = false;
    };
  }, [mayAdminister]);
  const isOperator = me ? me.platform_operator === true : false;

  if (error && !me) {
    return (
      <Centered>
        <PageHeader title={<>Cannot load the dashboard</>}>{error}</PageHeader>
        <button type="button" onClick={() => signOut()} className="btn">
          Sign out
        </button>
      </Centered>
    );
  }

  if (!me) {
    return (
      <div className="content" aria-busy="true">
        <div
          className="skeleton"
          style={{ height: 30, width: 220, marginBottom: 18 }}
        />
        <SkeletonList count={2} rows={4} />
      </div>
    );
  }

  /* **Three groups rather than one list of nine.** Nine items in a flat list is a list you
     read word by word; three short runs is one you scan -- and the grouping says something true,
     which is that this product has an outreach half, a job-hunt half and a set of controls.

     Every item carries a `to`, so the command palette gets the paths for free: it is built from
     this same array, which is why a screen added later appears in it without anybody
     remembering. */
  const nav = [
    { group: "Workspace" },
    { id: "overview", label: "Overview", icon: Icons.home, to: "/" },
    { id: "inbox", label: "Inbox", icon: Icons.review, to: "/inbox" },
    {
      id: "review",
      label: "Review queue",
      icon: Icons.review,
      to: "/review",
      count: queueCount ?? undefined,
    },
    { id: "leads", label: "Leads", icon: Icons.leads, to: "/leads" },
    { id: "import", label: "Import", icon: Icons.import, to: "/import" },
    { group: "Outreach" },
    { id: "campaigns", label: "Campaigns", icon: Icons.campaign, to: "/campaigns" },
    {
      id: "campaign",
      label: "Campaign",
      icon: Icons.campaign,
      to: campaignId ? `/campaigns/${campaignId}` : "/campaigns/new",
    },
    { id: "signals", label: "Signals", icon: Icons.signal, to: "/signals" },
    { id: "cockpit", label: "Pipeline board", icon: Icons.sparkle, to: "/cockpit" },
    { id: "shortlist", label: "Matches", icon: Icons.briefcase, to: "/shortlist" },
    { id: "people", label: "People to look up", icon: Icons.leads, to: "/people" },
    { id: "market", label: "Market", icon: Icons.signal, to: "/market" },
    { id: "sending", label: "Sending", icon: Icons.send, to: "/sending" },
    // The candidate half of the product (F5, F6, F9, F10, F20). Shown to everybody rather than
    // gated on the campaign's kind: the facts, the connections and the answer bank are the
    // workspace's own and are worth filling in before a job-hunt campaign exists.
    { group: "Job hunt" },
    {
      id: "jobhunt",
      label: "Your profile",
      icon: Icons.briefcase,
      to: "/job-hunt",
    },
    { id: "opportunities", label: "Pipeline list", icon: Icons.leads, to: "/opportunities" },
    { id: "interviews", label: "Interviews", icon: Icons.briefcase, to: "/interviews" },
    { id: "today", label: "Today", icon: Icons.review, to: "/today" },
    ...(mayAdminister
      ? [
          { group: "Controls" },
          // First under Controls: it is the list of what the other three still need doing.
          { id: "setup", label: "Setup", icon: Icons.check, to: "/setup" },
          { id: "admin", label: "Team", icon: Icons.people, to: "/team" },
          {
            id: "operations",
            label: "Operations",
            icon: Icons.pulse,
            to: "/operations",
          },
          {
            id: "settings",
            label: "Settings",
            icon: Icons.settings,
            to: "/settings",
          },
        ]
      : []),
    // The scope above orgs (ADR-024): granted by hand, held by almost nobody. Drawn from `/me`
    // rather than by calling the route and reading a 403, which would log an error on every
    // load for every ordinary user.
    ...(isOperator
      ? [
          {
            id: "platform",
            label: "Platform",
            icon: Icons.platform,
            to: "/platform",
          },
        ]
      : []),
  ];

  const who = me.email || session.user?.email || "";

  // Hubs are a layer over the flat `nav` above: that list says what exists, these say how it is
  // grouped. `toFor` reads the destination from `nav`, so a path is only ever written once.
  const access = { mayAdminister, isOperator };
  const systemHub = hubFor("setup");
  const systemTabs = visibleTabs(systemHub, access);
  const sidebarMode = pageMode === "system" ? lastMode : pageMode;
  const toFor = (id) => nav.find((item) => item.id === id)?.to ?? "/";

  // Every screen and every campaign, two keystrokes away. Built from the same `nav` list the
  // sidebar draws, so a screen added later appears here without anybody remembering to add it.
  const commands = [
    ...nav
      .filter((item) => item.to)
      .map((item) => ({
        id: `view:${item.id}`,
        group: "Go to",
        label: item.label,
        icon: item.icon,
        run: () => navigate(item.to),
      })),
    ...MODES.map((m) => ({
      id: `mode:${m.id}`,
      group: "Switch world",
      label: `${m.label} world`,
      icon: m.id === "jobhunt" ? Icons.briefcase : Icons.campaign,
      run: () => {
        setLastMode(m.id);
        navigate(toFor(hubEntry(hubsFor(m.id)[0], access)));
      },
    })),
    ...campaigns.map((row) => ({
      id: `campaign:${row.id}`,
      group: "Switch campaign",
      label: row.name,
      icon: Icons.campaign,
      hint: row.paused ? "paused" : row.status,
      run: () => navigate(`/campaigns/${row.id}`),
    })),
    {
      id: "action:verify-setup",
      group: "Actions",
      label: "Verify setup",
      icon: Icons.check,
      // Left as a note for the Setup screen, which consumes it once it mounts. It re-reads our own
      // stored state and calls no provider.
      run: () => {
        try {
          window.sessionStorage.setItem("setup:action", "verify");
        } catch {
          /* no storage: the screen just opens */
        }
        navigate("/setup");
      },
    },
    {
      id: "action:next-setup",
      group: "Actions",
      label: "Go to the next unfinished setup step",
      icon: Icons.check,
      run: () => {
        try {
          window.sessionStorage.setItem("setup:next", "1");
        } catch {
          /* no storage: the screen just opens */
        }
        navigate("/setup");
      },
    },
    {
      id: "action:new",
      group: "Actions",
      label: "New campaign",
      icon: Icons.plus,
      run: () => navigate("/campaigns/new"),
    },
    {
      id: "action:theme",
      group: "Actions",
      label: "Toggle light and dark",
      icon: Icons.sun,
      run: toggleTheme,
    },
  ];

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try { localStorage.setItem("sidebar-collapsed", next ? "1" : "0"); } catch {}
      return next;
    });
  };

  return (
    <div
      className="shell"
      style={sidebarCollapsed ? { gridTemplateColumns: `var(--sidebar-collapsed) minmax(0, 1fr)` } : undefined}
    >
      <nav
        className="sidebar"
        aria-label="Sections"
        data-collapsed={sidebarCollapsed ? "true" : undefined}
      >
        <Link to="/" className="brand" style={{ textDecoration: "none" }}>
          <Mark size={30} title={PRODUCT} />
          {!sidebarCollapsed && <span className="brand-name">{PRODUCT}</span>}
        </Link>

        {/* An anchor per item, not a button: a real `href` is what makes middle-click, "copy
            link" and the browser's own back button work, and those three are most of what
            "pages instead of buttons" actually means to somebody using it. */}
        {/* Two worlds and an engine room (ADR-117). The switch only changes which hubs are listed;
            it follows the page, so a deep link into the other world flips it by itself. */}
        <div className="mode-switch" role="tablist" aria-label="World">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              className="mode-pill"
              aria-selected={sidebarMode === m.id}
              onClick={() => {
                setLastMode(m.id);
                navigate(toFor(hubEntry(hubsFor(m.id)[0], access)));
              }}
            >
              {sidebarMode === m.id ? (
                <motion.span
                  layoutId="mode-pill"
                  className="mode-pill-bg"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              ) : null}
              <span className="mode-pill-label">{m.label}</span>
            </button>
          ))}
        </div>

        {hubsFor(sidebarMode).map((hub) => {
          const Icon = Icons[hub.icon];
          const count = hub.id === "conversations" ? queueCount : undefined;
          return (
            <Link
              key={hub.id}
              to={toFor(hubEntry(hub, access))}
              className="nav-item"
              aria-current={hubFor(view)?.id === hub.id ? "page" : undefined}
              title={hub.label}
            >
              <Icon className="nav-icon" size={17} />
              {hub.label}
              {count === undefined || count === null ? null : (
                <span className="count" data-zero={count === 0}>
                  {count}
                </span>
              )}
            </Link>
          );
        })}

        {systemTabs.length > 0 ? (
          <>
            <span className="nav-group-label">Engine room</span>
            <Link
              to={toFor(hubEntry(systemHub, access))}
              className="nav-item"
              aria-current={pageMode === "system" ? "page" : undefined}
              title="Setup, operations, settings, team"
            >
              <Icons.settings className="nav-icon" size={17} />
              System
              {attention?.critical_alerts > 0 ? (
                <span className="count" data-tone="bad">
                  {attention.critical_alerts}
                </span>
              ) : null}
            </Link>
          </>
        ) : null}

        <div className="sidebar-foot">
          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={toggleSidebar}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <Icons.chevron size={15} style={{ transform: sidebarCollapsed ? "rotate(0deg)" : "rotate(180deg)", transition: `transform var(--fast) var(--ease)` }} />
          </button>
          {!sidebarCollapsed && (
            <>
              <div className="sidebar-user">
                <span className="avatar" aria-hidden="true">
                  {who.slice(0, 1) || "?"}
                </span>
                {/* The role, and now the workspace it is a role *in*. `current_user` resolves one
                    membership per request, and before S18.5 it resolved an arbitrary one -- which was
                    invisible precisely because nothing on the screen named the workspace. The count
                    is shown only when there is more than one, because the common case must not grow
                    a chooser out of nowhere, and switching is not in this slice. */}
                <span className="sidebar-identity">
                  <strong title={who}>{who}</strong>
                  <span>
                    {me.role}
                    {me.org_name ? <b className="workspace"> · {me.org_name}</b> : null}
                  </span>
                  {me.workspaces && me.workspaces.length > 1 ? (
                    <span
                      className="workspace-note"
                      title={me.workspaces
                        .map((row) => `${row.name} (${row.role})`)
                        .join(", ")}
                    >
                      {`1 of ${me.workspaces.length} workspaces`}
                    </span>
                  ) : null}
                </span>
              </div>
              <button
                type="button"
                className="btn"
                data-variant="quiet"
                data-size="sm"
                style={{ width: "100%", marginTop: 6 }}
                onClick={() => signOut()}
              >
                Sign out
              </button>
            </>
          )}
          {sidebarCollapsed && (
            <div className="sidebar-user">
              <span className="avatar" aria-hidden="true" title={who}>
                {who.slice(0, 1) || "?"}
              </span>
            </div>
          )}
        </div>
      </nav>

      <div className="main">
        <div className="topbar">
          <label
            className="form-label"
            htmlFor="campaign"
            style={{ margin: 0 }}
          >
            Campaign
          </label>
          <select
            id="campaign"
            value={campaignId || ""}
            onChange={(event) => setCampaignId(event.target.value || null)}
          >
            {campaigns.length === 0 ? (
              <option value="">
                {campaignsLoaded ? "No campaigns yet" : "Loading…"}
              </option>
            ) : null}
            {campaigns.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
          </select>
          {campaign ? (
            <>
              <span className="badge" data-tone={statusTone(campaign)}>
                {campaign.paused ? "paused" : campaign.status}
              </span>
              {campaign.mailbox_id ? null : (
                <span className="badge" data-tone="warn">
                  no mailbox
                </span>
              )}
            </>
          ) : null}
          {/* What needs a person, wherever they are (ADR-117). A count that links to the screen that
              clears it, and nothing when there is nothing to do. */}
          {queueCount > 0 && view !== "review" ? (
            <Link
              to="/review"
              className="chip-attn"
              title="Drafts waiting for your decision"
            >
              <span className="chip-attn-dot" />
              {queueCount} to review
            </Link>
          ) : null}
          {/* Critical alerts nobody has acknowledged and the system has not closed (ADR-098). They
              close themselves when their cause clears, so this is a count of what is still wrong. */}
          {attention?.critical_alerts > 0 ? (
            <Link
              to="/operations"
              className="badge"
              data-tone="bad"
              title="Critical alerts that are still open. They close themselves when the cause clears."
            >
              {attention.critical_alerts} critical
            </Link>
          ) : null}
          {sendMode ? (
            <Link
              to="/settings"
              className="badge"
              data-tone={
                sendMode === "live" ? "bad" : sendMode === "allowlist" ? "warn" : "info"
              }
              title="Send mode. Click to change it in Settings."
            >
              {sendMode === "live"
                ? "LIVE: real email"
                : sendMode === "allowlist"
                  ? "Send: allowlist only"
                  : "Sending off"}
            </Link>
          ) : null}
          {/* Where you are, in the frame rather than in the page. A title alone cannot say it
              when two screens one level apart are both called Settings. */}
          <span className="crumbs">
            <Link to="/">{PRODUCT}</Link>
            {view === "overview" ? null : (
              <>
                <Icons.chevron size={13} />
                <span className="crumbs-current">
                  {nav.find((item) => item.id === view)?.label ??
                    (view === "new" ? "New campaign" : view)}
                </span>
              </>
            )}
          </span>
          <span className="spacer" />
          <button
            type="button"
            className="btn"
            data-size="sm"
            data-variant="quiet"
            onClick={() => setPaletteOpen(true)}
            title="Search (Ctrl K)"
          >
            <Icons.search size={15} />
            <span className="kbd">⌘K</span>
          </button>
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
          <Link className="btn" data-variant="brand" to="/campaigns/new">
            <Icons.plus size={15} />
            New campaign
          </Link>
        </div>

        <div className="content">
          {mismatch ? (
            <div className="banner" data-tone="warn" role="status">
              <span>
                {mismatch.apiOlder
                  ? "The server is running an older build than this page."
                  : "The server and this page are different builds."}{" "}
                A screen can ask for something the server does not yet serve, which arrives as
                a plain Not Found. Server {mismatch.api.commit}
                {mismatch.api.built_at ? ` (${mismatch.api.built_at.slice(0, 16)}Z)` : ""}, this
                page {mismatch.ui.commit}
                {mismatch.ui.built_at ? ` (${mismatch.ui.built_at.slice(0, 16)}Z)` : ""}.
              </span>
            </div>
          ) : null}
          {error ? (
            <div className="banner" data-tone="bad" role="alert">
              <span>{error}</span>
              <button
                type="button"
                className="close"
                onClick={() => setError(null)}
              >
                ×
              </button>
            </div>
          ) : null}

          {/* A render error is caught per screen. One bad field name used to blank the
              whole dashboard: no message, no nav, and nothing an operator could report. */}
          <HubTabs view={view} who={access} hrefFor={toFor} counts={{ review: queueCount }} />

          <ErrorBoundary resetKey={path} label={view}>
            <div key={view} className="screen-enter">
            {view === "overview" ? (
              <Overview onError={handle} onToast={toast} mayAdminister={mayAdminister} mayOwn={isOwner} />
            ) : view === "new" ? (
              <NewCampaign
                onError={handle}
                onToast={toast}
                onCreated={(created) => {
                  refreshCampaigns();
                  navigate(created?.id ? `/campaigns/${created.id}` : "/");
                }}
                onCancel={() => navigate("/")}
              />
            ) : !matched?.route.scoped ? (
              /* A screen that needs no campaign is rendered before the campaign gate below,
                 or Signals, Operations, Team and Platform would all be unreachable in a
                 workspace with no campaign yet -- which is every workspace on its first day. */
              view === "inbox" ? (
                <Inbox onError={handle} onToast={toast} />
              ) : view === "campaigns" ? (
                <Campaigns onError={handle} onToast={toast} />
              ) : view === "people" ? (
                <People onError={handle} onToast={toast} />
              ) : view === "market" ? (
                <Market onError={handle} onToast={toast} />
              ) : view === "cockpit" ? (
                <Cockpit campaign={campaign} onError={handle} onToast={toast} />
              ) : view === "shortlist" ? (
                <Shortlist campaign={campaign} mayAdminister={mayAdminister} onError={handle} onToast={toast} />
              ) : view === "signals" ? (
                <Signals
                  mayAdminister={mayAdminister}
                  onError={handle}
                  onToast={toast}
                />
              ) : view === "jobhunt" ? (
                <JobHunt
                  campaign={campaign}
                  mayAdminister={mayAdminister}
                  onError={handle}
                  onToast={toast}
                />
              ) : view === "resume-workspace" ? (
                <ResumeWorkspace
                  opportunityId={matched?.params.opportunityId}
                  opportunityTitle={null}
                  jobPostId={null}
                />
              ) : view === "operations" ? (
                <Operations onError={handle} onToast={toast} />
              ) : view === "setup" ? (
                <Setup campaign={campaign} onError={handle} />
              ) : view === "admin" ? (
                <Admin onError={handle} onToast={toast} />
              ) : view === "platform" ? (
                <Platform onError={handle} />
              ) : view === "opportunities" ? (
                <Opportunities />
              ) : view === "interviews" ? (
                <Interviews onToast={toast} isOwner={isOwner} />
              ) : view === "today" ? (
                <Today />
              ) : null
            ) : !campaign && !campaignsLoaded ? (
              <>
                <div
                  className="skeleton"
                  style={{ height: 30, width: 240, marginBottom: 18 }}
                />
                <SkeletonList count={2} rows={3} />
              </>
            ) : !campaign ? (
              <>
                <PageHeader title={<>No campaign yet</>}>
                  A campaign carries the sender persona and the goal, and every
                  other screen is scoped to one. Nothing can be imported,
                  researched or sent until one exists.
                </PageHeader>
                <Link
                  className="btn"
                  data-variant="brand"
                  data-size="lg"
                  to="/campaigns/new"
                >
                  Create a campaign
                </Link>
              </>
            ) : view === "review" ? (
              <ReviewQueue
                campaignId={campaign.id}
                onError={handle}
                onToast={toast}
                onChanged={() => {
                  refreshAttention();
                  refreshQueueCount();
                }}
              />
            ) : view === "leads" ? (
              <Leads
                campaignId={campaign.id}
                /* A lead is a URL now: `/leads/:leadId` opens the drawer on load, so a lead can
                   be linked to, bookmarked and reopened by the back button. The drawer itself
                   stays -- replacing the list was the thing that made comparing two leads mean
                   navigating twice and losing the scroll position both times. */
                openLeadId={matched?.params.leadId ?? null}
                onError={handle}
                onToast={toast}
              />
            ) : view === "import" ? (
              <Import
                campaignId={campaign.id}
                onError={handle}
                onToast={toast}
              />
            ) : view === "campaign" ? (
              <CampaignScreen
                campaign={campaign}
                mayAdminister={mayAdminister}
                isOwner={isOwner}
                onError={handle}
                onToast={toast}
                onChanged={(removed) => {
                  if (removed) {
                    setCampaignId(null);
                    navigate("/");
                  }
                  refreshCampaigns();
                }}
              />
            ) : view === "sending" ? (
              <Sending
                campaign={campaign}
                mayAdminister={mayAdminister}
                onError={handle}
                onToast={toast}
              />
            ) : view === "settings" ? (
              <Settings
                isOwner={me?.role === "owner"}
                campaign={campaign}
                onError={handle}
                onToast={toast}
                onChanged={refreshCampaigns}
              />
            ) : null}
            </div>
          </ErrorBoundary>
        </div>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        commands={commands}
        onSearch={searchWorkspace}
      />

      <div className="toast-host">
        {toasts.map((item) => (
          <div
            key={item.id}
            className="toast"
            data-kind={item.kind}
            role="status"
          >
            <span className="toast-icon">
              {item.kind === "success" ? (
                <Icons.check size={16} />
              ) : item.kind === "error" ? (
                <Icons.alert size={16} />
              ) : (
                <Icons.info size={16} />
              )}
            </span>
            <span>{item.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ review */
