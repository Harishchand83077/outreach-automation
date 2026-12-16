// Dev-only preview: open `/?preview` on the Vite dev server to see the signed-in screens with
// made-up data and no Supabase or API. It is imported only under `import.meta.env.DEV`, so it is
// not in the production bundle, and every name and address in it is fictional (@example.com).

const SETTINGS = { send_days: [0, 1, 2, 3, 4], timezone: "Asia/Kolkata", window_start: "10:00", window_end: "17:30", daily_cap: 100, followup_after_days: 3, max_followups: 1 };

const camp = (id, name, status, health, l, s, r, m, b, o) => ({
  id, name, status, health, settings: SETTINGS,
  leads_total: l, emails_sent: s, replied: r, meetings_booked: m, bounced: b, opted_out: o,
});

const CAMPAIGNS = [
  camp("c1", "Seed-stage SaaS founders", "running", "good", 240, 118, 19, 4, 2, 1),
  camp("c2", "Fintech CTOs, Bengaluru", "paused", "fair", 120, 64, 5, 1, 3, 2),
  camp("c3", "Dev-tool founders", "draft", "insufficient", 60, 0, 0, 0, 0, 0),
];

const SERIES = Array.from({ length: 21 }, (_, i) => ({
  day: `2026-11-${String(i + 1).padStart(2, "0")}`,
  date: `2026-11-${String(i + 1).padStart(2, "0")}`,
  sent: 8 + ((i * 7) % 19),
  replies: (i * 3) % 5,
}));

const PEOPLE = [
  ["Asha Rao", "Lumen Pay", "new"], ["Vikram Shah", "Cartly", "drafted"], ["Neha Iyer", "Stackfold", "approved"],
  ["Rohan Mehta", "Pixelhive", "sent"], ["Isha Nair", "Quillbase", "replied"], ["Karan Verma", "Fleetly", "sent"],
  ["Meera Joshi", "Beacon Labs", "meeting_booked"], ["Arjun Das", "Orbit HQ", "researching"],
];
const LEADS = PEOPLE.map(([n, c, state], i) => ({
  id: `l${i}`, email: `${n.split(" ")[0].toLowerCase()}@example.com`, full_name: n, company_name: c,
  state, paused: i === 5, next_action_at: i % 2 ? "2026-12-18T05:30:00Z" : null,
}));
const DRAFTS = PEOPLE.slice(0, 5).map(([n, c], i) => ({
  draft_id: `d${i}`, kind: i === 4 ? "reply" : "first", version: 1, status: i === 2 ? "validation_failed" : "pending",
  subject: `Quick idea for ${c}`,
  body: `Hi ${n.split(" ")[0]},

I read that ${c} opened three engineering roles this month, which usually means the roadmap is moving faster than the team.

We build web and mobile products for early-stage teams and could take a scoped piece off your plate. Worth a 20-minute call this week?

Thanks,
Sanket`,
  lead: { full_name: n, email: `${n.split(" ")[0].toLowerCase()}@example.com`, company_name: c },
  claims: [], evidence: [],
}));

const THREADS = PEOPLE.slice(0, 6).map(([n, c], i) => ({
  lead_id: `l${i}`, lead_name: n, company: c, email: `${n.split(" ")[0].toLowerCase()}@example.com`,
  folder: ["needs_reply", "interested", "drafts_waiting", "meeting_booked", "needs_reply", "out_of_office"][i],
  has_pending_draft: i % 3 === 0, last_activity_at: `2026-12-1${i}T09:${10 + i}:00Z`,
  snippet: "Thanks for reaching out, this looks interesting. Can we talk next week?",
}));
const OPPS = [
  ["Senior Frontend Engineer", "lumenpay.example", "saved", 82], ["Staff Backend Engineer", "cartly.example", "preparing", 74],
  ["Full-stack Developer", "stackfold.example", "applied", 68], ["Product Engineer", "pixelhive.example", "talking", 91],
  ["Platform Engineer", "fleetly.example", "ready", 77], ["Mobile Engineer", "beacon.example", "offer", 88],
].map(([title, d, status, s], i) => ({ id: `o${i}`, job_post_id: `p${i}`, title, company_domain: d, status, fit_score: s }));

const DAYS = ["Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"].map((weekday, i) => ({
  weekday, date: `2026-12-${17 + i}`, sends: !["Sat", "Sun"].includes(weekday), used: 20 + i * 5, cap: 100,
}));

const NOW = "2026-12-17T01:00:00Z";
const MORE = [
  [/^\/suppressions$/, { suppressions: [], items: [], total: 0 }],
  [/^\/oauth\/clients$/, { clients: [] }],
  [/^\/profile\/basics$/, { basics: {}, fields: [], note: "" }],
  [/^\/signals$/, { signals: [
    { id: "g1", company_domain: "lumenpay.example", kind: "hiring_burst", summary: "3 new engineering roles this week", created_at: NOW, why: "A hiring burst means the roadmap is outrunning the team.", has_lead: true },
    { id: "g2", company_domain: "cartly.example", kind: "funding", summary: "Raised a seed round", created_at: NOW, why: "Fresh funding usually buys outside help.", has_lead: false } ], without_a_lead: 1 }],
  [/^\/watchlist$/, { watchlist: [{ id: "w1", domain: "lumenpay.example", note: "" }], source_terms: [], sources: [], note: "", page_note: "" }],
  [/^\/autopilot\/settings$/, { fit_threshold: 60, auto_score: true, auto_lookup: false, auto_lookups_per_day: 5, auto_campaign_id: null }],
  [/^\/job-posts$/, { job_posts: [] }],
  [/^\/watched-boards$/, { watched_boards: [], sources: ["greenhouse", "lever", "ashby"] }],
  [/^\/profile\/facts$/, { facts: [], kinds: [], note: "" }],
  [/^\/profile\/answers$/, { answers: [] }],
  [/^\/resume-versions$/, { versions: [], note: "" }],
  [/^\/applications$/, { applications: [], statuses: [] }],
  [/^\/connections$/, { connections: 0 }],
  [/^\/contact-candidates$/, { contact_candidates: [] }],
  [/^\/(provider-keys|search-keys|mcp-tokens)$/, { keys: [], tokens: [], providers: [], daily_lookup_budget: 5, used_today: 0 }],
  [/^\/admin\/worker$/, { running: true, detail: "", seen_seconds_ago: 4, started_at: NOW, worker_id: "worker-1" }],
  [/^\/admin\/alerts$/, { alerts: [
    { id: "a1", kind: "bounce_rate", severity: "warning", message: "Bounce rate 4.1% over 48 sends", created_at: NOW, acked_at: null } ] }],
  [/^\/admin\/dead-jobs$/, { jobs: [] }],
  [/^\/admin\/lessons$/, { approved: [], proposed: [], note: "" }],
  [/^\/admin\/usage$/, { today: [{ provider: "groq", model: "llama", calls: 42, tokens: 51000 }], resets_in_hours: 6 }],
  [/^\/admin\/sending-config$/, { send_mode: "allowlist", source: "org", set_by: "founder@example.com", set_at: NOW, environment_default: "disabled", sending_accounts: ["hello@example.com"], allowlist: [], send_allowlist: [], smtp_host: "smtp.example.com", smtp_port: 587, environment: "production", editable: true }],
  [/^\/team$/, { members: [{ id: "u1", email: "founder@example.com", role: "owner" }, { id: "u2", email: "ops@example.com", role: "admin" }], invitations: [] }],
  [/^\/admin\/overview$/, { totals: { members: 2, invited: 0, mailboxes: 1, connected: 1, needs_reconnect: 0 }, workspace: { name: "Arkvane" }, google_test_users: { required_while_unpublished: false, note: "", console_url: "https://console.cloud.google.com" }, usage: { llm_calls_24h: 120, llm_tokens_24h: 51000, llm_failures_24h: 1, search_credits_30d: 14, search_budget: 100 }, mailboxes: [{ id: "m1", from_email: "hello@example.com", status: "ok" }], people: [{ id: "u1", email: "founder@example.com", role: "owner", last_sign_in_at: NOW }], invited: [] }],
  [/^\/platform\/overview$/, { workspaces: [{ id: "o1", name: "Arkvane", members: 2, mailboxes: 1, created_at: "2026-10-01T00:00:00Z" }], totals: { workspaces: 1, members: 2, mailboxes: 1, mailboxes_connected: 1, emails_sent: 182, leads: 420 }, health: { workspaces_with_no_working_mailbox: [], worker_seen_seconds_ago: 4 }, usage: { llm_calls_24h: 120, llm_tokens_24h: 51000, llm_failures_24h: 1, search_credits_30d: 14, search_budget: 100 }, deployment: { max_orgs: 5 } }],
];

const ROUTES = [
  ...MORE,
  [/^\/setup\/send-forecast$/, { days: DAYS, would_send_local: "Mon 10:12", timezone: "Asia/Kolkata", waited_for: [],
    in_window_at: "10:12", window_start: "10:00", window_end: "17:30", cap_today: 100, sent_today: 24, mailbox: { email: "hello@example.com" }, gates: [] }],
  [/^\/campaigns\/[^/]+\/experiment$/, { active: false, arms: [], variants: [], experiment: null }],
  [/^\/campaigns\/[^/]+\/funnel$/, { note: "Counted from the record.", buckets: [
    { key: "a", label: "Hiring signal", sent: 42, settled: 30, pending: 6, censored: 22, encouraging: 8, encouraging_rate: 0.27 },
    { key: "b", label: "Funding news", sent: 31, settled: 24, pending: 4, censored: 19, encouraging: 5, encouraging_rate: 0.21 } ] }],
  [/^\/campaigns\/[^/]+\/(attachment|mailboxes)$/, { attachment: null, mailboxes: [] }],
  [/^\/inbox\/threads$/, { threads: THREADS, total: THREADS.length, next_cursor: null }],
  [/^\/opportunities$/, { opportunities: OPPS }],
  [/^\/shortlist$/, { shortlist: [
    { job_post_id: "s1", title: "React Engineer", company_domain: "quillbase.example", score: 86 },
    { job_post_id: "s2", title: "Node Engineer", company_domain: "orbit.example", score: 71 } ] }],
  [/^\/setup\/health$/, { steps: [
    { id: "worker", state: "ok", verified_at: "2026-12-17T01:00:00Z", problems: [] },
    { id: "pipeline", state: "ok", problems: [] } ] }],
  [/^\/booking-webhook$/, { configured: false }],
  [/^\/campaigns\/[^/]+$/, { ...CAMPAIGNS[0], blockers: [], persona: {}, settings: SETTINGS }],
  [/^\/review\/drafts$/, { drafts: DRAFTS, total: DRAFTS.length, next_cursor: null }],
  [/^\/campaigns\/[^/]+\/leads$/, { leads: LEADS, total: LEADS.length, next_cursor: null }],
  [/^\/autonomy$/, { campaigns: [], granted: 0, note: "" }],
  [/^\/insights\//, { sent: 0, dimensions: {} }],
  [/^\/campaigns\/[^/]+\/stats$/, { leads_total: 240, leads_emailed: 118, emails_sent: 118, replied: 19, meetings_booked: 4, bounced: 2, opted_out: 1 }],
  [/^\/campaigns\/[^/]+\/activity$/, { series: SERIES }],
  [/^\/mailboxes$/, { mailboxes: [{ id: "m1", email: "hello@example.com", needs_reconnect: false }] }],
  [/^\/me$/, { email: "founder@example.com", role: "owner", org_name: "Arkvane", workspaces: [], platform_operator: false }],
  [/^\/campaigns$/, { campaigns: CAMPAIGNS }],
  [/^\/campaigns\/overview/, { campaigns: CAMPAIGNS }],
  [/^\/admin\/needs-attention/, { items: [], total: 0 }],
];

if (import.meta.env.DEV) {
  window.__PREVIEW__ = true;
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const at = url.indexOf("/api/v1");
    if (at < 0) return real(input, init);
    const path = url.slice(at + 7);
    const hit = ROUTES.find(([re]) => re.test(path.split("?")[0]));
    const body = hit ? hit[1] : { items: [], total: 0 };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };
}
