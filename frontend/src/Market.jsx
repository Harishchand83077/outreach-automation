// The market (ADR-123): who raised money, who is laying off, who is hiring, read once a day from
// public feeds. **Nothing here sends or fetches.** Watching a company hands it to the existing
// signals and job flow. Items are ranked by how well they match your profile facts; a match is
// researched by the worker (the company's own site, its careers page, any Greenhouse, Lever or Ashby
// board), and a board it finds is watched, so its postings are scored on Matches (ADR-126).

import { useState } from "react";

import { postJson } from "./api";
import { useLoad } from "./useLoad";
import { Empty, Icons, PageHeader, SkeletonList } from "./ui";

const OUTCOME = {
  watching_board: (r) => `Found ${r.domain} and watching its job board (${r.boards.join(", ")}). Postings will be scored on Matches.`,
  site_only: (r) => `Found ${r.domain}, but no job board on it. Add the company under Signals to follow its careers page.`,
  no_site: () => "Could not find a site that names this company, so nothing was watched.",
};

const KINDS = [
  { id: "funding", label: "Raised money" },
  { id: "hiring", label: "Hiring" },
  { id: "layoff", label: "Layoffs" },
];

export default function Market({ onError, onToast }) {
  const [kind, setKind] = useState("funding");
  const [query, setQuery] = useState("");
  const events = useLoad(`/market/events?kind=${kind}`, onError);
  const [domain, setDomain] = useState({});
  const [busy, setBusy] = useState(null);

  async function act(id, path, json, done) {
    setBusy(id);
    try {
      await postJson(`/market/events/${id}/${path}`, json ? { json } : undefined);
      onToast?.(done);
      events.reload();
    } catch (error) {
      onError?.(error);
    } finally {
      setBusy(null);
    }
  }

  const hasProfile = events.data?.has_profile;
  const rows = (events.data?.events ?? []).filter((e) =>
    `${e.company_name} ${e.title} ${e.summary ?? ""}`.toLowerCase().includes(query.toLowerCase()),
  );

  return (
    <>
      <PageHeader icon={Icons.signal} eyebrow="Discover" title={<>Market</>}>
        Funding, layoffs and hiring from public feeds, read once a day. Watch a company to follow
        its hiring; hiring posts in India are already scored on Matches. Items that match your
        profile are listed first and researched for you.
      </PageHeader>
      {events.data && !hasProfile ? (
        <p className="hint">
          Add and confirm facts about yourself under Your profile, and this list will rank by what
          fits you and research the best matches.
        </p>
      ) : null}
      <div className="segmented" role="tablist">
        {KINDS.map((k) => (
          <button
            key={k.id}
            type="button"
            role="tab"
            aria-selected={kind === k.id}
            className="segmented-item"
            onClick={() => setKind(k.id)}
          >
            <span className="segmented-label">{k.label}</span>
          </button>
        ))}
      </div>
      <input
        className="market-search"
        placeholder="Filter by company or city"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {events.loading ? (
        <SkeletonList count={4} rows={2} />
      ) : rows.length === 0 ? (
        <Empty icon={Icons.inbox} title="Nothing here yet">
          The feeds are read once a day by the worker. Check back after the next run.
        </Empty>
      ) : (
        <ul className="market-list">
          {rows.map((e) => (
            <li key={e.id} className="card market-row">
              <div>
                <strong>{e.company_name}</strong>{" "}
                {e.amount ? <span className="chip">{e.amount}</span> : null}{" "}
                {e.relevance >= 25 ? (
                  <span className="chip" title={`Matched your profile: ${e.matched.join(", ")}`}>
                    fits you · {e.matched.slice(0, 3).join(", ")}
                  </span>
                ) : null}
                <p>
                  <a href={e.url} target="_blank" rel="noreferrer noopener">
                    {e.title}
                  </a>
                </p>
                {e.summary ? <p className="muted">{e.summary.slice(0, 220)}</p> : null}
                {e.research ? (
                  <p className="hint">{(OUTCOME[e.research.outcome] ?? (() => ""))(e.research)}</p>
                ) : null}
              </div>
              <div className="market-actions">
                {e.kind !== "layoff" && !e.research ? (
                  <button
                    type="button"
                    disabled={busy === e.id}
                    onClick={() =>
                      act(e.id, "research", null, "Researching this company. Check back in a minute.")
                    }
                  >
                    Research
                  </button>
                ) : null}
                {e.kind !== "layoff" ? (
                  <>
                    <input
                      placeholder="their website, e.g. acme.com"
                      value={domain[e.id] ?? ""}
                      onChange={(ev) => setDomain((d) => ({ ...d, [e.id]: ev.target.value }))}
                    />
                    <button
                      type="button"
                      disabled={busy === e.id || !(domain[e.id] ?? "").trim()}
                      onClick={() => act(e.id, "watch", { domain: domain[e.id] }, "Watching this company.")}
                    >
                      Watch
                    </button>
                  </>
                ) : null}
                <button
                  type="button"
                  className="secondary"
                  disabled={busy === e.id}
                  onClick={() => act(e.id, "dismiss", null, "Dismissed.")}
                >
                  Dismiss
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
