// The job-hunt shortlist (ADR-087).
//
// Postings that arrived with text were scored by themselves; the ones at or above your threshold
// are listed here, best first. Opening one shows its pack: who to contact, what to paste, who you
// already know there. **Reading a pack is free.** The one thing that spends anything is "Find a
// recruiter's email", which is a provider credit and only ever runs when you press it. Nothing on
// this screen sends a message or touches LinkedIn: connection notes are text you paste yourself.

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";

import { getJson, postJson, putJson } from "./api";
import Basics from "./Basics";
import { FitGauge } from "./FitGauge";
import { useLoad } from "./useLoad";
import { Empty, Icons, PageHeader, SkeletonList } from "./ui";

function CopyNote({ text, onToast }) {
  return (
    <button
      type="button"
      className="secondary"
      onClick={() =>
        navigator.clipboard
          .writeText(text)
          .then(() => onToast?.("Copied. Paste it into LinkedIn yourself."))
          .catch(() => onToast?.("Could not copy; select the text instead."))
      }
    >
      Copy note
    </button>
  );
}

export function Pack({ jobPostId, campaign, onError, onToast, onChanged }) {
  const pack = useLoad(`/job-posts/${jobPostId}/pack`, onError);
  const keys = useLoad("/provider-keys", onError);
  const [busy, setBusy] = useState(false);

  if (!pack.asked) return <SkeletonList count={1} rows={3} />;
  const data = pack.data;
  if (!data) return null;
  const provider = (keys.data?.providers || []).find((row) => row.connected && row.usable);

  const lookup = () => {
    setBusy(true);
    postJson("/contact-candidates/lookup", {
      json: { provider: provider.provider, job_post_id: jobPostId },
    })
      .then((body) => {
        onToast?.(`${body.proposed?.length ?? 0} proposed, ${body.already_known ?? 0} known.`);
        pack.reload();
      })
      .catch(onError)
      .finally(() => setBusy(false));
  };

  return (
    <div className="stack">
      {data.fit ? (
        <p className="muted">
          Fit {Math.round(data.fit.score * 100)}%: {data.fit.matched.length} of{" "}
          {data.fit.requirements.length} requirements matched facts you confirmed.
          {data.fit.missing?.length ? ` Not matched: ${data.fit.missing.slice(0, 4).join("; ")}.` : ""}
        </p>
      ) : null}
      {data.next_steps.length ? (
        <ul>
          {data.next_steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ul>
      ) : null}

      <h3>Recruiters and hiring managers</h3>
      {data.recruiters.length === 0 ? (
        <p className="muted">
          Nobody yet. Save a person from their page with the extension, or look one up.
        </p>
      ) : (
        <ul className="list">
          {data.recruiters.map((row) => (
            <li key={`${row.source}-${row.id}`} className="list-row">
              <div>
                <strong>{row.full_name}</strong>{" "}
                <span className="muted">
                  {[row.title, row.email, row.email_status].filter(Boolean).join(" / ")}
                </span>
                {row.profile_url ? (
                  <div>
                    <a href={row.profile_url} target="_blank" rel="noopener noreferrer">
                      Open their page
                    </a>
                  </div>
                ) : null}
                <p className="muted">{row.note}</p>
              </div>
              <div className="row">
                <CopyNote text={row.note} onToast={onToast} />
                {row.source === "lookup" && row.email && !row.lead_id && campaign ? (
                  <button
                    type="button"
                    onClick={() =>
                      postJson(`/contact-candidates/${row.id}/import`, {
                        json: { campaign_id: campaign.id },
                      })
                        .then(() => {
                          onToast?.(`Imported into ${campaign.name}. Review the draft when ready.`);
                          pack.reload();
                        })
                        .catch(onError)
                    }
                  >
                    Draft an email to them
                  </button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      {provider ? (
        <button type="button" disabled={busy} onClick={lookup}>
          Find a recruiter's email (spends 1 {provider.label || provider.provider} credit)
        </button>
      ) : (
        <p className="muted">Add a provider key in Settings to look up recruiter emails.</p>
      )}

      <h3>People you already know there</h3>
      {data.referrals.length === 0 ? (
        <p className="muted">
          No match in your connections. Upload your LinkedIn export under Job hunt, Referrals.
        </p>
      ) : (
        <ul className="list">
          {data.referrals.map((row) => (
            <li key={row.connection_id} className="list-row">
              <div>
                <strong>{row.full_name}</strong>{" "}
                <span className="muted">{[row.position, row.why].filter(Boolean).join(" / ")}</span>
                {row.profile_url ? (
                  <div>
                    <a href={row.profile_url} target="_blank" rel="noopener noreferrer">
                      Open their page
                    </a>
                  </div>
                ) : null}
                <pre className="muted" style={{ whiteSpace: "pre-wrap" }}>
                  {row.note}
                </pre>
              </div>
              <CopyNote text={row.note} onToast={onToast} />
            </li>
          ))}
        </ul>
      )}

      <div className="row">
        <a href={data.apply_url} target="_blank" rel="noopener noreferrer">
          Open the posting
        </a>
        <button
          type="button"
          className="secondary"
          onClick={() =>
            postJson(`/job-posts/${jobPostId}/dismiss`)
              .then(() => {
                onToast?.("Taken off your shortlist.");
                onChanged();
              })
              .catch(onError)
          }
        >
          Not for me
        </button>
      </div>
    </div>
  );
}

export default function Shortlist({ campaign, onError, onToast }) {
  const list = useLoad("/shortlist", onError);
  const settings = useLoad("/autopilot/settings", onError);
  const campaigns = useLoad("/campaigns", onError);
  const [open, setOpen] = useState(null);
  const [threshold, setThreshold] = useState("");

  const saveThreshold = () => {
    const value = Number(threshold) / 100;
    putJson("/autopilot/settings", { json: { fit_threshold: value } })
      .then(() => {
        onToast?.("Threshold saved.");
        setThreshold("");
        settings.reload();
        list.reload();
      })
      .catch(onError);
  };

  const current = settings.data ? Math.round(settings.data.fit_threshold * 100) : null;

  return (
    <>
      <PageHeader icon={Icons.briefcase} eyebrow="Job hunt" title={<>Shortlist</>}>
        Postings that scored at or above your threshold, best first. Scoring is by rules over facts
        you confirmed. <strong>Nothing here contacts anybody</strong>: notes are text you paste.
      </PageHeader>

      <section className="card">
        <h2>Threshold</h2>
        <div className="row">
          <span>{current === null ? "..." : `${current}% of a posting's requirements matched`}</span>
          <input
            type="number"
            min="0"
            max="100"
            aria-label="New threshold in percent"
            placeholder="e.g. 60"
            value={threshold}
            onChange={(event) => setThreshold(event.target.value)}
          />
          <button type="button" disabled={threshold === ""} onClick={saveThreshold}>
            Save
          </button>
          <label>
            <input
              type="checkbox"
              checked={settings.data?.auto_score ?? true}
              onChange={(event) =>
                putJson("/autopilot/settings", { json: { auto_score: event.target.checked } })
                  .then(settings.reload)
                  .catch(onError)
              }
            />{" "}
            Score new postings automatically
          </label>
        </div>
        <h3>Find the recruiter by itself</h3>
        <p className="muted">
          When a posting clears the threshold, look up its recruiter with your own provider key and
          import a <strong>verified</strong> address into the campaign below. That{" "}
          <strong>spends your credits without a press</strong>, at most{" "}
          {settings.data?.auto_lookups_per_day ?? 5} a day. Drafts still wait in the review queue;
          nothing is sent.
        </p>
        <div className="row">
          <select
            aria-label="Campaign for recruiters found automatically"
            value={settings.data?.auto_campaign_id || ""}
            onChange={(event) =>
              putJson("/autopilot/settings", {
                json: { auto_campaign_id: event.target.value },
              })
                .then(settings.reload)
                .catch(onError)
            }
          >
            <option value="">Choose a campaign</option>
            {(campaigns.data?.campaigns || []).map((one) => (
              <option key={one.id} value={one.id}>
                {one.name}
              </option>
            ))}
          </select>
          <label>
            <input
              type="checkbox"
              checked={settings.data?.auto_lookup ?? false}
              disabled={!settings.data?.auto_campaign_id}
              onChange={(event) =>
                putJson("/autopilot/settings", { json: { auto_lookup: event.target.checked } })
                  .then(settings.reload)
                  .catch(onError)
              }
            />{" "}
            Look up recruiters automatically
          </label>
        </div>
      </section>

      <Basics onError={onError} onToast={onToast} />

      <section className="card">
        <h2>Worth a closer look</h2>
        {!list.asked ? (
          <SkeletonList count={3} rows={2} />
        ) : !list.data?.shortlist?.length ? (
          <Empty icon={Icons.inbox} title="Nothing on the shortlist yet">
            Save a job with the extension (with its text), or watch a company board. Postings that
            clear your threshold appear here by themselves. Confirm some facts under Job hunt first,
            or nothing can be scored.
          </Empty>
        ) : (
          <ul className="list">
            {list.data.shortlist.map((row) => (
              <li key={row.job_post_id} className="list-row" style={{ display: "block" }}>
                <div className="row">
                  <div>
                    <strong>{row.title}</strong>{" "}
                    <span className="muted">
                      {[row.company_domain || row.board_slug, row.location]
                        .filter(Boolean)
                        .join(" / ")}
                    </span>
                  </div>
                  <span className="shortlist-fit">
                    <FitGauge score={row.score} size={44} />
                    <span className="muted">
                      {row.matched}/{row.requirements}
                    </span>
                  </span>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setOpen(open === row.job_post_id ? null : row.job_post_id)}
                  >
                    {open === row.job_post_id ? "Close" : "Open pack"}
                  </button>
                </div>
                <AnimatePresence initial={false}>
                  {open === row.job_post_id ? (
                    <motion.div
                      key="pack"
                      className="shortlist-pack"
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: "auto" }}
                      exit={{ opacity: 0, height: 0 }}
                      transition={{ duration: 0.25 }}
                    >
                      <Pack
                        jobPostId={row.job_post_id}
                        campaign={campaign}
                        onError={onError}
                        onToast={onToast}
                        onChanged={() => {
                          setOpen(null);
                          list.reload();
                        }}
                      />
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
