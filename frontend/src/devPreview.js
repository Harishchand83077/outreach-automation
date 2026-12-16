// Dev-only preview: open `/?preview` on the Vite dev server to see the signed-in screens with
// made-up data and no Supabase or API. It is imported only under `import.meta.env.DEV`, so it is
// not in the production bundle, and every name and address in it is fictional (@example.com).

const camp = (id, name, status, health, l, s, r, m, b, o) => ({
  id, name, status, health,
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

const ROUTES = [
  [/^\/review\/drafts$/, { drafts: DRAFTS, total: DRAFTS.length, next_cursor: null }],
  [/^\/campaigns\/[^/]+\/leads$/, { leads: LEADS, total: LEADS.length, next_cursor: null }],
  [/^\/autonomy$/, { campaigns: [], granted: 0, note: "" }],
  [/^\/insights\//, { sent: 0, dimensions: {} }],
  [/^\/campaigns\/[^/]+\/stats$/, { leads_total: 240, leads_emailed: 118, emails_sent: 118, replied: 19, meetings_booked: 4, bounced: 2, opted_out: 1 }],
  [/^\/campaigns\/[^/]+\/activity$/, { series: SERIES }],
  [/^\/mailboxes$/, { mailboxes: [{ id: "m1", email: "hello@example.com", needs_reconnect: false }] }],
  [/^\/signals$/, { items: [], total: 0, without_a_lead: 3 }],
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
