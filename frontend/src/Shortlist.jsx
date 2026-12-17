// The job-hunt shortlist (ADR-087).
//
// Postings that arrived with text were scored by themselves; the ones at or above your threshold
// are listed here, best first. Opening one shows its pack: who to contact, what to paste, who you
// already know there. **Reading a pack is free.** The one thing that spends anything is "Find a
// recruiter's email", which is a provider credit and only ever runs when you press it. Nothing on
// this screen sends a message or touches LinkedIn: connection notes are text you paste yourself.

import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";

import { getJson, postJson, putJson } from "./api";
import Basics from "./Basics";
import { FitGauge } from "./FitGauge";
import { useLoad } from "./useLoad";
import { Postings } from "./JobHunt";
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

/** An on/off switch whose thumb springs across. A real button with role=switch, so it works by
 * keyboard and is read out as what it is. */
function Switch({ checked, onChange, label, hint, disabled }) {
  return (
    <div className="switch-row">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        className="switch"
        data-on={checked ? "true" : undefined}
        onClick={() => onChange(!checked)}
      >
        <motion.span
          className="switch-thumb"
          layout
          transition={{ type: "spring", stiffness: 500, damping: 32 }}
        />
      </button>
      <span className="switch-text">
        <strong>{label}</strong>
        {hint ? <span className="muted">{hint}</span> : null}
      </span>
    </div>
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

export default function Shortlist({ campaign, onError, onToast, mayAdminister }) {
  const list = useLoad("/shortlist", onError);
  const settings = useLoad("/autopilot/settings", onError);
  const campaigns = useLoad("/campaigns", onError);
  const [open, setOpen] = useState(null);
  // The slider moves freely and saves when it is let go, so dragging never sends a request per
  // tick. It follows the saved value whenever that arrives or changes.
  const [slider, setSlider] = useState(60);
  useEffect(() => {
    if (settings.data) setSlider(Math.round(settings.data.fit_threshold * 100));
  }, [settings.data]);

  const update = (json, done) =>
    putJson("/autopilot/settings", { json })
      .then(() => {
        if (done) onToast?.(done);
        settings.reload();
        list.reload();
      })
      .catch(onError);

  return (
    <>
      <PageHeader icon={Icons.briefcase} eyebrow="Job hunt" title={<>Matches</>}>
        Postings that scored at or above your threshold, best first. Scoring is by rules over facts
        you confirmed. <strong>Nothing here contacts anybody</strong>: notes are text you paste.
      </PageHeader>

      <section className="card autopilot">
        <h2>Autopilot</h2>
        <div className="ap-grid">
          <div className="ap-block">
            <h3>Fit threshold</h3>
            <div className="ap-slider">
              <FitGauge score={slider / 100} size={64} />
              <input
                type="range"
                min="0"
                max="100"
                step="5"
                value={slider}
                aria-label="Fit threshold in percent"
                onChange={(event) => setSlider(Number(event.target.value))}
                onPointerUp={() => update({ fit_threshold: slider / 100 }, "Threshold saved.")}
                onKeyUp={() => update({ fit_threshold: slider / 100 }, "Threshold saved.")}
              />
            </div>
            <p className="muted">
              A posting is shortlisted when at least {slider}% of its requirements match facts you
              confirmed.
            </p>
          </div>

          <div className="ap-block">
            <Switch
              checked={settings.data?.auto_score ?? true}
              onChange={(value) => update({ auto_score: value })}
              label="Score new postings automatically"
              hint="Uses the free model chain, up to 40 a day. Spends no credits."
            />
          </div>

          <div className="ap-block ap-wide">
            <Switch
              checked={settings.data?.auto_lookup ?? false}
              disabled={!settings.data?.auto_campaign_id}
              onChange={(value) => update({ auto_lookup: value })}
              label="Find the recruiter by itself"
              hint={`Looks up a recruiter with your own provider key when a posting clears the bar and imports a verified address. This spends your credits without a press, at most ${
                settings.data?.auto_lookups_per_day ?? 5
              } a day. Drafts still wait in the review queue; nothing is sent.`}
            />
            <label className="ap-campaign">
              <span className="muted">Import them into</span>
              <select
                aria-label="Campaign for recruiters found automatically"
                value={settings.data?.auto_campaign_id || ""}
                onChange={(event) => update({ auto_campaign_id: event.target.value })}
              >
                <option value="">Choose a campaign</option>
                {(campaigns.data?.campaigns || []).map((one) => (
                  <option key={one.id} value={one.id}>
                    {one.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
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

      <details className="card add-jobs">
        <summary>
          <strong>Add jobs</strong> <span className="muted">paste a posting or watch a board</span>
        </summary>
        <Postings onError={onError} onToast={onToast} mayAdminister={mayAdminister} />
      </details>
    </>
  );
}
