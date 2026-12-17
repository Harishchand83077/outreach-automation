// The market (ADR-123): who raised money, who is laying off, who is hiring, read once a day from
// public feeds. **Nothing here sends or fetches.** Watching a company hands it to the existing
// signals and job flow; the company's website is typed by you because a headline does not carry one.

import { useState } from "react";

import { postJson } from "./api";
import { useLoad } from "./useLoad";
import { Empty, Icons, PageHeader, SkeletonList } from "./ui";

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

  const rows = (events.data?.events ?? []).filter((e) =>
    `${e.company_name} ${e.title} ${e.summary ?? ""}`.toLowerCase().includes(query.toLowerCase()),
  );

  return (
    <>
      <PageHeader icon={Icons.signal} eyebrow="Discover" title={<>Market</>}>
        Funding, layoffs and hiring from public feeds, read once a day. Watch a company to follow
        its hiring; hiring posts in India are already scored on Matches.
      </PageHeader>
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
                {e.amount ? <span className="chip">{e.amount}</span> : null}
                <p>
                  <a href={e.url} target="_blank" rel="noreferrer noopener">
                    {e.title}
                  </a>
                </p>
                {e.summary ? <p className="muted">{e.summary.slice(0, 220)}</p> : null}
              </div>
              <div className="market-actions">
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
